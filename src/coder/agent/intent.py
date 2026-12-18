"""Query intent detection for routing user prompts."""

from __future__ import annotations

import re
from enum import StrEnum


class QueryIntent(StrEnum):
    """Classified intent of a user prompt."""

    WHOLE_PROJECT = "whole_project"
    PROJECT_ARCHITECTURE = "project_architecture"
    EXPLICIT_FILE = "explicit_file"
    GENERAL_QUERY = "general_query"
    CREATE_FILE = "create_file"
    EDIT_FILE = "edit_file"
    DEBUG_ERROR = "debug_error"
    IMPLEMENT_FEATURE = "implement_feature"
    RUN_TESTS = "run_tests"
    CREATE_PLAN = "create_plan"
    SEARCH_CODE = "search_code"


FILE_REFERENCE_PATTERN = re.compile(
    r"(?<![\w.-])"
    r"((?:[\w.-]+[\\/])*[\w.-]+\."
    r"(?:py|md|txt|json|toml|yaml|yml|js|ts|tsx|jsx|go|rs|java|sql|sh|ps1))"
    r"(?!\w)",
    re.IGNORECASE,
)

# Test execution patterns
RUN_TESTS_PATTERNS = [
    re.compile(r"\b(?:run|execute)\s+(?:the\s+|all\s+)?(?:unit\s+)?tests?\b", re.IGNORECASE),
    re.compile(r"\b(?:run|execute)\s+pytest\b", re.IGNORECASE),
    re.compile(r"\b(?:run|execute)\s+test\s+suite\b", re.IGNORECASE),
    re.compile(r"^run tests?$", re.IGNORECASE),
    re.compile(r"^pytest\b", re.IGNORECASE),
]

# Plan creation patterns
PLAN_PATTERNS = [
    re.compile(
        r"\b(?:create|make|generate|provide|give\s+me|draw\s+up)\s+(?:an?\s+)?(?:implementation\s+)?plan\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bplan\s+(?:how\s+to\s+|for\s+)?(?:implementing|creating|building|adding|refactoring)\b",
        re.IGNORECASE,
    ),
    re.compile(r"^/plan\b", re.IGNORECASE),
    re.compile(r"\bstep[- ]by[- ]step\s+plan\b", re.IGNORECASE),
]

# Debug / fix bug patterns
DEBUG_PATTERNS = [
    re.compile(
        r"\b(?:fix|debug|troubleshoot|resolve)\s+(?:this\s+|the\s+)?(?:bug|error|issue|problem|failure|traceback|exception)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:fix|solve)\s+(?:the\s+)?failing\s+tests?\b", re.IGNORECASE),
    re.compile(r"\bwhy\s+is\s+(?:this|the\s+test|it)\s+failing\b", re.IGNORECASE),
    re.compile(r"^fix this bug\b", re.IGNORECASE),
]

# Code search patterns
SEARCH_PATTERNS = [
    re.compile(
        r"\b(?:search|find|grep|look)\s+(?:for\s+)?(?:code|symbol|function|class|method|definition|usages?|references?|occurrences?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:search|grep)\s+(?:the\s+)?(?:codebase|repo|repository|project)\s+for\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:search|find|grep|look)\s+(?:for\s+)?[\w_.-]+\s+(?:in|across)\s+(?:the\s+)?(?:codebase|repo|repository|project|files)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bwhere\s+is\s+[\w_]+\s+(?:defined|used|implemented)\b", re.IGNORECASE),
    re.compile(r"\bfind\s+(?:all\s+)?(?:references|usages)\s+of\b", re.IGNORECASE),
]

PATH_PATTERN_STR = (
    r"(?:\.?[\w.-]+[\\/])*[\w.-]+\."
    r"(?:py|md|txt|json|toml|yaml|yml|js|ts|tsx|jsx|go|rs|java|sql|sh|ps1)"
)

