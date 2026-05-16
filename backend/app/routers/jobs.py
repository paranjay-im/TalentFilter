import json
import shutil
from pathlib import Path
from typing import List
from uuid import uuid4

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Candidate, Job, JobEvent
from app.schemas import JobCreateResponse, JobStatusResponse, CandidateResult, Stage1Response, Stage3Response, PipelineStageEvent, JobListItem
from app.services.document_parser import get_job_upload_dir
from app.services.sse_manager import sse_manager
from app.tasks import process_jd, process_resume_pipeline, finalize_job
from celery import chord

logger = structlog.get_logger()
router = APIRouter(prefix="/api/jobs", tags=["jobs"])
settings = get_settings()


def verify_api_key(x_api_key: str = Header(None), api_key: str = None):
    key = x_api_key or api_key
    if not key or key != settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return key


def _parse_event_payload(payload: str | None):
    if not payload:
        return None
    try:
        return json.loads(payload)
    except Exception:
        return None


def _serialize_pipeline_event(event: JobEvent) -> PipelineStageEvent:
    request_payload = _parse_event_payload(event.request_payload)
    response_payload = _parse_event_payload(event.response_payload)
    return PipelineStageEvent(
        scope=event.scope,
        stage=event.stage,
        status=event.status,
        candidate_id=event.candidate_id,
        filename=event.filename,
        started_at=event.started_at,
        completed_at=event.completed_at,
        request=request_payload,
        response=response_payload,
        error_message=event.error_message,
    )


