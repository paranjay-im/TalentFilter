# Optimization notes

- Keep `SKILL.md` concise and use supporting files for detailed contracts.
- Validate every model output against the matching JSON Schema.
- Keep scoring weights in config, not inside prompts.
- Normalize the JD once per session and reuse it for all candidates.
- Normalize resumes independently and in parallel.
- Retry once on invalid JSON, then fail safely with a structured error object.
- Use evidence-backed scoring only.
