"""Repository discovery, traversal, and change detection."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from coder.config import settings
from coder.exceptions import RepositoryError
from coder.repository.ignore import IgnoreRuleManager
from coder.safety.secrets import is_binary_file


@dataclass(slots=True)
class FileInfo:
    """Metadata for a scanned project file."""

    rel_path: str
    abs_path: Path
    size: int
    mtime: float
    content_hash: str


class RepositoryScanner:
    """Discover, filter, and track files across a repository safely."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        ignore_manager: IgnoreRuleManager | None = None,
        max_file_bytes: int | None = None,
        max_files: int | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        if not self.project_root.is_dir():
            raise RepositoryError(f"Project root is not a directory: {self.project_root}")

        self.ignore_manager = ignore_manager or IgnoreRuleManager(self.project_root)
        self.max_file_bytes = (
            max_file_bytes if max_file_bytes is not None else settings.max_file_bytes
        )
        self.max_files = (
            max_files if max_files is not None else settings.max_project_files
        )

    @staticmethod
    def compute_hash(path: Path) -> str:
        """Compute SHA-256 digest of file contents safely."""
        hasher = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                while chunk := f.read(65536):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except OSError:
            return ""

    def scan(self) -> dict[str, FileInfo]:
        """Scan project files, returning mapping of relative path to FileInfo."""
        results: dict[str, FileInfo] = {}

        try:
            entries = self._walk_safe(self.project_root)
        except OSError as exc:
            raise RepositoryError(f"Failed to scan directory {self.project_root}: {exc}") from exc

        count = 0
        for path in entries:
            if count >= self.max_files:
                break

            try:
                stat = path.stat()
            except OSError:
                continue

            if stat.st_size > self.max_file_bytes:
                continue

            if is_binary_file(path):
                continue

            rel_posix = path.relative_to(self.project_root).as_posix()
            file_hash = self.compute_hash(path)

            results[rel_posix] = FileInfo(
                rel_path=rel_posix,
                abs_path=path,
                size=stat.st_size,
                mtime=stat.st_mtime,
                content_hash=file_hash,
            )
            count += 1

        return results

    def _walk_safe(self, current_dir: Path) -> list[Path]:
        """Safely walk directories without escaping project root or traversing symlinks."""
        discovered: list[Path] = []

        try:
            entries = sorted(current_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except (OSError, PermissionError):
            return discovered

        for entry in entries:
            # Check for symlink escapes
            if entry.is_symlink():
                try:
                    resolved = entry.resolve()
                    if not resolved.is_relative_to(self.project_root):
                        continue
                except (OSError, RuntimeError):
                    continue

            is_dir = entry.is_dir()
            if self.ignore_manager.should_ignore(entry, is_dir=is_dir):
                continue

            if is_dir:
                discovered.extend(self._walk_safe(entry))
            elif entry.is_file():
                discovered.append(entry)

        return discovered

    def detect_changes(
        self,
        previous_state: dict[str, FileInfo],
        current_state: dict[str, FileInfo] | None = None,
    ) -> tuple[list[str], list[str], list[str]]:
        """Compare current state with previous state to detect added, modified, deleted files."""
        current = current_state if current_state is not None else self.scan()

        prev_paths = set(previous_state.keys())
        curr_paths = set(current.keys())

        added = sorted(curr_paths - prev_paths)
        deleted = sorted(prev_paths - curr_paths)
        modified = []

        for common in prev_paths & curr_paths:
            old_info = previous_state[common]
            new_info = current[common]
            # Fast check size + mtime, fallback to hash
            if old_info.size != new_info.size or old_info.content_hash != new_info.content_hash:
                modified.append(common)

        return added, sorted(modified), deleted
