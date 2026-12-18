"""Client for an OpenAI-compatible local inference server."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from typing import Any, Self

from openai import OpenAI, OpenAIError

from coder.agent.budget import ContextBudgetManager
from coder.config import settings
from coder.exceptions import ContextLengthExceededError, InferenceError
from coder.inference.base import BaseInferenceModel, ChatMessage


class LocalModel(BaseInferenceModel):
    """Client for a local LLM served through an OpenAI-compatible API.

    The client works with llama.cpp and other compatible local servers.
    API and connection errors are translated into clean InferenceErrors or
    allowed to propagate to the caller.
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        *,
        timeout: float | None = None,
    ) -> None:
        self.timeout = timeout if timeout is not None else settings.model_timeout
        self.client = client or OpenAI(
            base_url=settings.model_base_url,
            api_key=settings.model_api_key,
            timeout=self.timeout,
            max_retries=2,
        )

    def generate(
        self,
        prompt: str,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Generate a response from a single user prompt."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        return self.generate_chat(
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def generate_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Generate a response from a conversation history."""
        if not messages:
            raise ValueError("At least one chat message is required.")

        for message in messages:
            if not isinstance(message, dict):
                raise TypeError("Each message must be a dictionary.")

            if not message.get("role"):
                raise ValueError("Each message must have a role.")

            if not isinstance(message.get("content"), str):
                raise TypeError("Each message must have string content.")

        output_tokens = (
            max_tokens if max_tokens is not None else settings.reserved_generation_tokens
        )
        self._validate_generation_options(
            temperature=temperature,
            max_tokens=output_tokens,
        )

        generation_messages = [dict(message) for message in messages]
        generated_parts: list[str] = []
        for continuation in range(settings.max_generation_continuations + 1):
            fitted_messages = self._fit_generation_messages(generation_messages, output_tokens)
            if not fitted_messages:
                raise ValueError("Messages cannot fit within the configured context budget.")

            request: dict[str, Any] = {
                "model": settings.model_name,
                "messages": fitted_messages,
                "max_tokens": output_tokens,
            }
            if temperature is not None:
                request["temperature"] = temperature

            try:
                response = self.client.chat.completions.create(**request)
            except OpenAIError as exc:
                self._raise_request_error(exc, "Model request failed")

            if not response.choices:
                raise InferenceError("The local model returned no response choices.")

            choice = response.choices[0]
            content = self._format_choice_content(choice)
            if not content.strip():
                raise InferenceError("The local model returned an empty response.")
            generated_parts.append(content)

            if getattr(choice, "finish_reason", None) != "length":
                break
            if continuation == settings.max_generation_continuations:
                generated_parts.append(
                    "\n\n[Response may be incomplete: configured continuation limit reached.]"
                )
                break
            generation_messages.extend(
                [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": "Continue from the exact point where you stopped. Do not repeat prior text.",
                    },
                ]
            )

        return self._truncate_repetition("".join(generated_parts).strip())

    @staticmethod
    def _format_choice_content(choice: Any) -> str:
        """Return text content or serialize a compatible structured tool call."""
        content = choice.message.content
        tool_calls = getattr(choice.message, "tool_calls", None)
        if (
            (not content or not content.strip())
            and isinstance(tool_calls, (list, tuple))
            and tool_calls
            and hasattr(tool_calls[0], "function")
        ):
            tool_call = tool_calls[0]
            function_name = getattr(tool_call.function, "name", "")
            if isinstance(function_name, str) and function_name:
                raw_arguments = getattr(tool_call.function, "arguments", "{}")
                if isinstance(raw_arguments, str):
                    try:
                        arguments = json.loads(raw_arguments)
                    except (json.JSONDecodeError, ValueError, TypeError):
                        arguments = {"raw": raw_arguments}
                elif isinstance(raw_arguments, dict):
                    arguments = raw_arguments
                else:
                    arguments = {}
                content = json.dumps(
                    {
                        "thought": f"Calling tool {function_name}",
                        "tool": function_name,
                        "arguments": arguments,
                    }
                )
        return content if isinstance(content, str) else ""

    @staticmethod
    def _raise_request_error(exc: OpenAIError, prefix: str) -> None:
        msg = str(exc).lower()
        if any(
            term in msg
            for term in (
                "context_length",
                "context length",
                "maximum context",
                "context size",
                "context window",
                "token limit",
                "too many tokens",
                "exceeds the available context",
                "exceeds context",
            )
        ):
            raise ContextLengthExceededError(f"Model context length exceeded: {exc}") from exc
        raise InferenceError(f"{prefix}: {exc}") from exc

    @staticmethod
    def _fit_generation_messages(
        messages: Sequence[ChatMessage],
        output_tokens: int,
    ) -> list[dict[str, str]]:
        """Fit prompts while reserving the exact token count requested for output."""
        if output_tokens >= settings.max_context_tokens:
            raise ValueError("max_tokens must be less than the configured context window.")
        return ContextBudgetManager(
            reserved_generation_tokens=output_tokens,
        ).fit_messages(messages)

    def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[str]:
        """Yield response text chunks as the model generates them."""
        if not messages:
            raise ValueError("At least one chat message is required.")

        for message in messages:
            if not isinstance(message, dict):
                raise TypeError("Each message must be a dictionary.")

            if not message.get("role"):
                raise ValueError("Each message must have a role.")

            if not isinstance(message.get("content"), str):
                raise TypeError("Each message must have string content.")

        output_tokens = (
            max_tokens if max_tokens is not None else settings.reserved_generation_tokens
        )
        self._validate_generation_options(
            temperature=temperature,
            max_tokens=output_tokens,
        )

        generation_messages = [dict(message) for message in messages]
        generated = ""
        generated_chunks: list[str] = []
        emitted_chars = 0
        for continuation in range(settings.max_generation_continuations + 1):
            fitted_messages = self._fit_generation_messages(generation_messages, output_tokens)
            if not fitted_messages:
                raise ValueError("Messages cannot fit within the configured context budget.")
            request: dict[str, Any] = {
                "model": settings.model_name,
                "messages": fitted_messages,
                "stream": True,
                "max_tokens": output_tokens,
            }
            if temperature is not None:
                request["temperature"] = temperature
            try:
                response = self.client.chat.completions.create(**request)
            except OpenAIError as exc:
                self._raise_request_error(exc, "Model streaming failed")

            turn_content = ""
            finish_reason = None
            for chunk in response:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if getattr(choice, "finish_reason", None):
                    finish_reason = choice.finish_reason
                content = choice.delta.content
                if isinstance(content, str) and content:
                    generated_chunks.append(content)
                    turn_content += content
                    generated += content
                    spans = self._repetition_removal_spans(generated)
                    cleaned = self._remove_spans(generated, spans)
                    tokens = list(re.finditer(r"\S+", generated))
                    hold_tokens = 2 * 10 * 3
                    if not spans and len(tokens) <= hold_tokens:
                        continue
                    if len(tokens) > hold_tokens:
                        safe_raw_end = tokens[len(tokens) - hold_tokens].start()
                        removed_before_safe_end = sum(
                            max(0, min(end, safe_raw_end) - start)
                            for start, end in spans
                            if start < safe_raw_end
                        )
                        safe_clean_end = safe_raw_end - removed_before_safe_end
                        if safe_clean_end > emitted_chars:
                            yield cleaned[emitted_chars:safe_clean_end]
                            emitted_chars = safe_clean_end

            if finish_reason != "length":
                break
            if continuation == settings.max_generation_continuations:
                marker = "\n\n[Response may be incomplete: configured continuation limit reached.]"
                generated_chunks.append(marker)
                generated += marker
                break
            generation_messages.extend(
                [
                    {"role": "assistant", "content": turn_content},
                    {
                        "role": "user",
                        "content": "Continue from the exact point where you stopped. Do not repeat prior text.",
                    },
                ]
            )

        spans = self._repetition_removal_spans(generated)
        cleaned = self._remove_spans(generated, spans)
        if not spans and emitted_chars == 0:
            yield from generated_chunks
            return
        if len(cleaned) > emitted_chars:
            yield cleaned[emitted_chars:]

    @staticmethod
    def _truncate_repetition(text: str, *, ngram_size: int = 10, repeats: int = 3) -> str:
        """Remove redundant copies of repeated token sequences without losing the suffix."""
        spans = LocalModel._repetition_removal_spans(
            text,
            ngram_size=ngram_size,
            repeats=repeats,
        )
        return LocalModel._remove_spans(text, spans)

    @staticmethod
    def _repetition_removal_spans(
        text: str,
        *,
        ngram_size: int = 10,
        repeats: int = 3,
    ) -> list[tuple[int, int]]:
        """Find repeated runs, retaining the first copy and the text that follows."""
        tokens = list(re.finditer(r"\S+", text))
        spans: list[tuple[int, int]] = []
        index = 0
        while index + ngram_size * repeats <= len(tokens):
            first = [match.group() for match in tokens[index : index + ngram_size]]
            copies = 1
            while index + ngram_size * (copies + 1) <= len(tokens):
                offset = index + ngram_size * copies
                repeated = [match.group() for match in tokens[offset : offset + ngram_size]]
                if repeated != first:
                    break
                copies += 1
            if copies >= repeats:
                duplicate_start = index + ngram_size
                duplicate_end = index + ngram_size * copies - 1
                end = (
                    tokens[duplicate_end + 1].start()
                    if duplicate_end + 1 < len(tokens)
                    else tokens[duplicate_end].end()
                )
                spans.append((tokens[duplicate_start].start(), end))
                index += ngram_size * copies
            else:
                index += 1
        return spans

    @staticmethod
    def _remove_spans(text: str, spans: list[tuple[int, int]]) -> str:
        """Remove non-overlapping character spans from a response."""
        if not spans:
            return text
        pieces: list[str] = []
        previous_end = 0
        for start, end in spans:
            if start < previous_end:
                continue
            pieces.append(text[previous_end:start])
            previous_end = end
        pieces.append(text[previous_end:])
        return "".join(pieces)

    @staticmethod
    def _validate_generation_options(
        *,
        temperature: float | None,
        max_tokens: int | None,
    ) -> None:
        """Validate optional model generation parameters."""
        if temperature is not None and not 0.0 <= temperature <= 2.0:
            raise ValueError("Temperature must be between 0.0 and 2.0.")

        if max_tokens is not None:
            if isinstance(max_tokens, bool) or max_tokens < 1:
                raise ValueError("max_tokens must be a positive integer.")

            if not isinstance(max_tokens, int):
                raise TypeError("max_tokens must be an integer.")

    def model_info(self) -> dict[str, Any]:
        """Return model metadata, server endpoint, and limits."""
        return {
            "model_name": settings.model_name,
            "base_url": settings.model_base_url,
            "timeout": self.timeout,
            "max_context_tokens": settings.max_context_tokens,
            "reserved_generation_tokens": settings.reserved_generation_tokens,
            "max_generation_continuations": settings.max_generation_continuations,
            "temperature": settings.model_temperature,
            "provider": "llama.cpp",
        }

    def check_connection(self) -> tuple[bool, str | None]:
        """Check whether the local inference server is reachable and responsive."""
        try:
            self.client.models.list()
            return True, None
        except Exception as exc:
            return False, str(exc)

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self.client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        self.close()
