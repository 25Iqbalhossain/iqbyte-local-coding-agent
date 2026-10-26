"""Tests for extended intent routing and file creation versus explanation disambiguation."""

from __future__ import annotations

from coder.agent.intent import QueryIntent, detect_intent


def test_bug_a_intent_routing():
    """Verify Bug A prompt is classified as CREATE_FILE and not EXPLICIT_FILE."""
    prompt = "Can you write Python code that makes an add.py condition, adds two numbers, and returns it?"
    intent, ref = detect_intent(prompt)
    assert intent == QueryIntent.CREATE_FILE
    assert ref == "add.py"


def test_create_file_intent_variants():
    """Verify various file creation phrasing routes to CREATE_FILE."""
    cases = [
        ("Create add.py that defines a function to add two numbers", "add.py"),
        ("Create add.py with a function named add(a, b) that returns a + b.", "add.py"),
        ("Create src/utils/math.py with basic math functions", "src/utils/math.py"),
        ("Create ./add.py with add function", "add.py"),
        ("Write a new file called math_utils.py", "math_utils.py"),
        ("Generate script test_helper.py for test fixtures", "test_helper.py"),
        ("Make a file named server.py with a FastAPI app", "server.py"),
        ("Write nested/service.py for user service", "nested/service.py"),
        ("Make a file at tests/test_calc.py", "tests/test_calc.py"),
        ("Create a Python file implementing BFS and DFS algorithms.", "bfs_dfs_algorithms.py"),
        ("Implement BFS and DFS and save them in a Python file.", "bfs_dfs.py"),
    ]
    for prompt, expected_file in cases:
        intent, ref = detect_intent(prompt)
        assert intent == QueryIntent.CREATE_FILE
        assert ref == expected_file


def test_code_generation_and_explanation_without_file_action_remain_conversational():
    for prompt in (
        "Explain BFS and DFS algorithms.",
        "Write Python code implementing BFS and DFS algorithms.",
    ):
        intent, target = detect_intent(prompt)
        assert intent not in (QueryIntent.CREATE_FILE, QueryIntent.EDIT_FILE)
        assert target is None


def test_implementation_requests_targeting_files_route_to_creation():
    cases = [
        ("Implement the solution in solution.py", "solution.py"),
        ("Create a function named greet in src/greet.py", "src/greet.py"),
        ("Add the implementation to app.py", "app.py"),
    ]

    for prompt, expected_file in cases:
        intent, referenced_file = detect_intent(prompt)
        assert intent == QueryIntent.CREATE_FILE
        assert referenced_file == expected_file


def test_explain_file_intent_variants():
    """Verify file explanation phrasing routes to EXPLICIT_FILE."""
    cases = [
        ("Explain orchestrator.py", "orchestrator.py"),
        ("Tell me about orchestrator.py", "orchestrator.py"),
        ("Explain agent/orchestrator.py", "agent/orchestrator.py"),
        ("What does src/coder/cli.py do?", "src/coder/cli.py"),
        ("Walk through context.py step by step", "context.py"),
        ("Review permissions.py for safety", "permissions.py"),
    ]
    for prompt, expected_file in cases:
        intent, ref = detect_intent(prompt)
        assert intent == QueryIntent.EXPLICIT_FILE
        assert ref == expected_file


def test_edit_file_intent_variants():
    """Verify file editing phrasing routes to EDIT_FILE."""
    cases = [
        ("Edit hello.py to return goodbye instead", "hello.py"),
        ("Modify config.py to increase timeout", "config.py"),
        ("Update test_runner.py with new timeout logic", "test_runner.py"),
        ("Refactor orchestrator.py to use budget manager", "orchestrator.py"),
    ]
    for prompt, expected_file in cases:
        intent, ref = detect_intent(prompt)
        assert intent == QueryIntent.EDIT_FILE
        assert ref == expected_file


def test_run_tests_intent_variants():
    """Verify test running phrasing routes to RUN_TESTS."""
    cases = [
        "run tests",
        "run the unit tests",
        "execute test suite",
        "run pytest",
        "pytest",
    ]
    for prompt in cases:
        intent, _ = detect_intent(prompt)
        assert intent == QueryIntent.RUN_TESTS


def test_debug_error_intent_variants():
    """Verify debugging phrasing routes to DEBUG_ERROR."""
    cases = [
        ("fix this bug in calculator.py", "calculator.py"),
        ("debug this error", None),
        ("why is the test failing", None),
        ("fix failing tests", None),
    ]
    for prompt, expected_file in cases:
        intent, ref = detect_intent(prompt)
        assert intent == QueryIntent.DEBUG_ERROR
        assert ref == expected_file


def test_search_code_intent_variants():
    """Verify code search phrasing routes to SEARCH_CODE."""
    cases = [
        "search for is_secret_file in codebase",
        "find all references of AgentOrchestrator",
        "where is parse_action defined",
        "grep the project for ContextBudgetManager",
    ]
    for prompt in cases:
        intent, _ = detect_intent(prompt)
        assert intent == QueryIntent.SEARCH_CODE


def test_create_plan_intent_variants():
    """Verify plan creation phrasing routes to CREATE_PLAN."""
    cases = [
        "create a plan for implementing git diff inspection",
        "give me an implementation plan for caching",
        "/plan Add support for streaming tools",
        "draw up a step-by-step plan",
    ]
    for prompt in cases:
        intent, _ = detect_intent(prompt)
        assert intent == QueryIntent.CREATE_PLAN