# Explicit file creation actions (create/write/make/generate/add a file or script)
CREATE_FILE_PATTERNS = [
    re.compile(
        r"\b(?:implement|write|add|create|build|develop)\b[^\n]{0,160}?\b(?:in|into|to|as)\s*[`'\"]?("
        + PATH_PATTERN_STR
        + r")[`'\"]?",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:create|write|make|generate|add|build|touch)\s+(?:a\s+|an\s+)?(?:new\s+)?(?:python\s+|test\s+|source\s+)?(?:file|script|module)?\s*(?:called|named|at|in)?\s*[`'\"]?("
        + PATH_PATTERN_STR
        + r")[`'\"]?",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:create|write|make|generate|touch)\s+[`'\"]?(" + PATH_PATTERN_STR + r")[`'\"]?",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwrite\s+(?:python\s+)?code\s+(?:that\s+)?(?:makes?|creates?|defines?|saves?\s+to)\s+(?:an?\s+)?[`'\"]?("
        + PATH_PATTERN_STR
        + r")[`'\"]?",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:save|put)\s+(?:the\s+)?(?:code|output|function|script)\s+(?:in|to|into)\s+[`'\"]?("
        + PATH_PATTERN_STR
        + r")[`'\"]?",
        re.IGNORECASE,
    ),
    re.compile(r"\bcreate\s+(?:a\s+)?(?:new\s+)?file\b", re.IGNORECASE),
]

CREATE_FILE_WITHOUT_PATH_PATTERNS = [
    re.compile(
        r"^\s*(?:(?:please|can you|could you|i want you to)\s+)?"
        r"(?:create|write|make|generate)\b.{0,120}?\b(?:file|script|module)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:save|put)\s+(?:it|this|the code|the implementation|them)?\s*"
        r"(?:in|to|into)\s+(?:a|an|the\s+new|new)?\s*"
        r"(?:python\s+|source\s+)?(?:file|script|module)\b",
        re.IGNORECASE,
    ),
]


def _infer_creation_filename(prompt: str) -> str:
    """Create a readable project-relative filename when a create request omits one."""
    subject = ""
    subject_match = re.search(
        r"\b(?:implement(?:ing)?|build(?:ing)?|contain(?:ing)?)\s+"
        r"(?:an?\s+|the\s+)?(.+?)"
        r"(?=\s+(?:and\s+)?(?:save|put)\b|\s+in\s+(?:python|javascript|typescript|java|rust|go)\b|[.!?]|$)",
        prompt,
        re.IGNORECASE,
    )
    if not subject_match:
        subject_match = re.search(
            r"\bwith\s+(?:an?\s+|the\s+)?(.+?)(?=[.!?]|$)",
            prompt,
            re.IGNORECASE,
        )
    if subject_match:
        subject = subject_match.group(1)

    words = re.findall(r"[A-Za-z0-9]+", subject.lower())
    ignored = {"a", "an", "the", "and", "or", "for", "of", "to", "this", "that", "it"}
    words = [word for word in words if word not in ignored][:5]
    stem = "_".join(words) or "generated"

    extension = ".py"
    for language, suffix in (
        ("javascript", ".js"),
        ("typescript", ".ts"),
        ("rust", ".rs"),
        ("java", ".java"),
        ("go", ".go"),
    ):
        if re.search(rf"\b{language}\b", prompt, re.IGNORECASE):
            extension = suffix
            break
    return f"{stem}{extension}"


# Edit file actions
EDIT_FILE_PATTERNS = [
    re.compile(
        r"\b(?:edit|modify|update|change|refactor|patch|rewrite|replace\s+in)\s+[\w.-]+\.(?:py|md|txt|json|toml|yaml|yml|js|ts)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:edit|modify|update|change|refactor)\s+(?:the\s+)?file\b", re.IGNORECASE),
]

# Feature implementation patterns
IMPLEMENT_PATTERNS = [
    re.compile(
        r"\b(?:implement|build|develop)\s+(?:a\s+|an\s+|the\s+)?(?:new\s+)?feature\b", re.IGNORECASE
    ),
    re.compile(r"\badd\s+support\s+for\b", re.IGNORECASE),
]

# Patterns that specifically signal architecture inquiries
ARCHITECTURE_PATTERNS = [
    re.compile(
        r"\b(?:project|system|codebase|app|application|repo|repository)\s+architecture\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\barchitecture\s+of\s+(?:the\s+|this\s+)?(?:project|system|codebase|repo|repository|app|application)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:system|high[- ]level|application|software)\s+design\b", re.IGNORECASE),
    re.compile(
        r"\bhow\s+does\s+(?:the\s+|this\s+)?(?:entire\s+|whole\s+)?(?:system|application)\s+work\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bhow\s+is\s+(?:the\s+|this\s+)?(?:project|codebase|repo|repository|system|app|application)\s+(?:structured|organized|architected)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:project|codebase|module|system)\s+structure\b", re.IGNORECASE),
    re.compile(
        r"\b(?:explain|describe|tell\s+me\s+about|what\s+is)\s+(?:the\s+|this\s+)?(?:project\s+|system\s+|codebase\s+)?architecture\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bhow\s+do\s+(?:the\s+)?(?:components|modules|parts)\s+(?:fit\s+together|interact|communicate|work\s+together)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bhow\s+does\s+(?:this|the)\s+(?:project|codebase|repo|repository|system|application)\s+(?:handle|manage|implement|configure|use|support|store|load|route|track|validate|enforce)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhere\s+(?:is|are)\s+(?:the\s+)?(?:main\s+)?(?:application\s+)?entry[- ]point\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bhow\s+does\s+(?:the\s+)?[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?\s+(?:work|handle|manage|route|interact|communicate|fit)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:where|how)\s+(?:does|do|is|are)\s+(?:the\s+)?(?:checkpoint|authentication|authorization|routing|configuration|context|indexing|deployment|training|verification)\b",
        re.IGNORECASE,
    ),
]

# Patterns that signal whole-project inquiries
PROJECT_OVERVIEW_PATTERNS = [
    re.compile(
        r"\b(?:tell\s+me\s+about|explain|describe|summarize)\s+(?:this\s+|the\s+)?(?:whole\s+|entire\s+)?(?:project|repo|repository|codebase|app|application)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhat\s+(?:am\s+i|are\s+we|is\s+this\s+project|is\s+being)\s+(?:building|built|working\s+on)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhat\s+does\s+(?:this\s+|the\s+)?(?:whole\s+|entire\s+)?(?:project|repo|repository|codebase|app|application|system)\s+do\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:explain|describe|what\s+(?:does|do|are|is))\s+(?:what\s+)?(?:the\s+)?(?:each|all|every|main|key)?\s*modules?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bwhat\s+modules\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+does\s+each\s+module\s+do\b", re.IGNORECASE),
    re.compile(
        r"\bhow\s+does\s+(?:the\s+|this\s+)?(?:entire\s+|whole\s+)?(?:project|codebase|repo|repository|application|app|thing|system)\s+work\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:(?:project|codebase|repo|repository|system)\s+overview|overview\s+of\s+(?:this\s+|the\s+)?(?:project|codebase|repo|repository|system))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:give|provide|show)\s+(?:me\s+)?(?:a\s+|an\s+)?(?:project\s+|codebase\s+)?overview(?:\s+of\s+(?:this\s+|the\s+)?(?:project|codebase|repo|repository|system))?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwalk\s+me\s+through\s+(?:this\s+|the\s+)?(?:project|codebase|repo|repository)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhat\s+is\s+this\s+(?:project|repo|repository|codebase|app|application)(?:\s+about)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhat\s+is\s+the\s+purpose\s+of\s+(?:this\s+|the\s+)?(?:project|repo|repository|codebase|app|application)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bwhole[- ]project\b", re.IGNORECASE),
]

PROJECT_SCOPE_PATTERN = re.compile(
    r"\b(?:project|system|codebase|repo|repository|application|whole|entire)\b",
    re.IGNORECASE,
)


def detect_intent(
    prompt: str,
) -> tuple[QueryIntent, str | None]:
    """Detect whether a user prompt asks about a file, creation, editing, debugging, planning, testing, or general programming.

    Returns:
        A tuple of (QueryIntent, referenced_file_path_or_None).
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return QueryIntent.GENERAL_QUERY, None

    normalized = prompt.strip()

    # Extract any referenced filename
    file_match = FILE_REFERENCE_PATTERN.search(normalized)
    referenced_file = file_match.group(1) if file_match else None
    has_file = referenced_file is not None
    has_project_scope = PROJECT_SCOPE_PATTERN.search(normalized) is not None

    # 1. Run tests intent
    for pattern in RUN_TESTS_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.RUN_TESTS, referenced_file

    # 2. Plan creation intent
    for pattern in PLAN_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.CREATE_PLAN, referenced_file

    # 3. Debug / fix bug intent
    for pattern in DEBUG_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.DEBUG_ERROR, referenced_file

    # 4. Create file intent
    for pattern in CREATE_FILE_PATTERNS:
        match = pattern.search(normalized)
        if match:
            target = referenced_file
            if match.groups() and match.group(1):
                target = match.group(1).strip().strip("'\"`")
                if target.startswith(("./", ".\\")):
                    target = target[2:]
            if not target and any(
                pattern.search(normalized) for pattern in CREATE_FILE_WITHOUT_PATH_PATTERNS
            ):
                target = _infer_creation_filename(normalized)
            return QueryIntent.CREATE_FILE, target

    if not has_file and any(
        pattern.search(normalized) for pattern in CREATE_FILE_WITHOUT_PATH_PATTERNS
    ):
        return QueryIntent.CREATE_FILE, _infer_creation_filename(normalized)

    # Check for prompt like "Can you write Python code that makes an add.py condition..."
    lower = normalized.lower()
    if (
        has_file
        and (
            any(
                verb in lower
                for verb in (
                    "create",
                    "write",
                    "make",
                    "generate",
                    "add",
                    "new file",
                    "touch",
                    "save to",
                    "put into",
                    "build",
                    "implement",
                    "develop",
                )
            )
            or lower.startswith("add ")
        )
        and not any(
            v in lower
            for v in (
                "explain",
                "review",
                "what does",
                "walk through",
                "describe",
                "analyze",
                "how does",
                "what is",
            )
        )
    ):
        clean_target = referenced_file
        if clean_target and clean_target.startswith(("./", ".\\")):
            clean_target = clean_target[2:]
        return QueryIntent.CREATE_FILE, clean_target

    # 5. Edit file intent
    for pattern in EDIT_FILE_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.EDIT_FILE, referenced_file

    if (
        has_file
        and any(
            verb in lower for verb in ("edit", "modify", "update", "change", "refactor", "patch")
        )
        and not any(v in lower for v in ("explain", "review", "what does", "describe"))
    ):
        return QueryIntent.EDIT_FILE, referenced_file

    # 6. Search code / symbols intent
    for pattern in SEARCH_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.SEARCH_CODE, referenced_file

    # 7. Explicit file reference without broader project scope
    if has_file and not has_project_scope:
        return QueryIntent.EXPLICIT_FILE, referenced_file

    # 8. Architecture intent
    for pattern in ARCHITECTURE_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.PROJECT_ARCHITECTURE, referenced_file

    # 9. Whole project intent
    for pattern in PROJECT_OVERVIEW_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.WHOLE_PROJECT, referenced_file

    # 10. If has file and not captured by architecture/overview
    if has_file and referenced_file:
        return QueryIntent.EXPLICIT_FILE, referenced_file

    # 11. Implement feature intent without specific file
    for pattern in IMPLEMENT_PATTERNS:
        if pattern.search(normalized):
            return QueryIntent.IMPLEMENT_FEATURE, None

    return QueryIntent.GENERAL_QUERY, None
