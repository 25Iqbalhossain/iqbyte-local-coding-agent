"""Ignore rule management and secret path filtering."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from coder.safety.secrets import is_secret_file

DEFAULT_IGNORE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".tox",
        ".nox",
        ".venv",
        "venv",
        "env",
        ".env",
        "node_modules",
        "bower_components",
        "dist",
        "build",
        ".eggs",
        "develop-eggs",
        ".coder",
        ".idea",
        ".vscode",
        ".vs",
    }
)

DEFAULT_IGNORE_EXTENSIONS = frozenset(
    {
        ".pyc",
        ".pyo",
        ".pyd",
        ".so",
        ".dll",
        ".dylib",
        ".exe",
        ".bin",
        ".obj",
        ".o",
        ".a",
        ".lib",
        ".egg",
        ".whl",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".log",
    }
)


class IgnoreRuleManager:
    """Evaluate paths against ignore patterns, .gitignore files, and secret filters."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        custom_patterns: list[str] | None = None,
        load_gitignore: bool = True,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.patterns: list[str] = list(custom_patterns or [])
        if load_gitignore:
            self._load_gitignore()

    def _load_gitignore(self) -> None:
        """Load rules from .gitignore in the project root if present."""
        gitignore_path = self.project_root / ".gitignore"
        if gitignore_path.is_file():
            try:
                content = gitignore_path.read_text(encoding="utf-8", errors="ignore")
                for line in content.splitlines():
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#"):
                        self.patterns.append(stripped)
            except OSError:
                pass

    def should_ignore(self, path: Path | str, is_dir: bool = False) -> bool:
        """Return True if path should be ignored or is secret/binary."""
        p = Path(path)
        rel_path = p
        if p.is_absolute():
            try:
                rel_path = p.relative_to(self.project_root)
            except ValueError:
                return True

        parts = rel_path.parts
        name = p.name

        # 1. Directory component check
        for part in parts:
            if part in DEFAULT_IGNORE_DIRS:
                return True
            if part.endswith(".egg-info"):
                return True

        # 2. Secret check
        if is_secret_file(p):
            return True

        if is_dir:
            return False

        # 3. Binary extension check
        if p.suffix.lower() in DEFAULT_IGNORE_EXTENSIONS:
            return True

        # 4. Pattern matching (.gitignore style)
        rel_posix = rel_path.as_posix()
        for pattern in self.patterns:
            pat = pattern.rstrip("/")
            if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel_posix, pat):
                return True
            if fnmatch.fnmatch(rel_posix, f"{pat}/*") or fnmatch.fnmatch(rel_posix, f"*/{pat}/*"):
                return True
            for part in parts:
                if fnmatch.fnmatch(part, pat):
                    return True

        return False
