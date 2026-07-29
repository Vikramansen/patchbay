"""Bounded, evidence-producing test execution for agent changes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import subprocess
from time import monotonic
from typing import Sequence


@dataclass(frozen=True)
class VerificationResult:
    command: tuple[str, ...]
    return_code: int | None
    duration_seconds: float
    timed_out: bool
    stdout: str
    stderr: str

    @property
    def passed(self) -> bool:
        return self.return_code == 0 and not self.timed_out

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def run_verification(command: Sequence[str], *, root: str | Path = ".", timeout_seconds: float = 300) -> VerificationResult:
    """Run an argv command without a shell and retain bounded diagnostic output."""
    if not command:
        raise ValueError("verification command cannot be empty")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    started = monotonic()
    try:
        completed = subprocess.run(
            list(command), cwd=Path(root), capture_output=True, text=True, timeout=timeout_seconds, check=False
        )
    except subprocess.TimeoutExpired as error:
        return VerificationResult(tuple(command), None, round(monotonic() - started, 3), True, _truncate(error.stdout), _truncate(error.stderr))
    return VerificationResult(
        tuple(command), completed.returncode, round(monotonic() - started, 3), False,
        _truncate(completed.stdout), _truncate(completed.stderr),
    )


def _truncate(value: str | bytes | None, limit: int = 12_000) -> str:
    if value is None:
        return ""
    text = value.decode(errors="replace") if isinstance(value, bytes) else value
    return text if len(text) <= limit else text[:limit] + "\n… output truncated"
