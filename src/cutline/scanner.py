"""Git-aware, local-only source discovery with Python symbol extraction."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess

from .planner import ContextChunk

_IGNORED_DIRECTORIES = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"})
_IGNORED_NAMES = frozenset({".env", "id_rsa", "id_ed25519"})
_SECRET_SUFFIXES = frozenset({".key", ".pem", ".p12", ".pfx"})
_TEXT_SUFFIXES = frozenset({".c", ".cc", ".cpp", ".css", ".go", ".h", ".html", ".java", ".js", ".json", ".md", ".mjs", ".py", ".rb", ".rs", ".sh", ".toml", ".ts", ".tsx", ".txt", ".yaml", ".yml"})


class RepositoryScanner:
    """Convert a repository into source, symbol, and test-sized evidence units.

    The scanner never performs network I/O. It deliberately skips common secret
    files, generated directories, binary data, and oversized files.
    """

    def __init__(self, root: str | Path, *, max_file_bytes: int = 80_000) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"Repository root does not exist: {self.root}")
        if max_file_bytes < 1:
            raise ValueError("max_file_bytes must be positive")
        self.max_file_bytes = max_file_bytes

    def changed_paths(self, base: str = "HEAD") -> frozenset[str]:
        """Return tracked changes plus untracked files; return empty outside Git."""
        changed: set[str] = set()
        for command in (
            ["git", "diff", "--name-only", base],
            ["git", "ls-files", "--others", "--exclude-standard"],
        ):
            result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, check=False)
            if result.returncode == 0:
                changed.update(line for line in result.stdout.splitlines() if line)
        return frozenset(changed)

    def chunks(self, *, git_base: str | None = None) -> tuple[ContextChunk, ...]:
        """Return stable, independently selectable artifacts from the repository."""
        changed = self.changed_paths(git_base or "HEAD") if git_base is not None else frozenset()
        chunks: list[ContextChunk] = []
        for path in sorted(self.root.rglob("*")):
            if not self._eligible(path):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            relative_path = path.relative_to(self.root).as_posix()
            is_changed = relative_path in changed
            if path.suffix.lower() == ".py":
                chunks.extend(_python_chunks(relative_path, text, is_changed))
            elif path.suffix.lower() in {".ts", ".tsx", ".js", ".mjs"}:
                chunks.extend(_typescript_chunks(relative_path, text, is_changed))
            else:
                chunks.append(_chunk(relative_path, text, _kind_for(relative_path), is_changed))
        return tuple(chunks)

    def _eligible(self, path: Path) -> bool:
        if not path.is_file() or any(
            part in _IGNORED_DIRECTORIES or part.endswith(".egg-info") for part in path.parts
        ):
            return False
        if path.name in _IGNORED_NAMES or path.suffix.lower() in _SECRET_SUFFIXES:
            return False
        return path.suffix.lower() in _TEXT_SUFFIXES and path.stat().st_size <= self.max_file_bytes


def _python_chunks(path: str, text: str, changed: bool) -> list[ContextChunk]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return [_chunk(path, text, _kind_for(path), changed)]
    lines = text.splitlines(keepends=True)
    chunks: list[ContextChunk] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            chunks.extend(_python_assignment_chunks(path, node, lines, changed))
            continue
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start = node.lineno
        end = node.end_lineno or node.lineno
        source = "".join(lines[start - 1:end])
        if source.strip():
            chunks.append(ContextChunk(
                id=f"{path}::{node.name}", text=source, token_estimate=_estimate_tokens(source),
                path=path, kind="test" if _kind_for(path) == "test" else "symbol",
                start_line=start, end_line=end, changed=changed,
            ))
        if isinstance(node, ast.ClassDef):
            chunks.extend(_python_class_members(path, node, lines, changed))
    return chunks or [_chunk(path, text, _kind_for(path), changed)]


def _python_assignment_chunks(
    path: str, node: ast.Assign | ast.AnnAssign, lines: list[str], changed: bool
) -> list[ContextChunk]:
    """Expose type aliases and module constants that do not belong to a class."""
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names = [target.id for target in targets if isinstance(target, ast.Name)]
    if not names:
        return []
    start = node.lineno
    end = node.end_lineno or node.lineno
    source = "".join(lines[start - 1:end])
    return [
        ContextChunk(
            id=f"{path}::{name}", text=source, token_estimate=_estimate_tokens(source),
            path=path, kind="test" if _kind_for(path) == "test" else "symbol",
            start_line=start, end_line=end, changed=changed,
        )
        for name in names
    ]


def _python_class_members(path: str, node: ast.ClassDef, lines: list[str], changed: bool) -> list[ContextChunk]:
    """Expose methods as budget-friendly evidence beside their enclosing class."""
    chunks: list[ContextChunk] = []
    for member in node.body:
        if not isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = member.lineno
        end = member.end_lineno or member.lineno
        source = "".join(lines[start - 1:end])
        if source.strip():
            chunks.append(ContextChunk(
                id=f"{path}::{node.name}.{member.name}", text=source, token_estimate=_estimate_tokens(source),
                path=path, kind="test" if _kind_for(path) == "test" else "symbol",
                start_line=start, end_line=end, changed=changed,
            ))
    return chunks


_JS_DECLARATION = re.compile(
    r"(?m)^(?:"
    r"(?:export\s+)?(?:async\s+)?(?:function|class|interface|type)\s+(?P<declaration>[A-Za-z_$][\w$]*)"
    r"|(?:export\s+)?(?:const|let|var)\s+(?P<variable>[A-Za-z_$][\w$]*)"
    r"|(?P<property>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+)\s*=\s*(?:async\s+)?function\b"
    r")"
)


def _typescript_chunks(path: str, text: str, changed: bool) -> list[ContextChunk]:
    """Extract top-level TypeScript/JavaScript declarations without a runtime dependency.

    This is intentionally conservative; a Tree-sitter adapter can supersede it
    when consumers need language-complete parsing.
    """
    lines = text.splitlines(keepends=True)
    starts = list(_JS_DECLARATION.finditer(text))
    chunks: list[ContextChunk] = []
    for index, match in enumerate(starts):
        start_offset = match.start()
        end_offset = starts[index + 1].start() if index + 1 < len(starts) else len(text)
        source = text[start_offset:end_offset].strip()
        if not source:
            continue
        start_line = text.count("\n", 0, start_offset) + 1
        end_line = start_line + source.count("\n")
        name = next(value for value in match.groupdict().values() if value is not None)
        chunks.append(ContextChunk(
            id=f"{path}::{name}", text=source, token_estimate=_estimate_tokens(source),
            path=path, kind="test" if _kind_for(path) == "test" else "symbol",
            start_line=start_line, end_line=end_line, changed=changed,
        ))
    return chunks or [_chunk(path, text, _kind_for(path), changed)]


def _chunk(path: str, text: str, kind: str, changed: bool) -> ContextChunk:
    return ContextChunk(path, text, _estimate_tokens(text), path=path, kind=kind, start_line=1, end_line=text.count("\n") + 1, changed=changed)


def _kind_for(path: str) -> str:
    if path.endswith((".md", ".rst", ".txt")):
        return "documentation"
    if "/test" in f"/{path}" or path.startswith("test"):
        return "test"
    return "file"


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)
