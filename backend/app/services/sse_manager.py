import json
from typing import Dict, Any

import redis
import structlog

from app.config import get_settings

logger = structlog.get_logger()
settings = get_settings()


class RedisSSEManager:
    """Redis pub/sub based SSE manager."""

    def __init__(self):
        self._redis = redis.from_url(settings.REDIS_URL, decode_responses=True)

    def _channel(self, job_id: str) -> str:
        return f"sse:{job_id}"

    def publish(self, job_id: str, event: str, data: Dict[str, Any]) -> None:
        channel = self._channel(job_id)
        payload = json.dumps({"event": event, "data": data})
        try:
            self._redis.publish(channel, payload)
            logger.debug("SSE published", job_id=job_id, sse_event=event)
        except Exception as e:
            logger.error("SSE publish failed", job_id=job_id, error=str(e))

    def subscribe(self, job_id: str):
        channel = self._channel(job_id)
        pubsub = self._redis.pubsub()
        pubsub.subscribe(channel)
        return pubsub


sse_manager = RedisSSEManager()
