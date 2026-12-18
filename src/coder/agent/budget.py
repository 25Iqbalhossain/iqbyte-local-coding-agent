"""Token estimation and context budget management for local LLMs."""

from __future__ import annotations

import re
from collections.abc import Sequence

from coder.config import settings

# Regex to split on code tokens, words, symbols, whitespace
TOKEN_SPLIT_PATTERN = re.compile(r"\w+|[^\w\s]|\s+")


def estimate_tokens(text: str) -> int:
    """Estimate the number of tokens in a text string for a local LLM.

    Uses conservative tokenization heuristics suitable for code and text:
    - Counts tokens based on subword boundaries and punctuation.
    - Factors in character length (average 3.5 - 4 chars per token).
    - Guarantees non-zero for non-empty text.
    """
    if not text:
        return 0

    # Heuristic 1: character-based conservative estimate (~3.5 chars per token for code/whitespace)
    char_estimate = (len(text) + 3) // 4

    # Heuristic 2: token split regex matching punctuation, symbols, and words
    splits = len(TOKEN_SPLIT_PATTERN.findall(text))

    # Take the conservative maximum of token splits and character heuristic
    return max(char_estimate, splits)


def estimate_messages_tokens(messages: Sequence[dict[str, str]]) -> int:
    """Estimate total tokens across a list of chat messages, including framing overhead."""
    total = 0
    for msg in messages:
        # Per-message formatting overhead (~4 tokens for role, framing delimiters)
        total += 4
        content = msg.get("content", "")
        if content:
            total += estimate_tokens(content)
        name = msg.get("name")
        if name:
            total += estimate_tokens(name)

    total += 3  # Prime assistant response framing
    return total


class ContextBudgetManager:
    """Manage and enforce context token limits to prevent model overflow."""

    def __init__(
        self,
        max_context_tokens: int | None = None,
        reserved_generation_tokens: int | None = None,
    ) -> None:
        self.max_context_tokens = (
            max_context_tokens if max_context_tokens is not None else settings.max_context_tokens
        )
        self.reserved_generation_tokens = (
            reserved_generation_tokens
            if reserved_generation_tokens is not None
            else settings.reserved_generation_tokens
        )

        if self.max_context_tokens < 128:
            raise ValueError("max_context_tokens must be at least 128.")

        if self.reserved_generation_tokens < 16:
            raise ValueError("reserved_generation_tokens must be at least 16.")

        if self.reserved_generation_tokens >= self.max_context_tokens:
            raise ValueError("reserved_generation_tokens must be less than max_context_tokens.")

    @property
    def max_prompt_tokens(self) -> int:
        """Maximum tokens available for prompt inputs before model generation begins."""
        return self.max_context_tokens - self.reserved_generation_tokens

    def fit_prompt(self, text: str, max_tokens: int | None = None) -> str:
        """Trim a single text prompt to stay within token budget."""
        budget = max_tokens if max_tokens is not None else self.max_prompt_tokens
        if budget <= 0:
            return ""
        if estimate_tokens(text) <= budget:
            return text

        marker = "\n\n[Context truncated to fit token budget...]"
        marker = marker if estimate_tokens(marker) < budget else ""
        target_budget = budget - estimate_tokens(marker)

        # Binary search for exact cutoff that fits within target budget
        low, high = 0, len(text)
        best_cutoff = 0
        while low <= high:
            mid = (low + high) // 2
            cand = text[:mid]
            if estimate_tokens(cand) <= target_budget:
                best_cutoff = mid
                low = mid + 1
            else:
                high = mid - 1

        fitted = text[:best_cutoff] + marker
        while estimate_tokens(fitted) > budget and best_cutoff > 0:
            best_cutoff -= 1
            fitted = text[:best_cutoff] + marker
        return fitted

    def fit_messages(
        self,
        messages: Sequence[dict[str, str]],
        max_prompt_tokens: int | None = None,
    ) -> list[dict[str, str]]:
        """Fit a conversation history into the available prompt token budget.

        Strategy:
        1. Always preserve the system prompt (first message).
        2. Always preserve the latest user message (last message).
        3. If latest user message itself is larger than budget, trim its context attachments.
        4. Include as many recent conversation turns as fit within budget.
        """
        budget = max_prompt_tokens if max_prompt_tokens is not None else self.max_prompt_tokens
        if not messages:
            return []

        result = [dict(m) for m in messages]
        if budget <= 0:
            return []

        system_msg = result[0] if result and result[0].get("role") == "system" else None
        last_msg = result[-1]
        history_pool = result[1:-1] if system_msg and len(result) > 1 else result[:-1]
        mandatory = [dict(system_msg)] if system_msg else []
        if not mandatory or last_msg is not system_msg:
            mandatory.append(dict(last_msg))

        # Message framing and assistant priming have a fixed minimum cost.
        available_content = budget - (4 * len(mandatory)) - 3
        if available_content < 0:
            return []

        if system_msg and last_msg is not system_msg:
            system_content_budget = min(
                estimate_tokens(system_msg.get("content", "")),
                max(0, available_content // 3),
            )
            system_msg["content"] = self.fit_prompt(
                system_msg.get("content", ""), system_content_budget
            )
            available_content -= estimate_tokens(system_msg["content"])

        last_msg["content"] = self.fit_prompt(
            last_msg.get("content", ""),
            max(0, available_content),
        )
        trimmed = [dict(system_msg)] if system_msg else []
        if last_msg is not system_msg:
            trimmed.append(dict(last_msg))

        # Add the newest contiguous history suffix only when it fits in full.
        suffix: list[dict[str, str]] = []
        for prior in reversed(history_pool):
            suffix.insert(0, dict(prior))
            trial = ([dict(system_msg)] if system_msg else []) + suffix + [dict(last_msg)]
            if estimate_messages_tokens(trial) <= budget:
                trimmed = trial
            else:
                break

        if estimate_messages_tokens(trimmed) > budget:
            # Account for estimator framing exactly, including oversized system text.
            fixed_cost = 4 * len(trimmed) + 3
            content_budget = max(0, budget - fixed_cost)
            if system_msg and len(trimmed) > 1:
                system_budget = min(
                    estimate_tokens(trimmed[0].get("content", "")), content_budget // 3
                )
                trimmed[0]["content"] = self.fit_prompt(
                    trimmed[0].get("content", ""), system_budget
                )
                content_budget -= estimate_tokens(trimmed[0]["content"])
            if trimmed:
                trimmed[-1]["content"] = self.fit_prompt(
                    trimmed[-1].get("content", ""), content_budget
                )
        return trimmed if estimate_messages_tokens(trimmed) <= budget else []
