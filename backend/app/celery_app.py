from celery import Celery
from app.config import get_settings
from app.logging_config import setup_logging

# Initialise logging (console + rotating file) before Celery sets up its loggers
setup_logging()

settings = get_settings()

celery_app = Celery(
    "talentfilter",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,
    worker_prefetch_multiplier=1,
    worker_concurrency=settings.CELERY_TASK_CONCURRENCY,
    # Explicit startup retry behaviour (required for Celery 6 compatibility)
    broker_connection_retry_on_startup=True,
)
