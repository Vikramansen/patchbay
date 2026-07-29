"""Exact-response caches. Semantic reuse is intentionally out of scope."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sqlite3
from threading import RLock
from time import time
from typing import Protocol


class ResponseCache(Protocol):
    def get(self, key: str) -> str | None: ...
    def put(self, key: str, value: str, *, ttl_seconds: float | None = None) -> None: ...


@dataclass(frozen=True)
class CachedResult:
    value: str
    created_at: float
    ttl_seconds: float | None

    def is_valid(self, now: float) -> bool:
        return self.ttl_seconds is None or now - self.created_at < self.ttl_seconds


class ExactCache:
    """Thread-safe in-memory cache for a single process."""

    def __init__(self) -> None:
        self._entries: dict[str, CachedResult] = {}
        self._lock = RLock()

    def get(self, key: str) -> str | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.is_valid(time()):
                return entry.value
            del self._entries[key]
            return None

    def put(self, key: str, value: str, *, ttl_seconds: float | None = None) -> None:
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive when provided")
        with self._lock:
            self._entries[key] = CachedResult(value, time(), ttl_seconds)


class SQLiteCache:
    """Persistent exact cache suitable for a local CLI or CI runner.

    Values are stored only on the local filesystem. Use a repository-local path
    only when storing model responses is appropriate for that repository.
    """

    def __init__(self, database: str | Path) -> None:
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, value TEXT NOT NULL, created_at REAL NOT NULL, ttl_seconds REAL)"
        )
        self._connection.commit()

    def get(self, key: str) -> str | None:
        row = self._connection.execute(
            "SELECT value, created_at, ttl_seconds FROM responses WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        value, created_at, ttl_seconds = row
        if ttl_seconds is None or time() - created_at < ttl_seconds:
            return str(value)
        self._connection.execute("DELETE FROM responses WHERE key = ?", (key,))
        self._connection.commit()
        return None

    def put(self, key: str, value: str, *, ttl_seconds: float | None = None) -> None:
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive when provided")
        self._connection.execute(
            "INSERT OR REPLACE INTO responses(key, value, created_at, ttl_seconds) VALUES (?, ?, ?, ?)",
            (key, value, time(), ttl_seconds),
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()
