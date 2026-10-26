"""Detection and filtering of secrets, credentials, and sensitive files."""

from __future__ import annotations

from pathlib import Path

SECRET_FILE_NAMES = frozenset(
    {
        ".env",
        "credentials.json",
        "token.json",
        "tokens.json",
        "secrets.json",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "service_account.json",
    }
)

SECRET_EXTENSIONS = frozenset(
    {
        ".pem",
        ".key",
        ".pkcs12",
        ".pfx",
        ".p12",
        ".kdbx",
        ".keystore",
    }
)

BINARY_EXTENSIONS = frozenset(
    {
        ".pyc",
        ".pyo",
        ".pyd",
        ".so",
        ".dll",
        ".exe",
        ".bin",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".svg",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".wasm",
        ".whl",
        ".ttf",
        ".woff",
        ".woff2",
        ".db",
        ".sqlite",
        ".sqlite3",
    }
)


def is_secret_file(path: Path | str) -> bool:
    """Check if a path or filename represents a secret or credential file."""
    p = Path(path)
    name = p.name.lower()

    if name == ".env" or name.startswith((".env.", ".env_")):
        return True

    if name in SECRET_FILE_NAMES:
        return True

    if p.suffix.lower() in SECRET_EXTENSIONS:
        return True

    for keyword in ("secret", "credential", "private_key", "password", "id_rsa", "id_ed25519", "token"):
        if keyword in name:
            return True

    # Also check directory parts in relative path (e.g. secrets/, .ssh/, .aws/)
    for part in p.parts[:-1]:
        part_lower = part.lower()
        if part_lower in SECRET_FILE_NAMES or part_lower in (".secrets", "secrets", ".ssh", ".aws"):
            return True

    return False


def is_binary_file(path: Path) -> bool:
    """Check if a file appears to be binary by extension or content."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True

    try:
        with open(path, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return True
    except OSError:
        return False

    return False


def redact_secrets(text: str) -> str:
    """Redact identifiable tokens, API keys, and private key blocks from text."""
    import re

    # Redact private key blocks
    text = re.sub(
        r"-----BEGIN [A-Z ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+ PRIVATE KEY-----",
        "[REDACTED PRIVATE KEY]",
        text,
    )
    # Redact bearer tokens
    text = re.sub(
        r"(bearer\s+)[A-Za-z0-9_\-\.]{15,}",
        r"\1[REDACTED TOKEN]",
        text,
        flags=re.IGNORECASE,
    )
    # Redact assignments like api_key = "..." or password: "..."
    text = re.sub(
        r"((?:api[_-]?key|auth[_-]?token|secret|password|private[_-]?key)\s*[:=]\s*['\"])[\w\-\.]{8,}(['\"])",
        r"\1[REDACTED]\2",
        text,
        flags=re.IGNORECASE,
    )
    return text
