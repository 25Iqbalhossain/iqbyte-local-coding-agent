"""Iqbyte: A local-first AI software engineering agent."""

from __future__ import annotations

try:
    from importlib.metadata import version

    __version__ = version("local-coding-agent")
except Exception:
    __version__ = "0.1.0"

__all__ = ["__version__"]