@router.get("", response_model=List[JobListItem])
def list_jobs(
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    jobs = db.query(Job).order_by(Job.updated_at.desc()).all()
    items = []
    for job in jobs:
        candidates = db.query(Candidate).filter(Candidate.job_id == job.id).all()
        scored_count = sum(1 for candidate in candidates if candidate.status == "scored")
        failed_count = sum(1 for candidate in candidates if candidate.status == "failed")
        items.append(
            JobListItem(
                job_id=job.id,
                status=job.status,
                jd_filename=job.jd_filename,
                created_at=job.created_at,
                updated_at=job.updated_at,
                candidate_count=len(candidates),
                scored_count=scored_count,
                failed_count=failed_count,
            )
        )
    return items


@router.post("", response_model=JobCreateResponse)
def create_job(db: Session = Depends(get_db), api_key: str = Depends(verify_api_key)):
    job = Job(status="pending", api_key_used=api_key)
    db.add(job)
    db.commit()
    db.refresh(job)
    logger.info("Job created", job_id=job.id)
    return {"job_id": job.id, "status": job.status, "created_at": job.created_at}


@router.post("/{job_id}/jd")
async def upload_jd(
    job_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Validate
    allowed = {"application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain"}
    ext = Path(file.filename).suffix.lower()
    if file.content_type not in allowed and ext not in {".pdf", ".docx", ".doc", ".txt"}:
        raise HTTPException(status_code=415, detail="Unsupported file type")

    upload_dir = get_job_upload_dir(job_id)
    dest = upload_dir / f"jd{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    job.jd_filename = file.filename
    db.commit()

    # Trigger JD processing asynchronously
    process_jd.delay(job_id, str(dest))

    logger.info("JD uploaded", job_id=job_id, filename=file.filename)
    return {"job_id": job_id, "filename": file.filename, "status": "processing"}


@router.post("/{job_id}/resumes")
async def upload_resumes(
    job_id: str,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if len(files) > settings.MAX_RESUMES_PER_JOB:
        raise HTTPException(status_code=400, detail=f"Max {settings.MAX_RESUMES_PER_JOB} resumes allowed")

    upload_dir = get_job_upload_dir(job_id)
    created = []
    for file in files:
        ext = Path(file.filename).suffix.lower()
        if ext not in {".pdf", ".docx", ".doc", ".txt"}:
            continue
        candidate_id = str(uuid4())
        dest = upload_dir / f"{candidate_id}{ext}"
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)

        cand = Candidate(
            id=candidate_id,
            job_id=job_id,
            filename=file.filename,
            status="pending",
        )
        db.add(cand)
        created.append({"candidate_id": candidate_id, "filename": file.filename})

    db.commit()
    logger.info("Resumes uploaded", job_id=job_id, count=len(created))
    return {"job_id": job_id, "uploaded": created}


@router.post("/{job_id}/start")
def start_screening(
    job_id: str,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.jd_filename:
        raise HTTPException(status_code=400, detail="JD not uploaded")
    if job.status == "failed":
        raise HTTPException(status_code=400, detail=f"JD processing failed: {job.error_message or 'Unknown error'}")
    if not job.jd_object:
        raise HTTPException(status_code=400, detail="JD is still being processed. Please wait a moment and try again.")

    candidates = db.query(Candidate).filter(Candidate.job_id == job_id).all()
    if not candidates:
        raise HTTPException(status_code=400, detail="No resumes uploaded")

    pending_candidates = [candidate for candidate in candidates if candidate.status == "pending"]
    if not pending_candidates:
        raise HTTPException(status_code=400, detail="No new resumes are pending evaluation")

    job.status = "processing"
    job.error_message = None
    db.commit()

    upload_dir = get_job_upload_dir(job_id)
    tasks = []
    for cand in pending_candidates:
        ext = Path(cand.filename).suffix.lower()
        file_path = upload_dir / f"{cand.id}{ext}"
        tasks.append(process_resume_pipeline.s(job_id, cand.id, str(file_path)))

    # Run all resume pipelines in parallel, then finalize
    chord(tasks)(finalize_job.si(job_id))

    logger.info("Screening started", job_id=job_id, resumes=len(tasks))
    return {"job_id": job_id, "status": "processing", "resumes": len(tasks)}


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job_status(
    job_id: str,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    candidates = db.query(Candidate).filter(Candidate.job_id == job_id).all()
    candidate_results = []
    for c in candidates:
        stage3 = None
        if c.stage3_response:
            try:
                stage3 = Stage3Response(**json.loads(c.stage3_response))
            except Exception:
                pass
        candidate_results.append(
            CandidateResult(
                candidate_id=c.id,
                filename=c.filename,
                status=c.status,
                overall_score=c.overall_score,
                recommendation=c.recommendation,
                one_line_summary=stage3.one_line_summary if stage3 else None,
                stage3_response=stage3,
                error_message=c.error_message,
            )
        )

    # Sort by score descending
    candidate_results.sort(key=lambda x: (x.overall_score or -1), reverse=True)

    jd_obj = None
    if job.jd_object:
        try:
            jd_obj = Stage1Response(**json.loads(job.jd_object))
        except Exception:
            pass

    pipeline_events = [
        _serialize_pipeline_event(event)
        for event in db.query(JobEvent).filter(JobEvent.job_id == job_id).order_by(JobEvent.created_at.desc()).all()
    ]

    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        jd_filename=job.jd_filename,
        rubric_preset=job.rubric_preset,
        jd_object=jd_obj,
        created_at=job.created_at,
        updated_at=job.updated_at,
        error_message=job.error_message,
        candidates=candidate_results,
        pipeline_events=pipeline_events,
    )


@router.get("/{job_id}/events")
async def job_events(
    job_id: str,
    request: Request,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
    api_key_query: str = None,
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    pubsub = sse_manager.subscribe(job_id)

    async def event_generator():
        import asyncio
        loop = asyncio.get_event_loop()
        try:
            while True:
                if await request.is_disconnected():
                    break
                # Run blocking get_message() in thread pool to avoid blocking the event loop
                message = await loop.run_in_executor(
                    None, lambda: pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                )
                if message and message["type"] == "message":
                    yield f"data: {message['data']}\n\n"
        finally:
            pubsub.unsubscribe()
            pubsub.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")
