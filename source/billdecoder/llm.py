"""Gemini client: JSON output from image+prompt, manual tool-calling loop, retries, fallback model and error mapping."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from .config import ModelError, QuotaExceeded, Settings

log = logging.getLogger(__name__)

RETRY_DELAYS_S = (2, 5, 12)
RETRYABLE_CODES = {429, 500, 502, 503, 504}
REQUEST_TIMEOUT_MS = 180_000  # the SDK has no default timeout; a stalled connection would hang forever


@dataclass
class Tool:
    """A function the model may call: JSON-schema parameters plus the Python implementation."""

    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., Any]

    def declaration(self) -> types.FunctionDeclaration:
        return types.FunctionDeclaration(
            name=self.name, description=self.description, parameters_json_schema=self.parameters
        )


@dataclass
class ToolChatResult:
    text: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # {"name", "args", "result"}


def _is_network_error(exc: Exception) -> bool:
    # The SDK's HTTP stack (httpx2/httpcore) is an internal detail, so match by module rather than importing it.
    return isinstance(exc, OSError) or type(exc).__module__.split(".")[0] in {"httpx", "httpx2", "httpcore"}


MAX_SUGGESTED_DELAY_S = 65


def _find(node: Any, key: str) -> list[Any]:
    if isinstance(node, dict):
        found = [node[key]] if key in node else []
        return found + [x for v in node.values() for x in _find(v, key)]
    if isinstance(node, list):
        return [x for v in node for x in _find(v, key)]
    return []


def _suggested_delay(exc: genai_errors.APIError) -> float | None:
    """Gemini 429s carry a RetryInfo detail such as {"retryDelay": "37s"}; honour it (capped)."""
    for value in _find(exc.details, "retryDelay"):
        try:
            return min(float(str(value).rstrip("s")) + 1, MAX_SUGGESTED_DELAY_S)
        except ValueError:
            continue
    return None


def _is_daily_quota(exc: genai_errors.APIError) -> bool:
    return any("PerDay" in str(v) for v in _find(exc.details, "quotaId"))


class _ServerTrouble(ModelError):
    """Persistent 5xx (e.g. model overloaded); another model may still answer."""


class _ModelUnavailable(Exception):
    """The model name is unknown or not served; try the fallback model."""


class LLMClient:
    def __init__(self, settings: Settings, client: genai.Client | None = None, sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self._client = client or genai.Client(
            api_key=settings.require_api_key(), http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        )
        self._sleep = sleep
        self.calls = 0  # model requests made, used to verify cache hits
        self.last_model_used: str | None = None

    # -- public API --------------------------------------------------------

    def generate_json(
        self,
        prompt: str,
        schema: dict[str, Any],
        image: bytes | None = None,
        mime_type: str = "image/png",
        system: str | None = None,
        prefer_fallback: bool = False,
    ) -> dict[str, Any]:
        """Send an optional image plus prompt and return the parsed JSON object matching `schema`.

        prefer_fallback tries FALLBACK_MODEL_NAME first (used to escalate a hard bill to the other model).
        """
        contents: list[Any] = []
        if image is not None:
            contents.append(types.Part.from_bytes(data=image, mime_type=mime_type))
        contents.append(prompt)
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            response_mime_type="application/json",
            response_json_schema=schema,
        )
        response = self._generate(contents, config, prefer_fallback)
        text = response.text or ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise ModelError("The model returned malformed JSON.", "Try again; if it persists, try another MODEL_NAME.")
        if not isinstance(data, dict):
            raise ModelError("The model returned an unexpected response shape.", "Try again.")
        return data

    def chat_with_tools(self, system: str, user_text: str, tools: list[Tool], max_rounds: int = 4) -> ToolChatResult:
        """Run a manual function-calling loop so every tool call and result is recorded."""
        by_name = {t.name: t for t in tools}
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            tools=[types.Tool(function_declarations=[t.declaration() for t in tools])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        history: list[types.Content] = [types.Content(role="user", parts=[types.Part.from_text(text=user_text)])]
        calls: list[dict[str, Any]] = []

        for _ in range(max_rounds + 1):
            response = self._generate(history, config)
            function_calls = response.function_calls or []
            if not function_calls:
                return ToolChatResult(text=(response.text or "").strip(), tool_calls=calls)
            history.append(response.candidates[0].content)
            parts = []
            for fc in function_calls:
                args = dict(fc.args or {})
                tool = by_name.get(fc.name or "")
                if tool is None:
                    result: Any = {"error": f"unknown tool {fc.name}"}
                else:
                    try:
                        result = tool.func(**args)
                    except Exception as exc:  # report tool failures back to the model
                        result = {"error": str(exc)}
                calls.append({"name": fc.name, "args": args, "result": result})
                parts.append(types.Part.from_function_response(name=fc.name, response={"result": result}))
            history.append(types.Content(role="user", parts=parts))

        raise ModelError("The model did not finish answering within the tool-call limit.", "Try rephrasing the question.")

    # -- internals ---------------------------------------------------------

    def _models(self) -> list[str]:
        models = [self.settings.model_name]
        if self.settings.fallback_model_name and self.settings.fallback_model_name != self.settings.model_name:
            models.append(self.settings.fallback_model_name)
        return models

    def _generate(
        self, contents: Any, config: types.GenerateContentConfig, prefer_fallback: bool = False
    ) -> types.GenerateContentResponse:
        quota_hit = False
        server_trouble: _ServerTrouble | None = None
        unavailable: list[str] = []
        models = self._models()
        for model in (models[::-1] if prefer_fallback else models):
            try:
                response = self._generate_with_retries(model, contents, config)
                self.last_model_used = model
                return response
            except _ModelUnavailable:
                unavailable.append(model)
            except QuotaExceeded:
                quota_hit = True  # quotas are per model, so the fallback may still have room
            except _ServerTrouble as exc:
                server_trouble = exc
        if server_trouble is not None:
            raise ModelError(server_trouble.message, server_trouble.hint)
        if quota_hit:
            raise QuotaExceeded(
                "The free Gemini quota is used up for now.",
                "Wait a minute and retry; the daily quota resets at midnight Pacific time.",
            )
        raise ModelError(
            f"Model not available: {', '.join(unavailable)}.",
            "Set MODEL_NAME (and FALLBACK_MODEL_NAME) in source/.env to a model listed in Google AI Studio.",
        )

    def _generate_with_retries(self, model: str, contents: Any, config: types.GenerateContentConfig):
        for attempt in range(len(RETRY_DELAYS_S) + 1):
            try:
                self.calls += 1
                return self._client.models.generate_content(model=model, contents=contents, config=config)
            except genai_errors.APIError as exc:
                code = exc.code or 0
                if code == 429 and _is_daily_quota(exc):
                    raise self._map_api_error(exc, model) from None  # waiting won't help; try the fallback model
                if code in RETRYABLE_CODES and attempt < len(RETRY_DELAYS_S):
                    delay = _suggested_delay(exc) or RETRY_DELAYS_S[attempt]
                    log.warning("Gemini %s returned %s, retrying in %.0fs", model, code, delay)
                    self._sleep(delay)
                    continue
                raise self._map_api_error(exc, model) from None
            except Exception as exc:
                if not _is_network_error(exc):
                    raise
                if attempt < len(RETRY_DELAYS_S):
                    log.warning("Gemini %s request failed (%s), retrying", model, type(exc).__name__)
                    self._sleep(RETRY_DELAYS_S[attempt])
                    continue
                raise ModelError("Could not reach the Gemini API.", "Check your internet connection and try again.") from exc
        raise AssertionError("unreachable")

    @staticmethod
    def _map_api_error(exc: genai_errors.APIError, model: str) -> Exception:
        code = exc.code or 0
        message = (exc.message or "").lower()
        if code == 429:
            return QuotaExceeded("Gemini rate limit or quota reached.", "Wait and try again later.")
        if code == 404 or (code == 400 and "model" in message and ("not found" in message or "not supported" in message)):
            return _ModelUnavailable(model)
        if code in (401, 403) or "api key" in message:
            return ModelError(
                "The Gemini API key was rejected.",
                "Check GEMINI_API_KEY in source/.env (create one at https://aistudio.google.com/apikey).",
            )
        if code >= 500:
            return _ServerTrouble("Gemini is overloaded or having problems right now.", "Try again in a few minutes.")
        return ModelError(f"The model request failed ({code}): {exc.message}", "Try again; if it persists, check the image and settings.")
