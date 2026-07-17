"""Small, explicit exact-response cache for Patchbay harnesses."""

from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from time import monotonic


@dataclass(frozen=True)
class CachedResult:
    """A result that remains valid until its optional TTL expires."""

    value: str
    created_at: float
    ttl_seconds: float | None

    def is_valid(self, now: float) -> bool:
        return self.ttl_seconds is None or now - self.created_at < self.ttl_seconds


class ExactCache:
    """Thread-safe in-memory cache keyed by Patchbay's source/task fingerprint.

    This intentionally caches exact fingerprints only. Semantic reuse needs an
    application-specific correctness policy and is therefore not implicit here.
    """

    def __init__(self) -> None:
        self._entries: dict[str, CachedResult] = {}
        self._lock = RLock()

    def get(self, key: str) -> str | None:
        now = monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.is_valid(now):
                return entry.value
            del self._entries[key]
            return None

    def put(self, key: str, value: str, *, ttl_seconds: float | None = None) -> None:
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive when provided")
        with self._lock:
            self._entries[key] = CachedResult(value, monotonic(), ttl_seconds)
