"""`python -m billdecoder.check`: confirm the API key is set and the configured models answer."""

from __future__ import annotations

import sys

from .config import BillDecoderError, load_settings
from .llm import LLMClient

PING_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def main() -> int:
    try:
        settings = load_settings()
        client = LLMClient(settings)
        client.generate_json('Return {"ok": true}.', PING_SCHEMA)
    except BillDecoderError as exc:
        print(f"FAIL: {exc}")
        return 1
    model = client.last_model_used
    note = "" if model == settings.model_name else f" (primary {settings.model_name} unavailable, using fallback)"
    print(f"OK: Gemini model {model} answered{note}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
