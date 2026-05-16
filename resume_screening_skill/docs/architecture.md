# Pipeline Architecture

The pipeline enforces LLM-driven structured scoring and PII safety.

## Stage Boundaries
- **Stage 0 (Extraction):** Takes raw files to text. Outputs `schemas/stage0_response.schema.json`.
- **Stage 0.5 (PII Redaction):** Strips names, contacts, and universities from resume text to reduce bias. Prompts located in `prompts/stage0_5_pii_redaction.md`.
- **Stage 1 (JD Normalization):** Given a job description, normalizes the requirements. Validated against `schemas/stage1_response.schema.json`.
- **Stage 2 (Resume Normalization):** Given an anonymized resume, extracts features deterministically into `schemas/stage2_response.schema.json`.
- **Stage 3 (Rubric Evaluation & Scoring):** The LLM performs complex reasoning to score the normalized resume against the normalized JD using weights and instructions from `configs/rubric_presets.json`. It outputs a final structured evaluation, including numeric scores, categorical flags, and step-by-step reasoning, validated against `schemas/stage3_response.schema.json`.
