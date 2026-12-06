"""Export a Claude Code session log (.jsonl) to a readable, privacy-safe Markdown trajectory.

    python trajectory/export_transcript.py SESSION.jsonl trajectory/

Keeps the user's prompts, the assistant's visible replies and each tool call (one-line summary plus a
trimmed result). Drops images (bill photos), hidden reasoning and internal bookkeeping records, and
runs every line through the project's identifier scrubber plus an explicit redaction list.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from billdecoder.privacy import scrub_text  # noqa: E402

# Generic patterns; personal names and other private terms are read from a local, git-ignored file
# (trajectory/.redact-terms, one term per line) so this script itself never contains them.
PATTERNS = [r"[\w.+-]+@[\w-]+\.[\w.]+", r"\b(?:github_pat|gh[pousr])_[A-Za-z0-9_*]+", r"AIza[0-9A-Za-z_-]{10,}"]
TERMS_FILE = Path(__file__).with_name(".redact-terms")
TERMS = [t.strip() for t in TERMS_FILE.read_text().splitlines() if t.strip()] if TERMS_FILE.exists() else []
MAX_RESULT = 1200
MAX_INPUT = 600


def clean(text: str) -> str:
    text = re.sub(r"</?pasted_content[^>]*>\n?", "", text)  # internal wrapper around pasted text
    for term in sorted(TERMS, key=len, reverse=True):  # anywhere, any case, even inside other words
        text = re.sub(re.escape(term), "[redacted]", text, flags=re.IGNORECASE)
    for pattern in PATTERNS:
        text = re.sub(pattern, "[redacted]", text)
    text = re.sub(r"[A-Za-z0-9+/]{200,}={0,2}", "[binary data omitted]", text)
    return scrub_text(text)[0]


def trim(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + f"\n... [{len(text) - limit} more characters]"


def tool_summary(block: dict) -> str:
    name, inp = block.get("name", "tool"), block.get("input") or {}
    if name == "Bash":
        body = f"$ {inp.get('command', '')}"
        head = inp.get("description", "")
    elif name in ("Write", "Edit", "Read"):
        head, body = inp.get("file_path", ""), inp.get("content") or inp.get("new_string") or ""
    else:
        head, body = "", json.dumps(inp, ensure_ascii=False)
    return f"**{name}** {head}\n\n```\n{trim(body, MAX_INPUT)}\n```"


def result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, list):
        parts = [c.get("text", "") if c.get("type") == "text" else "[image omitted]" for c in content]
        content = "\n".join(parts)
    return trim(str(content or ""), MAX_RESULT)


def export(jsonl: Path, out_dir: Path) -> tuple[Path, Path]:
    transcript, prompts = [], []
    for line in jsonl.open(encoding="utf-8"):
        record = json.loads(line)
        kind, msg = record.get("type"), record.get("message") or {}
        if kind not in ("user", "assistant"):
            continue
        content = msg.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for block in content or []:
            btype = block.get("type")
            if kind == "user" and btype == "text":
                text = block["text"]
                if (text.startswith(("<system-reminder>", "[Image:", "[SYSTEM NOTIFICATION", "<task-notification>"))
                        or "Base directory for this skill" in text[:200]):
                    continue
                prompts.append(clean(text.strip()))
                transcript.append(f"### User\n\n{clean(text.strip())}\n")
            elif kind == "assistant" and btype == "text" and block["text"].strip():
                transcript.append(f"### Claude Code\n\n{clean(block['text'].strip())}\n")
            elif kind == "assistant" and btype == "tool_use":
                transcript.append(clean(tool_summary(block)) + "\n")
            elif kind == "user" and btype == "tool_result":
                transcript.append(f"<details><summary>result</summary>\n\n```\n{clean(result_text(block))}\n```\n</details>\n")
    out_dir.mkdir(parents=True, exist_ok=True)
    t_path, p_path = out_dir / "claude-code-session.md", out_dir / "coding-agent-prompts.md"
    t_path.write_text("# Claude Code session (exported)\n\n" + "\n".join(transcript), encoding="utf-8")
    p_path.write_text("# Prompts given to the coding agent\n\n" +
                      "\n\n".join(f"{i}. {p}" for i, p in enumerate(prompts, 1)) + "\n", encoding="utf-8")
    return t_path, p_path


if __name__ == "__main__":
    for path in export(Path(sys.argv[1]), Path(sys.argv[2])):
        print(f"wrote {path} ({path.stat().st_size // 1024} KB)")
