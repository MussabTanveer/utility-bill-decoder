from dataclasses import replace
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors
from google.genai import types

from billdecoder.config import ModelError, QuotaExceeded, Settings
from billdecoder.llm import LLMClient, Tool

SETTINGS = Settings(
    model_provider="gemini",
    model_name="primary-model",
    fallback_model_name="fallback-model",
    api_key="test-key",
    cache_dir=None,
    enable_batch_ui=False,
    session_bill_limit=5,
    session_question_limit=20,
    max_upload_mb=5,
)


def api_error(code, message="boom"):
    return genai_errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


def text_response(text):
    return SimpleNamespace(text=text, function_calls=None, candidates=[])


class FakeModels:
    """Replays a scripted list of responses/exceptions per model name."""

    def __init__(self, script):
        self.script = script
        self.requests = []

    def generate_content(self, model, contents, config):
        self.requests.append(model)
        outcome = self.script[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_client(script, settings=SETTINGS):
    fake = SimpleNamespace(models=FakeModels(script))
    return LLMClient(settings, client=fake, sleep=lambda s: None), fake.models


def test_generate_json_parses_response():
    client, models = make_client({"primary-model": [text_response('{"ok": true}')]})
    assert client.generate_json("p", {"type": "object"}, image=b"img") == {"ok": True}
    assert client.calls == 1 and client.last_model_used == "primary-model"


def test_retries_transient_errors_then_succeeds():
    client, models = make_client({"primary-model": [api_error(503), api_error(429), text_response("{}")]})
    assert client.generate_json("p", {}) == {}
    assert models.requests == ["primary-model"] * 3


def test_unknown_model_falls_back():
    client, models = make_client({
        "primary-model": [api_error(404, "models/primary-model is not found")],
        "fallback-model": [text_response('{"a": 1}')],
    })
    assert client.generate_json("p", {}) == {"a": 1}
    assert client.last_model_used == "fallback-model"


def test_both_models_unknown_is_model_error():
    client, _ = make_client({
        "primary-model": [api_error(404, "not found")],
        "fallback-model": [api_error(404, "not found")],
    })
    with pytest.raises(ModelError) as exc:
        client.generate_json("p", {})
    assert "MODEL_NAME" in exc.value.hint


def test_quota_exhausted_on_all_models():
    client, _ = make_client({"primary-model": [api_error(429)] * 4, "fallback-model": [api_error(429)] * 4})
    with pytest.raises(QuotaExceeded):
        client.generate_json("p", {})


def test_bad_key_is_model_error_without_fallback():
    client, models = make_client({"primary-model": [api_error(400, "API key not valid. Please pass a valid API key.")]},
                                 settings=replace(SETTINGS, fallback_model_name=""))
    with pytest.raises(ModelError) as exc:
        client.generate_json("p", {})
    assert "key was rejected" in exc.value.message


def test_malformed_json_is_model_error():
    client, _ = make_client({"primary-model": [text_response("not json")]})
    with pytest.raises(ModelError):
        client.generate_json("p", {})


def test_tool_loop_records_calls_and_returns_text():
    call = types.FunctionCall(name="add", args={"a": 2, "b": 3})
    first = SimpleNamespace(
        text=None,
        function_calls=[call],
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[types.Part(function_call=call)]))],
    )
    client, _ = make_client({"primary-model": [first, text_response("The total is 5.")]})
    tool = Tool("add", "Add two numbers", {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}},
                lambda a, b: a + b)
    result = client.chat_with_tools("sys", "what is 2+3?", [tool])
    assert result.text == "The total is 5."
    assert result.tool_calls == [{"name": "add", "args": {"a": 2, "b": 3}, "result": 5}]


def test_network_error_is_model_error():
    client, _ = make_client({"primary-model": [ConnectionError("no route")] * 4})
    with pytest.raises(ModelError) as exc:
        client.generate_json("p", {})
    assert "Could not reach" in exc.value.message


def rate_limit_error(delay="37s", quota_id="GenerateRequestsPerMinutePerProjectPerModel-FreeTier"):
    return genai_errors.APIError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
    ]}})


def test_rate_limit_waits_for_suggested_delay():
    slept = []
    fake = SimpleNamespace(models=FakeModels({"primary-model": [rate_limit_error("37s"), text_response("{}")]}))
    client = LLMClient(SETTINGS, client=fake, sleep=slept.append)
    assert client.generate_json("p", {}) == {}
    assert slept == [38.0]


def test_daily_quota_skips_waiting_and_uses_fallback():
    slept = []
    fake = SimpleNamespace(models=FakeModels({
        "primary-model": [rate_limit_error(quota_id="GenerateRequestsPerDayPerProjectPerModel-FreeTier")],
        "fallback-model": [text_response('{"ok": 1}')],
    }))
    client = LLMClient(SETTINGS, client=fake, sleep=slept.append)
    assert client.generate_json("p", {}) == {"ok": 1}
    assert slept == [] and client.last_model_used == "fallback-model"


def test_persistent_overload_falls_back():
    client, models = make_client({
        "primary-model": [api_error(503, "high demand")] * 4,
        "fallback-model": [text_response('{"ok": 2}')],
    })
    assert client.generate_json("p", {}) == {"ok": 2}
    assert client.last_model_used == "fallback-model"
