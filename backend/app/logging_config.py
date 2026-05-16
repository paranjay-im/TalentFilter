"""
Centralized logging configuration for TalentFilter.

Configures Python stdlib logging with both console and rotating file handlers,
then wires structlog to use those handlers so ALL terminal output is also
persisted to disk at ``data/logs/talentfilter.log``.
"""

import logging
import logging.handlers
from pathlib import Path

import structlog

from app.config import get_settings


def setup_logging() -> None:
    """
    Configure root stdlib logging (console + rotating file) and structlog.

    Safe to call multiple times — idempotent after first invocation.
    """
    settings = get_settings()

    # Ensure the log directory exists
    settings.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file: Path = settings.LOGS_DIR / "talentfilter.log"

    # ---- stdlib root logger ----
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)

    # Avoid adding duplicate handlers on repeated calls (e.g. during tests)
    if not root.handlers:
        # Console handler — mirrors normal terminal output
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)
        console_fmt = logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
        console_handler.setFormatter(console_fmt)
        root.addHandler(console_handler)

        # Rotating file handler — persists everything to disk
        file_handler = logging.handlers.RotatingFileHandler(
            filename=str(log_file),
            maxBytes=10 * 1024 * 1024,  # 10 MB per file
            backupCount=5,               # keep up to 5 rotated files
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)  # always capture debug to file
        file_fmt = logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
        file_handler.setFormatter(file_fmt)
        root.addHandler(file_handler)

    # ---- structlog configuration ----
    # structlog writes through stdlib LoggerFactory so our handlers above
    # automatically receive every structlog call.
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            # Console gets pretty-rendered, file gets JSON for searchability
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Per-handler format: each handler gets its own renderer via ProcessorFormatter
    for handler in root.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.handlers.RotatingFileHandler):
            # Console: pretty human-readable
            handler.setFormatter(
                structlog.stdlib.ProcessorFormatter(
                    processor=structlog.dev.ConsoleRenderer()
                    if settings.DEBUG
                    else structlog.processors.JSONRenderer(),
                )
            )
        elif isinstance(handler, logging.handlers.RotatingFileHandler):
            # File: always JSON for machine-parseable logs
            handler.setFormatter(
                structlog.stdlib.ProcessorFormatter(
                    processor=structlog.processors.JSONRenderer(),
                )
            )

    # Silence noisy third-party loggers
    for noisy in ("uvicorn.access", "engineio", "socketio", "urllib3", "google"):
        logging.getLogger(noisy).setLevel(logging.WARNING)