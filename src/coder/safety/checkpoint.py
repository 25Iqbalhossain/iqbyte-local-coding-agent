"""Safe checkpoint creation and rollback system without destructive git reset."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from coder.exceptions import CheckpointError


@dataclass(slots=True)
class CheckpointRecord:
    """Metadata for an agent snapshot."""

    checkpoint_id: str
    timestamp: float
    description: str
    files: list[str]
    is_git: bool
    created_files: list[str] = field(default_factory=list)


class GitCheckpointManager:
    """Manage non-destructive checkpoints and rollbacks for agent modifications."""

    def __init__(self, project_root: str | Path = ".") -> None:
        self.project_root = Path(project_root).resolve()
        self.checkpoint_dir = self.project_root / ".coder" / "checkpoints"
        self.is_git = self._check_git_available()

    def _check_git_available(self) -> bool:
        """Check if project root is inside an initialized git working tree."""
        if not (self.project_root / ".git").exists():
            return False
        try:
            res = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=self.project_root,
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            return res.returncode == 0 and "true" in res.stdout.strip().lower()
        except (subprocess.TimeoutExpired, OSError):
            return False

    def create_checkpoint(
        self,
        description: str,
        files: list[str] | None = None,
    ) -> str:
        """Snapshot targeted files before modification without touching git index or working tree."""
        checkpoint_id = f"cp_{int(time.time() * 1000)}"
        cp_path = self.checkpoint_dir / checkpoint_id
        cp_path.mkdir(parents=True, exist_ok=True)

        tracked_files: list[str] = []
        created_files: list[str] = []
        target_files = files or []

        # If specific files are given, back up existing ones or note pending creations
        if target_files:
            for f in target_files:
                abs_f = (self.project_root / f).resolve()
                if abs_f.is_file() and abs_f.is_relative_to(self.project_root):
                    backup_dest = cp_path / "files" / f
                    backup_dest.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        shutil.copy2(abs_f, backup_dest)
                        tracked_files.append(f)
                    except OSError as exc:
                        raise CheckpointError(f"Failed to backup file '{f}': {exc}") from exc
                elif not abs_f.exists() and abs_f.is_relative_to(self.project_root):
                    created_files.append(f)

        meta = CheckpointRecord(
            checkpoint_id=checkpoint_id,
            timestamp=time.time(),
            description=description,
            files=tracked_files,
            is_git=self.is_git,
            created_files=created_files,
        )

        try:
            (cp_path / "meta.json").write_text(
                json.dumps(asdict(meta), indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            raise CheckpointError(f"Failed to record checkpoint metadata: {exc}") from exc

        return checkpoint_id

    def get_diff(self, file_path: str | None = None) -> str:
        """Inspect actual git diff or file changes cleanly."""
        if not self.is_git:
            return "Git is not available in this project."

        cmd = ["git", "diff"]
        if file_path:
            cmd.extend(["--", file_path])

        try:
            proc = subprocess.run(
                cmd,
                cwd=self.project_root,
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            return proc.stdout.strip()
        except (subprocess.TimeoutExpired, OSError) as exc:
            return f"Error retrieving git diff: {exc}"

    def rollback(self, checkpoint_id: str) -> bool:
        """Undo agent modifications by restoring snapshot files. Never uses git reset --hard."""
        cp_path = self.checkpoint_dir / checkpoint_id
        meta_path = cp_path / "meta.json"

        if not meta_path.is_file():
            raise CheckpointError(f"Checkpoint '{checkpoint_id}' not found.")

        try:
            meta_data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise CheckpointError(f"Corrupt checkpoint metadata: {exc}") from exc

        files_to_restore = meta_data.get("files", [])
        files_dir = cp_path / "files"

        # Restore modified files
        for f in files_to_restore:
            backup_file = files_dir / f
            dest_file = self.project_root / f

            if backup_file.is_file():
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(backup_file, dest_file)
                except OSError as exc:
                    raise CheckpointError(f"Failed to restore file '{f}': {exc}") from exc

        # Remove created files
        for f in meta_data.get("created_files", []):
            dest_file = self.project_root / f
            if dest_file.is_file():
                try:
                    dest_file.unlink()
                except OSError as exc:
                    raise CheckpointError(f"Failed to remove created file '{f}': {exc}") from exc

        return True

    def get_last_checkpoint_id(self) -> str | None:
        """Return the ID of the most recent checkpoint, if any."""
        checkpoints = self.list_checkpoints()
        if checkpoints:
            return checkpoints[0].get("checkpoint_id")
        return None

    def rollback_latest(self) -> bool:
        """Roll back the most recent checkpoint."""
        latest_id = self.get_last_checkpoint_id()
        if not latest_id:
            raise CheckpointError("No checkpoints available to roll back.")
        return self.rollback(latest_id)

    def list_checkpoints(self) -> list[dict[str, Any]]:
        """List all available snapshots."""
        if not self.checkpoint_dir.is_dir():
            return []

        records = []
        for entry in sorted(self.checkpoint_dir.iterdir(), reverse=True):
            meta_file = entry / "meta.json"
            if meta_file.is_file():
                try:
                    data = json.loads(meta_file.read_text(encoding="utf-8"))
                    records.append(data)
                except (json.JSONDecodeError, OSError, ValueError):
                    continue
        return records
