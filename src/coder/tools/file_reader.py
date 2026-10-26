from pathlib import Path

from coder.exceptions import FileReadError


def read_file(
    file_path: str,
    project_root: str | Path = ".",
    *,
    max_bytes: int = 1_000_000,
) -> str:
    """Read a UTF-8 text file safely from inside a project directory.

    Args:
        file_path: Relative path to the requested project file.
        project_root: Root directory the tool is allowed to access.
        max_bytes: Maximum permitted file size in bytes.

    Returns:
        The decoded text content of the file.

    Raises:
        FileReadError: If the path is invalid, outside the project,
            too large, unreadable, or not valid UTF-8.
    """
    if not file_path or not file_path.strip():
        raise FileReadError("File path cannot be empty.")

    if max_bytes <= 0:
        raise ValueError("max_bytes must be greater than zero.")

    try:
        root = Path(project_root).resolve(strict=True)

        if not root.is_dir():
            raise FileReadError("Project root must be a directory.")

        requested_path = Path(file_path)

        if requested_path.is_absolute():
            raise FileReadError("Absolute file paths are not allowed.")

        target = (root / requested_path).resolve(strict=True)

        # Prevent path traversal outside the project directory.
        if not target.is_relative_to(root):
            raise FileReadError(
                "Access denied: file is outside the project directory."
            )

        if not target.is_file():
            raise FileReadError("The requested path is not a file.")

        file_size = target.stat().st_size

        if file_size > max_bytes:
            raise FileReadError(
                f"File exceeds the maximum size of {max_bytes} bytes."
            )

        content = target.read_bytes()

        # Check again in case the file grew after the initial size check.
        if len(content) > max_bytes:
            raise FileReadError(
                f"File exceeds the maximum size of {max_bytes} bytes."
            )

        return content.decode("utf-8")

    except FileReadError:
        raise
    except (OSError, RuntimeError, UnicodeError) as exc:
        raise FileReadError(
            f"Unable to read project file: {file_path}"
        ) from exc
