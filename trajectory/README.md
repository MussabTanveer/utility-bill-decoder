# LLM trajectory, prompts and coding-agent history

Guide §8.4 asks for the LLM interaction history (trajectory), the AI API prompts, and the coding-agent prompts.

| What | Where |
|---|---|
| Coding-agent prompts (everything typed to Claude Code) | [`coding-agent-prompts.md`](coding-agent-prompts.md) |
| Full coding session: prompts, Claude Code's replies, every tool call with a trimmed result | [`claude-code-session.md`](claude-code-session.md) |
| The initial plan Claude wrote from the Participant Guide | [`PLAN.md`](PLAN.md) |
| The spec-driven change for the solution and app (proposal, specs, design, tasks) | [`../openspec/changes/build-utility-bill-decoder/`](../openspec/changes/build-utility-bill-decoder/) |
| The follow-up UI change (bill headline, 10Pearls palette, quick-question chips), archived | [`../openspec/changes/archive/2026-12-06-refine-app-ui/`](../openspec/changes/archive/2026-12-06-refine-app-ui/) |
| AI API prompts used by the solution | [`../source/prompts/`](../source/prompts/) |

## AI API prompts (`source/prompts/`)
- `extraction_v2.md`: **the active extraction prompt.** It is sent with each bill image to Gemini, with a JSON schema for the structured output.
- `answer_v1.md`: the system prompt for free-form questions in the app. The bill facts are inserted at `{facts}`, and the model gets the calculators as tools.
- `extraction_v1.md`: the first extraction prompt, kept for history. Its Urdu FPA example was paraphrased from a *test* bill. v2 replaced it with the training bill IESCO_0004, and no cached result uses v1.

## How the session export was made
`claude-code-session.md` and `coding-agent-prompts.md` were generated from the Claude Code session log with:

```
python trajectory/export_transcript.py ~/.claude/projects/<project>/<session>.jsonl trajectory/
```

The whole project was built in one Claude Code session, so a single export covers planning, implementation, deployment, the UI refinement and the final LESCO_0008 re-read. The export keeps prompts, visible replies and tool calls. It **removes** the bill images the agent looked at, base64 data, hidden reasoning and internal bookkeeping records. Every line goes through the project's identifier scrubber (GPS coordinates, ID-number shapes), plus a redaction list for personal names seen on meter-photo overlays and email addresses. No API key appears in the log.
