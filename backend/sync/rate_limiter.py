import time

import redis
from django.conf import settings

_r = None


def _redis():
    global _r
    if _r is None:
        _r = redis.Redis.from_url(settings.REDIS_URL)
    return _r


def allow(account_id: int, limit: int, per_seconds: int = 1) -> bool:
    """Fixed-window limiter per channel account (e.g. Amazon: 5 updates/second)."""
    key = f"rl:{account_id}:{int(time.time() // per_seconds)}"
    r = _redis()
    n = r.incr(key)
    if n == 1:
        r.expire(key, per_seconds + 1)
    return n <= limit
