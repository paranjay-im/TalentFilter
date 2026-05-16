import copy
import json
import time
from pathlib import Path
from typing import Any, Dict, Optional, Type

import anthropic
import structlog
from pydantic import BaseModel, ValidationError

from app.config import PROJECT_ROOT, get_settings
from app.schemas import Stage1Response, Stage2Response, Stage3Response

logger = structlog.get_logger()
settings = get_settings()


class UnretryableLLMError(RuntimeError):
    """Raised for provider errors that should not be retried automatically."""


def _resolve_skill_base() -> Path:
    """Prefer the checked-in repo skill, then fall back to the legacy Claude skill path."""
    candidates = [
        PROJECT_ROOT.parent / "resume_screening_skill",
        PROJECT_ROOT / "resume_screening_skill",
        PROJECT_ROOT.parent / ".claude" / "skills" / "resume_screening_skill",
        PROJECT_ROOT / ".claude" / "skills" / "resume_screening_skill",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        "Could not locate resume_screening_skill. Checked: "
        + ", ".join(str(path) for path in candidates)
    )


SKILL_BASE = _resolve_skill_base()


def load_prompt(prompt_name: str) -> str:
    path = SKILL_BASE / "prompts" / f"{prompt_name}.md"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def load_rubric_presets() -> Dict[str, Dict[str, int]]:
    path = SKILL_BASE / "configs" / "rubric_presets.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_model_routing() -> Dict[str, str]:
    path = SKILL_BASE / "configs" / "model_routing.json"
    return json.loads(path.read_text(encoding="utf-8"))


