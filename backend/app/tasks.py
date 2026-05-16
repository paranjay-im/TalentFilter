import json
from datetime import datetime, timezone
from pathlib import Path

import structlog
from celery import group
from sqlalchemy.orm import Session

from app.celery_app import celery_app
from app.config import get_settings
from app.database import SessionLocal
from app.models import Candidate, Job, JobEvent
from app.schemas import Stage0Response, Stage1Response, Stage2Response, Stage3Response
from app.services.document_parser import parse_document
from app.services.llm_gateway import UnretryableLLMError, llm_gateway
from app.services.sse_manager import sse_manager

logger = structlog.get_logger()
settings = get_settings()


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _preview_text(text: str, limit: int = 4000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n\n...[truncated]"


def _publish_stage_event(
    job_id: str,
    scope: str,
    stage: str,
    status: str,
    *,
    candidate_id: str | None = None,
    filename: str | None = None,
    request_label: str | None = None,
    request_body=None,
    response_label: str | None = None,
    response_body=None,
    error_message: str | None = None,
):
    started_at = _timestamp() if status == "started" else None
    completed_at = _timestamp() if status in {"completed", "failed"} else None
    payload = {
        "scope": scope,
        "stage": stage,
        "status": status,
        "candidate_id": candidate_id,
        "filename": filename,
        "started_at": started_at,
        "completed_at": completed_at,
        "request": {"label": request_label, "body": request_body} if request_label is not None else None,
        "response": {"label": response_label, "body": response_body} if response_label is not None else None,
        "error_message": error_message,
    }
    db = get_db_session()
    try:
        db.add(
            JobEvent(
                job_id=job_id,
                candidate_id=candidate_id,
                scope=scope,
                stage=stage,
                status=status,
                filename=filename,
                request_payload=json.dumps(payload["request"]) if payload["request"] is not None else None,
                response_payload=json.dumps(payload["response"]) if payload["response"] is not None else None,
                error_message=error_message,
                started_at=datetime.fromisoformat(started_at) if started_at else None,
                completed_at=datetime.fromisoformat(completed_at) if completed_at else None,
            )
        )
        db.commit()
    finally:
        db.close()
    sse_manager.publish(job_id, "pipeline.stage", payload)


def get_db_session() -> Session:
    return SessionLocal()


def _get_candidate_filename(candidate_id: str) -> str | None:
    db = get_db_session()
    try:
        cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        return cand.filename if cand else None
    finally:
        db.close()


def _update_job_status(job_id: str, status: str, error_message: str = None):
    db = get_db_session()
    try:
        job = db.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = status
            if error_message:
                job.error_message = error_message
            db.commit()
    finally:
        db.close()


def _update_candidate_status(
    candidate_id: str,
    status: str,
    stage0: Stage0Response = None,
    stage2: Stage2Response = None,
    stage3: Stage3Response = None,
    error_message: str = None,
):
    db = get_db_session()
    try:
        cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if not cand:
            return
        cand.status = status
        if stage0:
            cand.stage0_response = stage0.model_dump_json()
        if stage2:
            cand.stage2_response = stage2.model_dump_json()
        if stage3:
            cand.stage3_response = stage3.model_dump_json()
            cand.overall_score = stage3.overall_score
            cand.recommendation = stage3.recommendation
        if error_message:
            cand.error_message = error_message
        db.commit()
    finally:
        db.close()


@celery_app.task(bind=True, max_retries=1)
def process_jd(self, job_id: str, file_path: str):
    """Stage 0 + Stage 1: Parse JD and normalize it."""
    logger.info("Processing JD", job_id=job_id)
    try:
        path = Path(file_path)
        _publish_stage_event(
            job_id,
            "job",
            "stage0",
            "started",
            filename=path.name,
            request_label="Document",
            request_body={"filename": path.name},
        )
        stage0 = parse_document(path)
        if stage0.char_count == 0:
            raise ValueError("JD extraction yielded empty text")
        _publish_stage_event(
            job_id,
            "job",
            "stage0",
            "completed",
            filename=path.name,
            response_label="Extraction Response",
            response_body={
                "char_count": stage0.char_count,
                "extraction_method": stage0.extraction_method,
                "warnings": stage0.warnings,
                "raw_text_preview": _preview_text(stage0.raw_text),
            },
        )

        _publish_stage_event(
            job_id,
            "job",
            "stage1",
            "started",
            filename=path.name,
            request_label="JD Normalization Request",
            request_body={"job_description_text": _preview_text(stage0.raw_text)},
        )
        stage1 = llm_gateway.normalize_jd(stage0.raw_text)
        rubric_weights = llm_gateway.select_rubric_preset(stage1)

        db = get_db_session()
        try:
            job = db.query(Job).filter(Job.id == job_id).first()
            job.status = "jd_parsed"
            job.jd_object = stage1.model_dump_json()
            job.rubric_preset = json.dumps(rubric_weights)
            db.commit()
        finally:
            db.close()

        _publish_stage_event(
            job_id,
            "job",
            "stage1",
            "completed",
            filename=path.name,
            response_label="JD Normalization Response",
            response_body={
                "jd_object": stage1.model_dump(),
                "rubric_preset": rubric_weights,
            },
        )
        sse_manager.publish(
            job_id,
            "jd.normalized",
            {
                "role_title": stage1.role_title,
                "seniority": stage1.seniority,
                "domain": stage1.domain,
                "rubric_preset": rubric_weights,
            },
        )
        logger.info("JD normalized", job_id=job_id, role=stage1.role_title)
        return {"job_id": job_id, "stage1": stage1.model_dump(), "rubric_weights": rubric_weights}
    except Exception as exc:
        logger.error("JD processing failed", job_id=job_id, error=str(exc))
        _update_job_status(job_id, "failed", str(exc))
        _publish_stage_event(
            job_id,
            "job",
            "stage1",
            "failed",
            filename=Path(file_path).name,
            error_message=str(exc),
        )
        sse_manager.publish(job_id, "error", {"message": f"JD processing failed: {str(exc)}"})
        if isinstance(exc, UnretryableLLMError):
            raise
        raise self.retry(exc=exc, countdown=10)


@celery_app.task(bind=True, max_retries=1)
def process_resume_pipeline(self, job_id: str, candidate_id: str, file_path: str):
    """Stage 0 + 0.5 + 2 + 3 for a single resume."""
    logger.info("Processing resume", job_id=job_id, candidate_id=candidate_id)
    try:
        path = Path(file_path)
        display_filename = _get_candidate_filename(candidate_id) or path.name

        # --- Resume from last successful stage to avoid redundant LLM calls on retry ---
        db = get_db_session()
        try:
            cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
            existing_stage0 = cand.stage0_response
            existing_stage2 = cand.stage2_response
        finally:
            db.close()

        # Stage 0: only re-parse if we don't already have raw text
        if existing_stage0:
            from app.schemas import Stage0Response
            stage0 = Stage0Response(**json.loads(existing_stage0))
        else:
            _publish_stage_event(
                job_id,
                "candidate",
                "stage0",
                "started",
                candidate_id=candidate_id,
                filename=display_filename,
                request_label="Document",
                request_body={"filename": display_filename},
            )
            stage0 = parse_document(path)
            if stage0.char_count == 0:
                raise ValueError("Resume extraction yielded empty text")
            _update_candidate_status(candidate_id, "parsed", stage0=stage0)
            _publish_stage_event(
                job_id,
                "candidate",
                "stage0",
                "completed",
                candidate_id=candidate_id,
                filename=display_filename,
                response_label="Extraction Response",
                response_body={
                    "char_count": stage0.char_count,
                    "extraction_method": stage0.extraction_method,
                    "warnings": stage0.warnings,
                    "raw_text_preview": _preview_text(stage0.raw_text),
                },
            )
            sse_manager.publish(job_id, "resume.processing", {"candidate_id": candidate_id, "filename": display_filename})

        # Stage 0.5 + Stage 2: only re-normalize if we don't already have stage2
        if existing_stage2:
            stage2 = Stage2Response(**json.loads(existing_stage2))
        else:
            # Stage 0.5
            _publish_stage_event(
                job_id,
                "candidate",
                "stage0_5",
                "started",
                candidate_id=candidate_id,
                filename=display_filename,
                request_label="PII Redaction Request",
                request_body={"resume_text": _preview_text(stage0.raw_text)},
            )
            redacted_text = llm_gateway.redact_pii(stage0.raw_text)
            _publish_stage_event(
                job_id,
                "candidate",
                "stage0_5",
                "completed",
                candidate_id=candidate_id,
                filename=display_filename,
                response_label="PII Redaction Response",
                response_body={"redacted_text": _preview_text(redacted_text)},
            )
            # Stage 2
            _publish_stage_event(
                job_id,
                "candidate",
                "stage2",
                "started",
                candidate_id=candidate_id,
                filename=display_filename,
                request_label="Resume Extraction Request",
                request_body={"resume_text": _preview_text(redacted_text)},
            )
            stage2 = llm_gateway.normalize_resume(redacted_text)
            _update_candidate_status(candidate_id, "normalized", stage2=stage2)
            _publish_stage_event(
                job_id,
                "candidate",
                "stage2",
                "completed",
                candidate_id=candidate_id,
                filename=display_filename,
                response_label="Resume Extraction Response",
                response_body=stage2.model_dump(),
            )

        # Fetch JD and rubric (always fresh — read your own writes)
        db = get_db_session()
        try:
            job = db.query(Job).filter(Job.id == job_id).first()
            jd_object = json.loads(job.jd_object) if job.jd_object else {}
            rubric_preset = json.loads(job.rubric_preset) if job.rubric_preset else {}
        finally:
            db.close()

        if not jd_object:
            raise ValueError("JD not yet parsed — cannot score resume")

        # Stage 3
        _publish_stage_event(
            job_id,
            "candidate",
            "stage3",
            "started",
            candidate_id=candidate_id,
            filename=display_filename,
            request_label="Evaluation Request",
            request_body={
                "jd_object": jd_object,
                "resume_object": stage2.model_dump(),
                "rubric_weights": rubric_preset,
            },
        )
        stage3 = llm_gateway.evaluate_resume(jd_object, stage2.model_dump(), rubric_preset)
        _update_candidate_status(candidate_id, "scored", stage3=stage3)
        _publish_stage_event(
            job_id,
            "candidate",
            "stage3",
            "completed",
            candidate_id=candidate_id,
            filename=display_filename,
            response_label="Evaluation Response",
            response_body=stage3.model_dump(),
        )

        sse_manager.publish(
            job_id,
            "resume.scored",
            {
                "candidate_id": candidate_id,
                "filename": display_filename,
                "overall_score": stage3.overall_score,
                "recommendation": stage3.recommendation,
                "one_line_summary": stage3.one_line_summary,
            },
        )
        logger.info("Resume scored", job_id=job_id, candidate_id=candidate_id, score=stage3.overall_score)
        return {"candidate_id": candidate_id, "score": stage3.overall_score, "status": "scored"}
    except Exception as exc:
        logger.error("Resume processing failed", job_id=job_id, candidate_id=candidate_id, error=str(exc))
        _update_candidate_status(candidate_id, "failed", error_message=str(exc))
        _publish_stage_event(
            job_id,
            "candidate",
            "stage3",
            "failed",
            candidate_id=candidate_id,
            filename=display_filename,
            error_message=str(exc),
        )
        sse_manager.publish(
            job_id,
            "error",
            {"candidate_id": candidate_id, "filename": display_filename, "message": str(exc)},
        )
        if isinstance(exc, UnretryableLLMError):
            raise
        if self.request.retries < self.max_retries:
            # Retry: re-raise so Celery schedules the retry
            raise self.retry(exc=exc, countdown=10)
        # Final failure: return a sentinel so the chord still completes
        # and finalize_job can check statuses from the DB.
        logger.warning(
            "Resume pipeline exhausted retries, returning failure sentinel",
            job_id=job_id,
            candidate_id=candidate_id,
        )
        return {"candidate_id": candidate_id, "score": None, "status": "failed"}


@celery_app.task
def finalize_job(job_id: str):
    """Check if all candidates are done and mark job complete or partial_failed."""
    db = get_db_session()
    try:
        job = db.query(Job).filter(Job.id == job_id).first()
        candidates = db.query(Candidate).filter(Candidate.job_id == job_id).all()
        all_done = all(c.status in ("scored", "failed") for c in candidates)
        if all_done and job.status not in ("completed", "partial_failed"):
            failed = [c for c in candidates if c.status == "failed"]
            scored = [c for c in candidates if c.status == "scored"]
            if failed and not scored:
                # Everything failed
                job.status = "failed"
                job.error_message = f"All {len(failed)} resume(s) failed to process"
            elif failed:
                # Some passed, some failed
                job.status = "partial_failed"
                job.error_message = f"{len(failed)} of {len(candidates)} resume(s) failed"
            else:
                job.status = "completed"
            db.commit()
            sse_manager.publish(job_id, "job.completed", {
                "job_id": job_id,
                "status": job.status,
                "scored": len(scored),
                "failed": len(failed),
            })
            logger.info("Job finalized", job_id=job_id, status=job.status,
                        scored=len(scored), failed=len(failed))
    finally:
        db.close()
    return {"job_id": job_id}
