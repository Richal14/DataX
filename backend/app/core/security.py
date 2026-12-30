"""Session tokens and the limit on new sessions."""
import threading
import time
from collections import defaultdict
from datetime import datetime

import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"


def create_token(session_key: str, expires_at: datetime) -> str:
    return jwt.encode({"sub": session_key, "exp": expires_at}, get_settings().secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> str | None:
    try:
        return jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM],
                          options={"require": ["exp", "sub"]})["sub"]
    except jwt.PyJWTError:
        return None


class RateLimit:
    """Allows a number of events per key and window. In memory: use a shared store when running several workers."""

    def __init__(self, window_seconds: int) -> None:
        self._window = window_seconds
        self._events: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            for other in [k for k, times in self._events.items() if times[-1] <= now - self._window]:
                del self._events[other]
            recent = [t for t in self._events.get(key, []) if t > now - self._window]
            if len(recent) >= limit:
                return False
            self._events[key] = [*recent, now]
            return True

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


new_sessions = RateLimit(window_seconds=300)