class LLMGateway:
    def __init__(self):
        self.model_routing = load_model_routing()
        self.rubric_presets = load_rubric_presets()
        self.client = anthropic.Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            base_url=settings.ANTHROPIC_BASE_URL,
            max_retries=0,
            timeout=settings.ANTHROPIC_TIMEOUT,
        )

    def _resolve_model(self, stage: str) -> str:
        return self.model_routing.get(stage, settings.ANTHROPIC_DEFAULT_MODEL)

    def _extract_usage(self, response: Any) -> Dict[str, Optional[int]]:
        usage = getattr(response, "usage", None)
        if usage is None:
            return {
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
            }
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        total_tokens = None
        if input_tokens is not None and output_tokens is not None:
            total_tokens = input_tokens + output_tokens
        return {
            "prompt_tokens": input_tokens,
            "completion_tokens": output_tokens,
            "total_tokens": total_tokens,
        }

    def _extract_text_content(self, response: Any) -> str:
        parts = []
        for block in getattr(response, "content", []):
            if getattr(block, "type", None) == "text":
                text = getattr(block, "text", "")
                if text:
                    parts.append(text)
        return "".join(parts).strip()

    def _extract_tool_input(self, response: Any, tool_name: str) -> Optional[Dict[str, Any]]:
        for block in getattr(response, "content", []):
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
                return getattr(block, "input", None)
        return None

    def _prepare_tool_schema(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Convert the repo schema into a stricter subset accepted by Anthropic-compatible gateways.

        In particular, some gateways reject nullable union forms like:
        {"type": ["string", "null"], "enum": ["junior", null]}
        and numeric constraints like minimum/maximum on integer fields.
        We make nullable fields optional at the tool boundary, keep only the non-null type,
        drop `null` from enums, and remove unsupported schema validation keywords.
        Downstream code still backfills missing fields safely and Pydantic still enforces
        the stronger contract locally after the response returns.
        """

        def transform(node: Any) -> Any:
            if not isinstance(node, dict):
                if isinstance(node, list):
                    return [transform(item) for item in node]
                return node

            result = {key: transform(value) for key, value in node.items()}

            nullable = False
            node_type = result.get("type")
            if isinstance(node_type, list):
                non_null_types = [value for value in node_type if value != "null"]
                nullable = len(non_null_types) != len(node_type)
                if len(non_null_types) == 1:
                    result["type"] = non_null_types[0]
                elif len(non_null_types) > 1:
                    result["type"] = non_null_types[0]
                else:
                    result.pop("type", None)

            if "enum" in result and isinstance(result["enum"], list):
                result["enum"] = [value for value in result["enum"] if value is not None]
                if not result["enum"]:
                    result.pop("enum", None)

            # Some Anthropic-compatible gateways reject numeric validation keywords.
            result.pop("minimum", None)
            result.pop("maximum", None)
            result.pop("exclusiveMinimum", None)
            result.pop("exclusiveMaximum", None)
            result.pop("multipleOf", None)
            result.pop("minLength", None)
            result.pop("maxLength", None)
            result.pop("pattern", None)
            result.pop("format", None)
            result.pop("minItems", None)
            result.pop("maxItems", None)
            result.pop("uniqueItems", None)

            properties = result.get("properties")
            required = result.get("required")
            if isinstance(properties, dict) and isinstance(required, list):
                filtered_required = []
                for key in required:
                    property_schema = properties.get(key)
                    property_type = property_schema.get("type") if isinstance(property_schema, dict) else None
                    original_property = node.get("properties", {}).get(key, {}) if isinstance(node.get("properties"), dict) else {}
                    original_type = original_property.get("type") if isinstance(original_property, dict) else None
                    is_nullable = isinstance(original_type, list) and "null" in original_type
                    if is_nullable:
                        continue
                    if isinstance(property_type, list) and "null" in property_type:
                        continue
                    filtered_required.append(key)
                result["required"] = filtered_required

            return result

        return transform(copy.deepcopy(schema))

    def _call_text(
        self,
        stage: str,
        system_prompt: str,
        user_content: str,
        max_tokens: int = 4096,
    ) -> str:
        model_name = self._resolve_model(stage)
        start = time.time()
        logger.info("LLM call start", stage=stage, model=model_name, provider="anthropic")

        try:
            response = self.client.messages.create(
                model=model_name,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_content}],
                temperature=0.2,
            )
            latency = time.time() - start
            logger.info(
                "LLM call success",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                stop_reason=getattr(response, "stop_reason", None),
                usage=self._extract_usage(response),
            )
            text = self._extract_text_content(response)
            if text:
                return text
            raise ValueError(f"Empty Anthropic text response for {stage}")
        except anthropic.AuthenticationError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except anthropic.PermissionDeniedError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except anthropic.BadRequestError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except Exception as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise

    def _call_structured(
        self,
        stage: str,
        system_prompt: str,
        user_content: str,
        schema: Dict[str, Any],
        max_tokens: int = 4096,
    ) -> Dict[str, Any]:
        model_name = self._resolve_model(stage)
        start = time.time()
        logger.info("LLM call start", stage=stage, model=model_name, provider="anthropic")

        tool_name = f"{stage}_response"
        try:
            response = self.client.messages.create(
                model=model_name,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_content}],
                temperature=0.2,
                tools=[
                    {
                        "name": tool_name,
                        "description": "Return the final structured response object.",
                        "input_schema": schema,
                        "strict": True,
                    }
                ],
                tool_choice={"type": "tool", "name": tool_name},
            )
            latency = time.time() - start
            logger.info(
                "LLM call success",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                stop_reason=getattr(response, "stop_reason", None),
                usage=self._extract_usage(response),
            )
            tool_input = self._extract_tool_input(response, tool_name)
            if isinstance(tool_input, dict):
                return tool_input
            raise ValueError(f"Anthropic returned no tool payload for {stage}")
        except anthropic.AuthenticationError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except anthropic.PermissionDeniedError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except anthropic.BadRequestError as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise UnretryableLLMError(str(exc)) from exc
        except Exception as exc:
            latency = time.time() - start
            logger.error(
                "LLM call failed",
                stage=stage,
                model=model_name,
                provider="anthropic",
                latency_ms=int(latency * 1000),
                error=str(exc),
            )
            raise

    def _retry_text(
        self,
        stage: str,
        system_prompt: str,
        user_content: str,
        max_tokens: int = 4096,
    ) -> str:
        last_error: Optional[Exception] = None
        for attempt in range(1, settings.ANTHROPIC_MAX_RETRIES + 2):
            try:
                return self._call_text(stage, system_prompt, user_content, max_tokens)
            except UnretryableLLMError:
                raise
            except Exception as exc:
                last_error = exc
                if attempt >= settings.ANTHROPIC_MAX_RETRIES + 1:
                    break
                logger.warning(
                    "LLM request failed, retrying",
                    stage=stage,
                    attempt=attempt,
                    max_attempts=settings.ANTHROPIC_MAX_RETRIES + 1,
                    error=str(exc),
                )
        assert last_error is not None
        raise last_error

    def _load_schema_text(self, schema_filename: str) -> str:
        return (SKILL_BASE / "schemas" / schema_filename).read_text(encoding="utf-8")

    def _load_schema_dict(self, schema_filename: str) -> Dict[str, Any]:
        return json.loads(self._load_schema_text(schema_filename))

    def _schema_default_for_property(self, property_schema: Dict[str, Any]) -> Any:
        schema_type = property_schema.get("type")
        if isinstance(schema_type, list):
            if "array" in schema_type:
                return []
            if "null" in schema_type:
                return None
        if schema_type == "array":
            return []
        if schema_type == "object":
            return {}
        if schema_type == "string":
            return ""
        if schema_type in {"number", "integer"}:
            return None
        if schema_type == "boolean":
            return False
        return None

    def _fill_missing_required_fields(self, data: Dict[str, Any], schema: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(data, dict):
            return data

        filled = copy.deepcopy(data)
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key in filled:
                continue
            property_schema = properties.get(key)
            if property_schema is None:
                continue
            filled[key] = self._schema_default_for_property(property_schema)

        for key, value in list(filled.items()):
            property_schema = properties.get(key)
            if not property_schema:
                continue
            if isinstance(value, dict) and property_schema.get("type") == "object":
                filled[key] = self._fill_missing_required_fields(value, property_schema)
            elif isinstance(value, list):
                item_schema = property_schema.get("items")
                if item_schema and item_schema.get("type") == "object":
                    filled[key] = [
                        self._fill_missing_required_fields(item, item_schema) if isinstance(item, dict) else item
                        for item in value
                    ]
        return filled

    def _summarize_validation_error(self, exc: ValidationError) -> str:
        missing_fields = []
        for err in exc.errors():
            if err.get("type") == "missing":
                location = err.get("loc", ())
                if location:
                    missing_fields.append(".".join(str(part) for part in location))
        if missing_fields:
            return "Missing required fields: " + ", ".join(missing_fields)
        return str(exc)

    def _generate_structured_response(
        self,
        stage: str,
        prompt: str,
        user_content: str,
        schema_filename: str,
        response_model: Type[BaseModel],
        max_tokens: int,
    ) -> BaseModel:
        schema_text = self._load_schema_text(schema_filename)
        schema_dict = self._load_schema_dict(schema_filename)
        tool_schema = self._prepare_tool_schema(schema_dict)
        base_system = (
            prompt
            + f"\n\nYou MUST return a single structured object conforming exactly to this schema:\n{schema_text}\n"
            + "Do not omit required fields. Use null for unknown nullable scalar values and [] for unknown arrays."
        )
        last_error: Optional[Exception] = None
        retry_guidance = ""

        for attempt in range(1, settings.ANTHROPIC_MAX_RETRIES + 2):
            system_prompt = base_system + retry_guidance
            if attempt > 1:
                system_prompt += (
                    "\n\nYour previous response was invalid or incomplete. "
                    "Return the full structured object from the beginning, with every required field present."
                )
            try:
                data = self._call_structured(
                    stage,
                    system_prompt,
                    user_content,
                    tool_schema,
                    max_tokens=max_tokens,
                )
                data = self._fill_missing_required_fields(data, schema_dict)
                return response_model(**data)
            except UnretryableLLMError:
                raise
            except ValidationError as exc:
                last_error = exc
                logger.warning(
                    "Structured response attempt failed",
                    stage=stage,
                    attempt=attempt,
                    max_attempts=settings.ANTHROPIC_MAX_RETRIES + 1,
                    error=str(exc),
                )
                retry_guidance = (
                    "\n\nThe previous response was missing required fields. "
                    + self._summarize_validation_error(exc)
                    + ". Include every required field explicitly."
                )
            except Exception as exc:
                last_error = exc
                if attempt >= settings.ANTHROPIC_MAX_RETRIES + 1:
                    break
                logger.warning(
                    "Structured response attempt failed",
                    stage=stage,
                    attempt=attempt,
                    max_attempts=settings.ANTHROPIC_MAX_RETRIES + 1,
                    error=str(exc),
                )

        assert last_error is not None
        raise last_error

    def redact_pii(self, raw_text: str) -> str:
        if not settings.REDACT_PII:
            return raw_text
        prompt = load_prompt("stage0_5_pii_redaction")
        if not prompt:
            logger.info("PII redaction prompt not found, skipping")
            return raw_text
        system = prompt + "\n\nReturn the redacted text as plain text. Do not add explanations or markdown formatting."
        try:
            return self._retry_text("stage0_5", system, raw_text, max_tokens=4096)
        except Exception:
            logger.error("PII redaction failed, falling back to raw text")
            return raw_text

    def normalize_jd(self, job_description_text: str) -> Stage1Response:
        prompt = load_prompt("stage1_jd_normalization")
        return self._generate_structured_response(
            stage="stage1",
            prompt=prompt,
            user_content=job_description_text,
            schema_filename="stage1_response.schema.json",
            response_model=Stage1Response,
            max_tokens=4096,
        )

    def normalize_resume(self, resume_text: str) -> Stage2Response:
        prompt = load_prompt("stage2_resume_extraction")
        return self._generate_structured_response(
            stage="stage2",
            prompt=prompt,
            user_content=resume_text,
            schema_filename="stage2_response.schema.json",
            response_model=Stage2Response,
            max_tokens=8192,
        )

    def evaluate_resume(
        self,
        jd_object: Dict[str, Any],
        resume_object: Dict[str, Any],
        rubric_weights: Dict[str, int],
    ) -> Stage3Response:
        prompt = load_prompt("stage3_rubric_evaluation")
        user_content = json.dumps(
            {
                "jd_object": jd_object,
                "resume_object": resume_object,
                "rubric_weights": rubric_weights,
            },
            indent=2,
        )
        return self._generate_structured_response(
            stage="stage3",
            prompt=prompt,
            user_content=user_content,
            schema_filename="stage3_response.schema.json",
            response_model=Stage3Response,
            max_tokens=2048,
        )

    def select_rubric_preset(self, jd: Stage1Response) -> Dict[str, int]:
        title = (jd.role_title or "").lower()
        domain = (jd.domain or "").lower()
        combined = title + " " + domain

        keyword_map = {
            "software_engineer": [
                "software engineer", "swe", "backend", "frontend", "fullstack", "developer",
                "associate engineer", "engineer", "ml engineer", "ai engineer",
                "machine learning", "artificial intelligence",
            ],
            "product_manager": ["product manager", "pm", "product owner"],
            "data_analyst": ["data analyst", "data scientist", "analytics"],
            "sales": ["sales", "account executive", "sdr", "business development"],
        }

        for preset, keywords in keyword_map.items():
            for kw in keywords:
                if kw in combined:
                    logger.info("Auto-selected rubric preset", preset=preset, matched=kw)
                    return self.rubric_presets.get(preset, self.rubric_presets["software_engineer"])

        logger.warning("No rubric preset matched, defaulting to software_engineer", title=title, domain=domain)
        return self.rubric_presets["software_engineer"]


llm_gateway = LLMGateway()
