import hashlib
import logging
from typing import Any, Optional

import redis.asyncio as aioredis

from app.config import get_settings

log = logging.getLogger(__name__)
_settings = get_settings()

_redis: Optional[aioredis.Redis] = None


async def init_redis() -> None:
    global _redis
    try:
        client = aioredis.from_url(
            _settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        await client.ping()
        _redis = client
        log.info("Redis connected.")
    except Exception as exc:
        log.warning("Redis unavailable — cache and dedup disabled. %s", exc)
        _redis = None


async def close_redis() -> None:
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None


def _up() -> bool:
    return _redis is not None


def response_cache_key(email: str, message: str, tier: str) -> str:
    fingerprint = f"{email.lower()}:{message.strip().lower()[:200]}:{tier}"
    return "varynt:response:" + hashlib.sha256(fingerprint.encode()).hexdigest()


def dedup_key(email: str) -> str:
    return f"varynt:dedup:{email.lower()}"


async def get_cached_response(key: str) -> Optional[str]:
    if not _up():
        return None
    try:
        return await _redis.get(key)
    except Exception as exc:
        log.warning("Redis GET error: %s", exc)
        return None


async def cache_response(key: str, value: str) -> None:
    if not _up():
        return
    try:
        await _redis.setex(key, _settings.response_cache_ttl, value)
    except Exception as exc:
        log.warning("Redis SET error: %s", exc)


async def is_duplicate(email: str) -> bool:
    if not _up():
        return False
    try:
        return await _redis.exists(dedup_key(email)) == 1
    except Exception as exc:
        log.warning("Redis dedup check error: %s", exc)
        return False


async def mark_submitted(email: str) -> None:
    if not _up():
        return
    try:
        await _redis.setex(dedup_key(email), _settings.dedup_ttl, "1")
    except Exception as exc:
        log.warning("Redis dedup mark error: %s", exc)


async def health() -> dict[str, Any]:
    if not _up():
        return {"status": "unavailable"}
    try:
        info = await _redis.info("server")
        return {"status": "ok", "version": info.get("redis_version")}
    except Exception:
        return {"status": "error"}
