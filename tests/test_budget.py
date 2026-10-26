"""Tests for token estimation and context-budget management."""

from __future__ import annotations

import pytest

from coder.agent.budget import (
    ContextBudgetManager,
    estimate_messages_tokens,
    estimate_tokens,
)


def test_estimate_tokens_basic():
    """Verify token estimation on plain text and code."""
    assert estimate_tokens("") == 0
    assert estimate_tokens("hello world") >= 2

    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    tokens = estimate_tokens(code)
    assert tokens > 0
    # Conservative estimate should be reasonable
    assert 10 <= tokens <= 35


def test_estimate_messages_tokens():
    """Verify token estimation across chat conversation messages."""
    messages = [
        {"role": "system", "content": "You are a coding assistant."},
        {"role": "user", "content": "Write add.py"},
    ]
    tokens = estimate_messages_tokens(messages)
    assert tokens > 15


def test_context_budget_manager_initialization():
    """Verify validation of budget manager parameters."""
    mgr = ContextBudgetManager(max_context_tokens=2048, reserved_generation_tokens=512)
    assert mgr.max_context_tokens == 2048
    assert mgr.reserved_generation_tokens == 512
    assert mgr.max_prompt_tokens == 1536

    with pytest.raises(ValueError):
        ContextBudgetManager(max_context_tokens=50)

    with pytest.raises(ValueError):
        ContextBudgetManager(max_context_tokens=1000, reserved_generation_tokens=1000)


def test_fit_prompt_within_budget():
    """Verify fit_prompt preserves text when within budget."""
    mgr = ContextBudgetManager(max_context_tokens=1000, reserved_generation_tokens=200)
    text = "Short prompt that easily fits."
    fitted = mgr.fit_prompt(text)
    assert fitted == text


def test_fit_prompt_exceeding_budget():
    """Verify fit_prompt truncates large text exceeding budget."""
    mgr = ContextBudgetManager(max_context_tokens=200, reserved_generation_tokens=50)
    huge_text = "def func():\n    pass\n" * 200
    fitted = mgr.fit_prompt(huge_text, max_tokens=100)
    assert len(fitted) < len(huge_text)
    assert "truncated" in fitted.lower()
    assert estimate_tokens(fitted) <= 120


def test_fit_messages_preserves_system_and_last_user():
    """Verify fit_messages keeps system prompt and latest user prompt."""
    mgr = ContextBudgetManager(max_context_tokens=300, reserved_generation_tokens=50)
    messages = [
        {"role": "system", "content": "SYSTEM PROMPT"},
        {"role": "user", "content": "Question 1 " + "x" * 200},
        {"role": "assistant", "content": "Answer 1 " + "y" * 200},
        {"role": "user", "content": "Question 2 " + "z" * 200},
        {"role": "assistant", "content": "Answer 2 " + "w" * 200},
        {"role": "user", "content": "Final question to preserve"},
    ]

    fitted = mgr.fit_messages(messages, max_prompt_tokens=200)
    assert len(fitted) >= 2
    assert fitted[0]["role"] == "system"
    assert fitted[0]["content"] == "SYSTEM PROMPT"
    assert fitted[-1]["role"] == "user"
    assert "Final question to preserve" in fitted[-1]["content"]


def test_fit_messages_prunes_2061_token_conversation_within_budget():
    """Regression: oversized history is reduced below the prompt token cap."""
    mgr = ContextBudgetManager(max_context_tokens=2048, reserved_generation_tokens=512)
    messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": "y"},
        {"role": "user", "content": "Latest task context " + "z" * 8133},
    ]

    assert estimate_messages_tokens(messages) == 2061
    fitted = mgr.fit_messages(messages)

    assert estimate_messages_tokens(fitted) <= mgr.max_prompt_tokens
    assert fitted[0]["role"] == "system"
    assert fitted[-1]["role"] == "user"
    assert "Latest task context" in fitted[-1]["content"]
    assert all("Earlier" not in message["content"] for message in fitted)


def test_fit_messages_handles_dense_punctuation_and_long_lines():
    """Dense code punctuation and long lines cannot bypass the budget."""
    mgr = ContextBudgetManager(max_context_tokens=256, reserved_generation_tokens=64)
    dense_code = "value=" + "!@#$%^&*()[]{}<>?/\\|;:,." * 100
    messages = [
        {"role": "system", "content": "System"},
        {"role": "user", "content": dense_code},
    ]

    fitted = mgr.fit_messages(messages)

    assert estimate_messages_tokens(fitted) <= mgr.max_prompt_tokens
    assert len(fitted[-1]["content"]) < len(dense_code)


def test_fit_prompt_always_respects_small_explicit_budget():
    mgr = ContextBudgetManager(max_context_tokens=256, reserved_generation_tokens=64)

    for budget in (1, 5, 10, 20):
        assert estimate_tokens(mgr.fit_prompt("x" * 1000, budget)) <= budget
