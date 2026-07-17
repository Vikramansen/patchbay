"""Repository discovery with conservative, dependency-free defaults."""

from __future__ import annotations

from pathlib import Path

from .planner import ContextChunk

_IGNORED_DIRECTORIES = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"})
_TEXT_SUFFIXES = frozenset({".c", ".cc", ".cpp", ".css", ".go", ".h", ".html", ".java", ".js", ".json", ".md", ".mjs", ".py", ".rb", ".rs", ".sh", ".toml", ".ts", ".tsx", ".txt", ".yaml", ".yml"})


class RepositoryScanner:
    """Turn a local repository into independently selectable context chunks.

    Files are read locally and never transmitted by this component. A caller
    decides which planned chunks to send to an LLM provider.
    """

    def __init__(self, root: str | Path, *, max_file_bytes: int = 80_000) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"Repository root does not exist: {self.root}")
        if max_file_bytes < 1:
            raise ValueError("max_file_bytes must be positive")
        self.max_file_bytes = max_file_bytes

    def chunks(self) -> tuple[ContextChunk, ...]:
        """Return supported text files in stable path order."""
        chunks: list[ContextChunk] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or any(part in _IGNORED_DIRECTORIES for part in path.parts):
                continue
            if path.suffix.lower() not in _TEXT_SUFFIXES or path.stat().st_size > self.max_file_bytes:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            relative_path = path.relative_to(self.root).as_posix()
            chunks.append(ContextChunk(relative_path, text, _estimate_tokens(text)))
        return tuple(chunks)


def _estimate_tokens(text: str) -> int:
    """A stable fallback estimate: replace with a provider tokenizer in production."""
    return max(1, (len(text) + 3) // 4)
