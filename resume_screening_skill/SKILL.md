---
name: resume-screening-rubric
description: Normalize a job description and resumes, then evaluate and score candidates using an LLM-driven rubric pipeline.
version: 1.0.0
dependencies:
  - claude-3-5-sonnet-20241022
  - claude-3-haiku-20240307
environment:
  - ANTHROPIC_API_KEY
---

# Resume Screening Pipeline

Provides an enterprise-ready pipeline to extract, normalize, evaluate, and score candidates against job descriptions using Claude's advanced reasoning capabilities for scoring.

## Orchestration Overview & Schema Contracts

The system operates as a strict DAG state machine. It is critical that every LLM call reads its respective Request Schema (to understand the exact structure of the input variables) and generates its output in strict compliance with its Response Schema. Under no circumstances should the LLM deviate from the declared properties, types, or constraints of the response schemas.

1. **Stage 0 (Extraction)**: Non-LLM data parsing
   - *Output schema*: `schemas/stage0_response.schema.json`

2. **Stage 0.5 (PII Redaction)**: Anonymizes incoming resume text to prevent bias.
   - *Prompt*: `prompts/stage0_5_pii_redaction.md`
   - *Output*: Anonymized plain text.

3. **Stage 1 (JD Normalization)**: Run once per Job Description to extract hard requirements.
   - *Prompt*: `prompts/stage1_jd_normalization.md`
   - *Request schema*: `schemas/stage1_request.schema.json`
   - *Response schema*: `schemas/stage1_response.schema.json`

4. **Stage 2 (Resume Normalization)**: Converts chaotic timelines into strict arrays of verifiable facts.
   - *Prompt*: `prompts/stage2_resume_extraction.md`
   - *Request schema*: `schemas/stage2_request.schema.json`
   - *Response schema*: `schemas/stage2_response.schema.json`

5. **Stage 3 (Rubric Evaluation & Scoring)**: LLM analyzes the JD requirements against the Resume evidence based on `configs/rubric_presets.json`.
   - *Prompt*: `prompts/stage3_rubric_evaluation.md`
   - *Request schema*: `schemas/stage3_request.schema.json` 
   - *Response schema*: `schemas/stage3_response.schema.json`

See `docs/architecture.md` for full implementation and architectural specifications.
