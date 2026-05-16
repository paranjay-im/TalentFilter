import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship

from app.database import Base, engine


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    status = Column(String(20), nullable=False, default="pending")
    api_key_used = Column(String(100), nullable=True)
    jd_filename = Column(String(255), nullable=True)
    jd_object = Column(Text, nullable=True)  # JSON string
    rubric_preset = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=now_utc)
    updated_at = Column(DateTime, default=now_utc, onupdate=now_utc)
    error_message = Column(Text, nullable=True)

    candidates = relationship("Candidate", back_populates="job", cascade="all, delete-orphan")
    events = relationship("JobEvent", back_populates="job", cascade="all, delete-orphan")


class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("jobs.id"), nullable=False)
    filename = Column(String(255), nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    stage0_response = Column(Text, nullable=True)  # JSON
    stage2_response = Column(Text, nullable=True)  # JSON
    stage3_response = Column(Text, nullable=True)  # JSON
    overall_score = Column(Integer, nullable=True)
    recommendation = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=now_utc)
    updated_at = Column(DateTime, default=now_utc, onupdate=now_utc)
    error_message = Column(Text, nullable=True)

    job = relationship("Job", back_populates="candidates")
    events = relationship("JobEvent", back_populates="candidate")


class JobEvent(Base):
    __tablename__ = "job_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("jobs.id"), nullable=False, index=True)
    candidate_id = Column(String(36), ForeignKey("candidates.id"), nullable=True, index=True)
    scope = Column(String(20), nullable=False)
    stage = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)
    filename = Column(String(255), nullable=True)
    request_payload = Column(Text, nullable=True)
    response_payload = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now_utc)

    job = relationship("Job", back_populates="events")
    candidate = relationship("Candidate", back_populates="events")


# Create tables
Base.metadata.create_all(bind=engine)
