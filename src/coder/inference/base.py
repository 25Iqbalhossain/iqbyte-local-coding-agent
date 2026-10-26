"""Abstract base class and protocols for inference models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from typing import Any, Self

ChatMessage = dict[str, str]


class BaseInferenceModel(ABC):
    """Abstract interface for local and remote inference models."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Generate a completion from a single text prompt."""
        ...

    @abstractmethod
    def generate_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Generate a response from conversation message history."""
        ...

    @abstractmethod
    def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[str]:
        """Stream response tokens as an iterator of text chunks."""
        ...

    @abstractmethod
    def model_info(self) -> dict[str, Any]:
        """Return model metadata, endpoint, and hardware-placement parameters."""
        ...

    def close(self) -> None:
        """Release underlying client resources."""

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        self.close()
