"""Tests for query intent detection and prompt routing."""

from __future__ import annotations

import pytest

from coder.agent.intent import QueryIntent, detect_intent


@pytest.mark.parametrize(
    "prompt",
    [
        "Tell me about this whole project.",
        "tell me about the project",
        "tell me about this project",
        "What am I building?",
        "what are we building",
        "what am i working on",
        "what are we working on",
        "Explain what each module does.",
        "what does each module do",
        "what do the modules do",
        "explain the modules",
        "what are the main modules",
        "what modules are in this project",
        "What does this codebase do?",
        "what does this project do",
        "what does the system do",
        "how does this app work",
        "how does this whole thing work",
        "Give me a project overview",
        "give me an overview of the project",
        "overview of this codebase",
        "Walk me through the repository",
        "walk me through the codebase",
        "Explain the whole project to me",
        "Tell me about this whole project, including pyproject.toml",
        "what is this project about",
        "what is the purpose of this project",
    ],
)
def test_detect_whole_project_intent(prompt: str):
    """Verify that whole-project questions are routed to WHOLE_PROJECT."""
    intent, _ = detect_intent(prompt)
    assert intent == QueryIntent.WHOLE_PROJECT


@pytest.mark.parametrize(
    "prompt",
    [
        "Explain the project architecture.",
        "How does the entire system work?",
        "What is the system architecture?",
        "Explain the codebase architecture",
        "How is this project structured?",
        "Explain the high level design of the application",
        "tell me about the architecture",
        "how does this system work",
        "how do the modules fit together",
        "how is the codebase organized",
        "Explain the project architecture, e.g. orchestrator.py",
        "How does this project handle checkpoints?",
        "Where is the main entry point?",
        "How does IntentClassifier route queries?",
        "How does the checkpoint system work?",
    ],
)
def test_detect_architecture_intent(prompt: str):
    """Verify that architecture questions are routed to PROJECT_ARCHITECTURE."""
    intent, _ = detect_intent(prompt)
    assert intent == QueryIntent.PROJECT_ARCHITECTURE


@pytest.mark.parametrize(
    ("prompt", "expected_file"),
    [
        ("Explain hello.py", "hello.py"),
        ("Explain `hello.py`", "hello.py"),
        ("Explain \"hello.py\"", "hello.py"),
        ("Explain 'hello.py'", "hello.py"),
        ("Explain the architecture of hello.py", "hello.py"),
        ("What does src/coder/cli.py do?", "src/coder/cli.py"),
        ("Can you review config.py?", "config.py"),
        ("Walk through src/coder/agent/context.py step by step", "src/coder/agent/context.py"),
    ],
)
def test_detect_explicit_file_intent(prompt: str, expected_file: str):
    """Verify that explicit file questions are routed to EXPLICIT_FILE."""
    intent, ref = detect_intent(prompt)
    assert intent == QueryIntent.EXPLICIT_FILE
    assert ref == expected_file


@pytest.mark.parametrize(
    "prompt",
    [
        "How do I reverse a list in Python?",
        "Explain what a decorator is in Python.",
        "What is asyncio and how does event loop work?",
        "Write a quicksort implementation.",
        "How to use Typer in Python?",
        "What is the difference between a list and a tuple?",
        "How does a hash map work?",
        "Explain binary search recursion.",
    ],
)
def test_detect_general_query_intent(prompt: str):
    """Verify that general programming questions do not trigger project context."""
    intent, ref = detect_intent(prompt)
    assert intent == QueryIntent.GENERAL_QUERY
    assert ref is None


def test_detect_empty_or_whitespace_prompt():
    """Verify empty prompts default to general query."""
    assert detect_intent("")[0] == QueryIntent.GENERAL_QUERY
    assert detect_intent("   ")[0] == QueryIntent.GENERAL_QUERY
