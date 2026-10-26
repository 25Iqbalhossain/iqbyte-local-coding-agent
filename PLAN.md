# IQByte — Master Implementation Plan & Persistent Agent Handoff

> **Status:** Phases 1–8 completed. Review outstanding note on the standalone ML test before release.  
> **Last Updated:** 2026-10-19  
> **Shared Source of Truth:** This document is the authoritative project plan and progress log for all coding agents working on IQByte. Any agent resuming work must inspect this file, verify the current phase and test status, and proceed strictly with the next unfinished task.

## File-Creation Reliability Incident Plan

This section tracks the follow-up request to fix repeated natural-language/code responses instead of reliable file creation. On the Windows workspace, `plan.md` and this existing `PLAN.md` are the same case-insensitive path; existing phase history is preserved.

### Problem and Root-Cause Findings

- Requests such as “Create a Python file implementing BFS and DFS algorithms” contain no filename or supported extension. Existing `CREATE_FILE_PATTERNS` primarily require an extractable path, so `detect_intent` can classify these as `GENERAL_QUERY`; CLI then streams a normal model answer and never invokes filesystem tools.
- `parse_action` treats non-JSON model text as a successful `finish` action. In the orchestrator, response-to-code fallback only writes when a create intent already has `ref_file`; without a classified target, generated code is not executed.
- Parse/verification feedback retries can call the model again with an appended message, but there is no fingerprint guard for an identical unproductive response. Agent retries are bounded by `max_agent_iterations`, yet may still repeat the same explanation unnecessarily.
- Existing write dispatch is `AgentOrchestrator` → `ToolRegistry.execute("write_file")` → `SafeEditor.apply_write_file`; SafeEditor validates paths and Python syntax and reads bytes back after writing. The create-file finish path checks file existence, but does not independently compare it with expected content.
- CLI stream rendering emits each stream piece once (or updates a single Rich `Live` display); it does not explain the missing filesystem operation.
- A live-model smoke also exposed a separate bypass: malformed tool-action JSON can parse as a Python dictionary expression, so AST-only extraction accepted it as source. `BoundedRepairLoop` then used direct `Path.write_text`, bypassing `SafeEditor`; this could put model action payloads on disk during lint repair.

### Relevant Modules

- `src/coder/agent/intent.py`: create/edit/explain classification and requested-path extraction.
- `src/coder/cli.py`: routes engineering intents to the orchestrator; general questions use streaming only.
- `src/coder/agent/action.py`: parses structured actions and maps plain text to `finish`.
- `src/coder/agent/orchestrator.py`: code extraction, tool loop, retry handling, and completion verification.
- `src/coder/tools/registry.py`, `src/coder/safety/editor.py`: safe write dispatch and disk readback verification.
- `tests/test_intent_extended.py`, `tests/test_agent_workflow.py`, `tests/test_cli.py`: intent, filesystem, retry, and CLI regressions.

### Proposed Changes and Verification

- Classify explicit file/script/module creation even without a named path; derive a safe descriptive filename from the requested subject and retain explicit paths when supplied.
- Keep explanation-only prompts in conversational routing. Keep edit routing and overwrite confirmation behavior unchanged.
- Ensure code returned as plain text for a create intent is sent through the existing `write_file` tool, reject AST-shaped action dictionaries in source extraction and SafeEditor, route bounded repairs through SafeEditor, and compare final disk content against expected content before completion.
- Deduplicate already-successful writes in one agent run and fail promptly on an identical unproductive model response; retain bounded repair/iteration behavior and surface filesystem errors.
- Add temporary-directory tests for unnamed BFS/DFS creation, project-root containment and exact content, explanation-only routing, targeted edits, overwrite refusal, write failure, code-without-action handling, repeated responses, and verified completion.
- Verification: targeted intent/agent/CLI tests, full pytest suite, `ruff check .`, and a real local file-write smoke test where feasible.

### Progress Checklist

- [x] Phase 0: Inspect repository and create/update this plan before source changes.
- [x] Phase 1: Trace classification through CLI, parsing, orchestration, tools, disk writes, retries, and rendering; findings recorded above.
- [x] Phase 2: Make explicit file-creation intent reliable with and without a named target.
- [x] Phase 3: Enforce generate → write → content-verify → complete workflow.
- [x] Phase 4: Stop duplicate successful operations and repeated unproductive responses.
- [x] Phase 5: Add the requested regression coverage.
- [x] Phase 6: Run tests/lint/smoke checks and record actual outcomes and remaining limitations.

### Implementation Progress (verified targeted suite)

- Unnamed explicit file requests now infer a descriptive filename (`BFS and DFS` → `bfs_dfs.py`); explicit requested paths retain priority. Explanation and code-only response prompts remain conversational.
- Create-intent code without a structured tool action is extracted and passed to the existing `write_file` tool. Successful writes are tracked once; final verification checks safe project containment, syntax/lint, file presence, and exact expected bytes.
- Identical unproductive create responses fail early with outstanding write errors included. A repeated successful single-file write is not re-executed and may complete only after on-disk verification.
- Targeted verification: `tests/test_intent_extended.py`, `tests/test_agent_workflow.py`, and `tests/test_cli.py` — 50 passed.
- Safety follow-up verification: `tests/test_editor.py`, `tests/test_orchestrator.py`, `tests/test_verifier.py`, `tests/test_agent_workflow.py`, and `tests/test_intent_extended.py` — 63 passed, including malformed action-payload rejection before disk writes.

### Final Verification (2026-10-19)

- Full configured test suite: `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-create-final` — 238 passed.
- Lint: `venv\Scripts\ruff.exe check .` — all checks passed. `git diff --check` — clean.
- Live inference: `LocalModel(timeout=2).check_connection()` returned reachable. The real CLI generation request did not return within approximately three minutes and was interrupted. A provisional `bfs_dfs.py` appeared in the temporary smoke project, but CLI completion and file contents were not verified; later test-temp cleanup removed that directory. Do not treat the live smoke as passed.
- Earlier live output exposed a malformed tool-action payload being extracted/written during repair; the AST action-object guards and SafeEditor-backed repair path now prevent this regression in tests.
- Remaining limitation: a successful, bounded-time live-model end-to-end run remains unconfirmed because the local inference endpoint stalled. Filesystem creation, readback, rollback, and CLI routing are covered by tests using the real temporary filesystem and the existing write layer.
- Changed modules: `src/coder/agent/intent.py`, `src/coder/agent/orchestrator.py`, `src/coder/safety/editor.py`, `src/coder/safety/verifier.py`; regression coverage in `tests/test_intent_extended.py`, `tests/test_agent_workflow.py`, `tests/test_cli.py`, `tests/test_editor.py`, `tests/test_orchestrator.py`, and `tests/test_verifier.py`.

### Follow-up: Placeholder Directory Loop (2026-10-19)

- Reproduced the reported behavior: the model emitted `list_files` with `directory: "path/to/repository"`; the tool returned an empty list for this nonexistent directory, and the unchanged response guard aborted before any `write_file` call.
- For explicit file-creation tasks, the initial user context includes the active project root and required target path. If a single-file request triggers `list_files`, the orchestrator now switches to one bounded code-only generation call and writes through `ToolRegistry`/`SafeEditor` instead of letting the model repeat exploration.
- For single-file write actions, model-provided paths are pinned to the requested target. Missing write content triggers the same code-only recovery. After a successful single-file write, the orchestrator verifies the file and completes without asking the model for redundant follow-up writes. Requests naming multiple files and prompts that also request an explanation preserve the multi-step tool loop.
- Regression tests cover placeholder-directory recovery and path pinning, asserting actual file contents, target location, verification, and bounded model-call counts.
- Verification: focused workflow/CLI/intent suite — 59 passed; full configured suite — 240 passed; Ruff — passed; `git diff --check` — clean. The benchmark regression expectation now reflects one write tool call for a verified single-file create. Live local-model success remains unverified.

### Follow-up: Repeated Stream Text Truncated Valid Answers (2026-10-19)

- Root cause confirmed in `LocalModel.stream`: when a token n-gram repeated three times, the stream broke immediately. For a model that repeats its opening paragraph before continuing, the rest of the answer was discarded, leaving the user with a partial response.
- `generate_chat` and streaming now remove redundant copies of the repeated run while preserving the remaining suffix. Streaming holds a bounded repetition-detection window before emitting that region; short non-repeating responses retain their original chunk streaming behavior.
- Regression coverage now includes repeated response segments followed by distinct concluding text for both streaming and non-streaming paths.
- Verification: focused inference and CLI tests — 30 passed; full configured suite — 240 passed; Ruff — passed; `git diff --check` — clean. A live-model reproduction was not rerun in this turn.

### Follow-up: Long Answers and Token-Limit Continuation (2026-10-19)

- Root cause: the local `.env` explicitly limited total context to 2,048 tokens and output reservation to 512; some generation call paths omitted `max_tokens` entirely and fell back to server defaults. Neither streaming nor non-streaming generation continued after the server returned `finish_reason="length"`.
- Raised project defaults and local/example config to an 8,192-token context with a 2,048-token output budget per request; added `CODER_MAX_CONTINUATIONS=2` (bounded 0–5). README startup commands now require llama-server `-c` to match `CODER_CONTEXT_TOKENS`.
- Every inference request now passes a `max_tokens` value and fits the prompt using that exact output reservation. When output ends by length, generation continues with a no-repeat continuation instruction, bounded by the configured count. If still capped, the CLI receives an explicit incomplete-response marker.
- Added mocked tests for non-streaming and streaming length-stop continuation, config defaults/aliases, and context-aware generation budgeting.
- Verification: focused inference/config/budget/CLI tests — 43 passed; full configured suite — 242 passed; Ruff — passed; `git diff --check` — clean. User must restart llama-server with `-c 8192` for the increased context to take effect; live inference continuation has not been verified in this turn.

### Follow-up: Nested Graph File Request Repeated Without Creation (2026-10-19)

- **Confirmed root cause:** The identical-response guard returned an error immediately on the second repeated model response, before invoking the existing one-shot create-file recovery. The previous nested-path regression only exercised an irrelevant `list_files` action, so it did not cover the reported duplicate-response path.
- **Implementation:** A repeated unproductive create response now gets one bounded code-only recovery attempt when no filesystem action has already failed. Failed writes still preserve and report the actual write error. The recovered or direct Python implementation is checked for task-requested `Graph`, BFS/DFS methods, and a runnable `__main__` example when those are explicitly requested. Requests to run/execute the file invoke the existing safe `run_command` tool and only complete after exit code 0; execution output is included in the result.
- **Regression coverage:** Added the reported `examples/graph_algorithms.py` request with two identical unproductive model responses, then a valid generated implementation. Test verifies actual nested file, class/method/main-guard content, real execution through the command policy, exact traversal output, and bounded model-call count.
- **Verification:** `python -m pytest tests/test_agent_workflow.py -q --basetemp=.pytest-workspace-tmp` — 25 passed. Full `python -m pytest -q --basetemp=.pytest-workspace-tmp` — 243 passed. `python -m ruff check src/coder/agent/orchestrator.py tests/test_agent_workflow.py` — passed. `git diff --check` — clean.
- **Limitation:** The regression uses mocked model responses but writes to a real temporary project directory and runs the generated file with the real local Python executable. A live local-model run remains unverified because inference previously stalled.
- **Files changed for this follow-up:** `src/coder/agent/orchestrator.py`, `tests/test_agent_workflow.py`, and this plan log.

### Follow-up: Invalid Generated File and Repair Loop Falls Back to Duplicate Response (2026-10-19)

- **Confirmed failure sequence:** The model emitted a `write_file` action containing syntactically invalid Python (including an incomplete assignment). The tool's “Successfully wrote … Verified on disk” message confirms persistence/readback, not valid program behavior. The verifier then asked the model for a repair; its repair response was also invalid Python. After bounded repair failed, the orchestrator returned to the original action loop, where another repeated model response produced the generic “stopped after repeating” error rather than a targeted correction explaining that the syntax-repair attempt failed.
- **Implementation:** Create requests now route failed final verification/content checks into a one-shot generation request that includes the actual verifier diagnostic and requests complete valid source. Recovery may overwrite only the file that this same create operation just wrote; the normal pre-existing-file confirmation remains unchanged. Direct write payloads are checked for Python syntax and requested BFS/DFS/class requirements before being accepted. If recovery cannot produce valid content or verification still fails, the agent returns that explicit failure rather than continuing the unchanged action loop or claiming success.
- **Regression coverage:** Added tests for malformed Python in a `write_file` action and for post-write verification failure triggering diagnostics-aware recovery. Existing recovery test still executes generated code using the real local Python process and checks traversal output.
- **Verification:** Focused workflow suite — 27 passed. Full pytest suite — 245 passed. Ruff on modified source/test files — passed. `git diff --check` — clean. Repository-wide `ruff check .` is currently blocked by `I001` in the pre-existing user artifact `examples/graph_algorithms.py`; that artifact was not modified as part of this repair.
- **Remaining limitation:** A live-model run has not been performed. Recovery and file execution are covered by mocked model outputs and real temporary-filesystem/process operations.
- **Files changed for this follow-up:** `src/coder/agent/orchestrator.py`, `tests/test_agent_workflow.py`, and this plan log.

---

## 1. Project Overview

### 1.1 What IQByte Does

IQByte is a local-first, repository-aware AI software engineering agent CLI designed to operate on developer machines under bounded hardware resources (e.g., 4 GB VRAM, 16 GB RAM). It connects to an OpenAI-compatible local inference server (`llama.cpp` hosting open-weight models such as `Qwen2.5-Coder-3B-Instruct`), navigates project repositories using a SQLite FTS5 index and AST symbol parser, creates and modifies source files using atomic diff/patch operations, and guards code changes with deterministic safety and verification checks.

### 1.2 Current Architecture & Execution Flow

1. **Entry Point & CLI (`src/coder/cli.py`)**:
   - Built with Typer and Rich. Supports interactive REPL (`coder` / `iqbyte`), one-shot prompt execution (`coder -p "<prompt>"`), and dedicated subcommands (`status`, `ask`, `plan`, `index`, `search`, `verify`, `benchmark`).
   - Resolves target project directories via `-C` / `--project-dir`.
2. **Intent Routing (`src/coder/agent/intent.py`)**:
   - Classifies user inputs into `WHOLE_PROJECT`, `PROJECT_ARCHITECTURE`, `EXPLICIT_FILE`, `CREATE_FILE`, `EDIT_FILE`, `DEBUG_ERROR`, `RUN_TESTS`, `CREATE_PLAN`, `SEARCH_CODE`, `IMPLEMENT_FEATURE`, or `GENERAL_QUERY`.
   - Directs queries either to context-augmented conversational streaming or to the autonomous tool loop.
3. **Context Management & Budgeting (`src/coder/agent/context.py`, `src/coder/agent/budget.py`)**:
   - `ProjectContextBuilder` generates bounded snapshots of repository structure and key source files while shielding secrets (`.env`, tokens, private keys) and skipping ignored directories.
   - `ContextBudgetManager` enforces a 2,048-token context budget, reserving 512 tokens for model generation, fitting prompts via binary search, and pruning intermediate turns.
4. **Task Planning (`src/coder/agent/planner.py`)**:
   - Generates structured implementation plans with steps, testing strategies, risks, and criteria.
5. **Autonomous Loop & Tool Dispatch (`src/coder/agent/orchestrator.py`, `src/coder/tools/registry.py`)**:
   - Coordinates multi-turn agent execution with JSON action blocks (`write_file`, `edit_file`, `read_file`, `list_files`, `search_files`, `search_code`, `run_command`, `run_tests`, `inspect_git_diff`, `finish`).
6. **Safety, Checkpointing, and Verification (`src/coder/safety/`)**:
   - `ApprovalPolicy` and `CommandPolicy` enforce path-traversal prevention and whitelisted subprocess execution.
   - `GitCheckpointManager` snapshots files in `.coder/checkpoints` for non-destructive rollback.
   - `SafeEditor` provides syntax checking, snippet replacement, and unified diff application.
   - `CodeVerifier` and `BoundedRepairLoop` run syntax, linting, and tests to diagnose and repair errors.
7. **Local Inference (`src/coder/inference/local_model.py`)**:
   - OpenAI HTTP client pointing to `http://127.0.0.1:1234/v1` for local `llama.cpp` inference.

### 1.3 Key Source Directories & Entry Points

- `src/coder/cli.py`: Typer CLI application and interactive REPL entrypoint.
- `src/coder/config.py`: Pydantic settings loading `.env` and defaults.
- `src/coder/exceptions.py`: Custom exception hierarchy for agent failures.
- `src/coder/agent/`: Core agent orchestration, prompt fitting, context assembly, intent classifier, state machine, and planner.
- `src/coder/inference/`: Local LLM HTTP client wrapper and inference runtime benchmarks.
- `src/coder/repository/`: SQLite FTS5 search index, file scanner, gitignore matcher, and AST symbol extractor.
- `src/coder/safety/`: Audit logging, git checkpoints, command execution policies, secret filtering, safe editing, and code verification.
- `src/coder/tools/`: Filesystem tools, file search, code search, patching, and pytest test runner.
- `tests/`: Pytest automated test suite (19 test files covering CLI, tools, safety, context, planner, orchestrator, and inference).

---

## 2. Known Issues Register

| Issue ID     | Description                                                                                                                   | Evidence / Repro Steps                                                                                                                                                                                                                                                                                              | Status        | Affected Modules                                                                                                                                              | Dependencies       | Acceptance Criteria                                                                                                                                                                       | Current State                    |
| :----------- | :---------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | :------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------ | :----------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------- |
| **ISSUE-01** | Missing custom exceptions in `coder.exceptions` (`CodeIndexError`, `RepositoryError`, `ProjectContextError`, `FileReadError`) | Running `pytest tests/test_repository.py` or `iqbyte index` fails with `ImportError: cannot import name 'CodeIndexError' from 'coder.exceptions'`. `RepositoryScanner` also requires `RepositoryError`.                                                                                                             | **CONFIRMED** | `src/coder/exceptions.py`, `src/coder/repository/index.py`, `src/coder/repository/scanner.py`, `src/coder/agent/context.py`, `src/coder/tools/file_reader.py` | None               | All agent exceptions inherit from `CodingAgentError` and are importable from `coder.exceptions`. `pytest tests/test_repository.py` collects cleanly.                                      | **RESOLVED (Phase 1)**           |
| **ISSUE-02** | CLI startup and command crashes caused by unresolved imports and mock connection unpacking                                    | `iqbyte index` and `iqbyte search` crash with `ImportError`. In `src/coder/cli.py`, `ensure_server_available` unpacks `is_ok, err = model.check_connection()`, which crashes with `ValueError: not enough values to unpack` when `model` is a standard `MagicMock(spec=LocalModel)`.                                | **CONFIRMED** | `src/coder/cli.py`, `src/coder/inference/local_model.py`, `tests/test_cli.py`                                                                                 | ISSUE-01           | CLI subcommands import cleanly. `ensure_server_available` safely unpacks connection status. `pytest tests/test_cli.py` and `tests/test_cli_commands.py` pass.                             | **RESOLVED (Phase 1)**           |
| **ISSUE-03** | Context-length overflow (e.g. 2,061 tokens against 2,048-token context window) in CLI sessions                                | In `src/coder/cli.py`, `fit_messages` was not called in `run_session` or `run_once`. Conversation history accumulated across turns, and combined with system prompt and expanded context, requests could exceed `CODER_CONTEXT_TOKENS` (2048).                                                                      | **CONFIRMED** | `src/coder/cli.py`, `src/coder/agent/budget.py`, `src/coder/inference/local_model.py`                                                                         | ISSUE-01           | `fit_messages` is strictly enforced before every call to `model.stream` and `model.generate_chat` in CLI and Orchestrator. Total prompt + reserved tokens does not exceed context budget. | **RESOLVED (Phase 2)**           |
| **ISSUE-04** | File-writing tools accidentally writing JSON-like tool arguments into source files                                            | In `src/coder/agent/orchestrator.py`, `_extract_code_for_file` extracted fenced blocks. If the model emitted a JSON tool block inside backticks, fallback logic could write it into a source file.                                                                                                                  | **CONFIRMED** | `src/coder/agent/orchestrator.py`, `src/coder/safety/editor.py`                                                                                               | ISSUE-01           | `_extract_code_for_file` rejects JSON action payloads and parses Python candidates with `ast.parse`; write tools validate Python before disk changes.                                     | **RESOLVED (Phase 3)**           |
| **ISSUE-05** | Missing imports and inconsistent function return contracts in generated code and tests                                        | `test_ml_model.py` in the root references `make_classification` without importing it, and expects `model, X_test, y_test = train_model(X, y)` while typical generation returns single objects. Models generate code missing imports or mismatched return tuples.                                                    | **CONFIRMED** | `test_ml_model.py`, `src/coder/safety/verifier.py`, `src/coder/agent/orchestrator.py`                                                                         | ISSUE-04           | Test verifier checks import validity via AST / linter. Prompting and verification loop detects `NameError` / missing imports and mismatched return tuples.                                | **PARTIALLY RESOLVED (Phase 5)** |
| **ISSUE-06** | Incorrect diagnosis of pytest collection errors                                                                               | When pytest encounters a collection error (exit code 2 or collection error), `src/coder/tools/test_runner.py` now distinguishes it from assertion failures and retains the failing collection context.                                                                                                              | **CONFIRMED** | `src/coder/tools/test_runner.py`, `src/coder/safety/verifier.py`                                                                                              | ISSUE-01           | `run_tests` distinguishes collection errors (ImportError, ModuleNotFoundError, SyntaxError) from test assertion failures and outputs actionable diagnostic errors.                        | **RESOLVED (Phase 5)**           |
| **ISSUE-07** | Failed file edits followed by repeated identical attempts                                                                     | Failed edit attempts now include current line-numbered file contents, and identical failed calls are skipped and then halted early if repeated again.                                                                                                                                                               | **CONFIRMED** | `src/coder/agent/orchestrator.py`, `src/coder/tools/registry.py`                                                                                              | ISSUE-04           | Failed edits provide current file context and stop unchanged retries early.                                                                                                               | **RESOLVED (Phase 4)**           |
| **ISSUE-08** | False success reports after failed tool calls or iteration limits                                                             | The orchestrator previously accepted `finish` after failed tools and reported completion when its iteration limit was reached.                                                                                                                                                                                      | **CONFIRMED** | `src/coder/agent/orchestrator.py`, `src/coder/agent/state.py`                                                                                                 | ISSUE-04           | Failed operations and missing required files block `finish`; model errors and iteration limits set `AgentStatus.FAILED`.                                                                  | **RESOLVED (Phase 4)**           |
| **ISSUE-09** | Infinite or excessive repetition in model output                                                                              | `LocalModel.stream` and `generate_chat` now truncate output after the same ten-token sequence appears three times consecutively.                                                                                                                                                                                    | **CONFIRMED** | `src/coder/inference/local_model.py`                                                                                                                          | ISSUE-03           | `LocalModel` implements an n-gram / line repetition detector during streaming and generation to truncate runaway repetitive generations early.                                            | **RESOLVED (Phase 6)**           |
| **ISSUE-10** | Explicit file-creation requests resulting in explanations instead of actual file creation                                     | Imperative implementation requests targeting a file now classify as `CREATE_FILE`; one-shot CLI routes creation, editing, debugging, test, implementation, and code-search tasks through `AgentOrchestrator`.                                                                                                       | **CONFIRMED** | `src/coder/agent/intent.py`, `src/coder/cli.py`                                                                                                               | ISSUE-01           | File-targeted implementation prompts route to the orchestrator and report CLI failure when the task is not completed.                                                                     | **RESOLVED (Phase 4)**           |
| **ISSUE-11** | Project-level questions not receiving appropriate repository context                                                          | Repository-mechanics, entry-point, and named-component inquiries now classify as architecture questions and receive bounded project snapshots in CLI prompts.                                                                                                                                                       | **CONFIRMED** | `src/coder/agent/intent.py`, `src/coder/cli.py`, `src/coder/agent/context.py`                                                                                 | ISSUE-01           | Intent classifier routes repository queries to `WHOLE_PROJECT`, `PROJECT_ARCHITECTURE`, or searches code symbols, ensuring relevant context is attached to prompts.                       | **RESOLVED (Phase 7)**           |
| **ISSUE-12** | Missing or ineffective syntax checks, test verification, and bounded repair loop integration                                  | `AgentOrchestrator` verifies modified files before completion and uses bounded repairs with checkpoint rollback; test failures return diagnostics to the agent loop.                                                                                                                                                | **CONFIRMED** | `src/coder/agent/orchestrator.py`, `src/coder/tools/registry.py`, `src/coder/safety/editor.py`, `src/coder/safety/verifier.py`                                | ISSUE-01, ISSUE-04 | `ToolRegistry` and `AgentOrchestrator` integrate `SafeEditor` / `CodeVerifier` so modifications are syntax-checked, checkpointed, and verified before declaring completion.               | **RESOLVED (Phase 5)**           |
| **ISSUE-13** | CLI Rich table output path truncation and test harness stdin assumptions                                                      | In `tests/test_iqbyte_cli.py`, `test_iqbyte_invocation_from_outside_repository` fails because Rich table truncates long Windows paths with `…` in 80-column runner output. Also `test_iqbyte_no_args_starts_interactive_session_when_healthy` fails because `CliRunner` replaces `sys.stdin` with a non-tty stream. | **CONFIRMED** | `src/coder/cli.py`, `tests/test_iqbyte_cli.py`                                                                                                                | ISSUE-02           | Table formatting accommodates path display or wraps without dropping assertions, and CLI test harnesses properly configure runners for interactive checks.                                | **RESOLVED (Phase 1)**           |

---

## 3. Phased Implementation Roadmap

### Phase 1: Startup Stability & Custom Exception Hierarchy

- **Objective:** Establish a unified, robust custom exception hierarchy and ensure error-free CLI startup, module imports, and connection validation across all entry points.
- **Issues Addressed:** ISSUE-01, ISSUE-02, ISSUE-13.
- **Files Expected to Change:**
  - `src/coder/exceptions.py`
  - `src/coder/repository/index.py`
  - `src/coder/repository/scanner.py`
  - `src/coder/agent/context.py`
  - `src/coder/tools/file_reader.py`
  - `src/coder/cli.py`
  - `tests/test_cli.py`
  - `tests/test_iqbyte_cli.py`
- **Implementation Tasks:**
  1. Add `CodeIndexError`, `RepositoryError`, `ProjectContextError`, `FileReadError`, `CommandPolicyError`, `ActionParseError` to `src/coder/exceptions.py`, all inheriting from `CodingAgentError`.
  2. Re-export or align exception definitions across `src/coder/repository/index.py`, `src/coder/repository/scanner.py`, `src/coder/agent/context.py`, and `src/coder/tools/file_reader.py`.
  3. Update `ensure_server_available` in `src/coder/cli.py` to safely handle connection checking when `model.check_connection()` is mocked or returns non-standard values without throwing unpacking errors.
  4. Fix Rich table column truncation in `src/coder/cli.py:status_table` to prevent path truncation (e.g., set `overflow="fold"` or `no_wrap=False` on the Project Root row).
  5. Fix mock harness in `tests/test_cli.py` and `tests/test_iqbyte_cli.py` so mock models configure connection checks appropriately and interactive session tests pass.
- **Dependencies:** None.
- **Acceptance Criteria:**
  - `iqbyte --help`, `iqbyte status`, `iqbyte index`, and `iqbyte search` run without import or unpacking crashes.
  - `pytest tests/test_repository.py` passes (189 items / 0 errors).
  - `pytest tests/test_cli.py`, `pytest tests/test_cli_commands.py`, and `pytest tests/test_iqbyte_cli.py` pass with 100% success.
- **Verification Commands:**
  ```powershell
  pytest tests/test_repository.py
  pytest tests/test_cli.py
  pytest tests/test_cli_commands.py
  pytest tests/test_iqbyte_cli.py
  python -m coder.cli status
  ```
- **Risks & Unresolved Questions:** Ensure existing exception catch blocks in downstream callers remain compatible with the base class `CodingAgentError`.
- **Status:** `COMPLETED`

---

### Phase 2: Inference Reliability & Context Budgeting

- **Objective:** Eliminate context length overflows (including the 2,061-token overflow) by enforcing deterministic context budgeting before every model invocation and implementing emergency message pruning.
- **Issues Addressed:** ISSUE-03.
- **Files Expected to Change:**
  - `src/coder/cli.py`
  - `src/coder/agent/budget.py`
  - `src/coder/inference/local_model.py`
  - `tests/test_budget.py`
  - `tests/test_inference.py`
  - `tests/test_cli.py`
- **Implementation Tasks:**
  1. Integrate `ContextBudgetManager.fit_messages` into `cli.py` for `run_once`, `stream_answer`, and `run_session`.
  2. Ensure the combined token count of system prompt, conversation history, and user input strictly adheres to `CODER_CONTEXT_TOKENS - CODER_RESERVED_TOKENS` (default 2048 - 512 = 1536 tokens).
  3. Validate that subword estimation heuristics in `budget.py` account for long code lines and dense punctuation without undercounting.
  4. Add unit and regression tests simulating a 2,061-token conversation to confirm automatic pruning keeps prompt within bounds.
- **Dependencies:** Phase 1.
- **Acceptance Criteria:**
  - No prompt sent to `LocalModel` exceeds `max_prompt_tokens`.
  - Simulating long multi-turn conversations automatically prunes oldest turns while preserving system prompt and recent task context.
  - All tests in `tests/test_budget.py` and `tests/test_inference.py` pass.
- **Verification Commands:**
  ```powershell
  pytest tests/test_budget.py tests/test_inference.py
  ```
- **Risks & Unresolved Questions:** Must ensure that aggressive message pruning does not drop vital instructions from recent user messages.
- **Status:** `COMPLETED`

---

### Phase 3: Tool Schemas, File Operations, and Malformed Content Prevention

- **Objective:** Prevent malformed file writes (e.g. JSON action payloads written into source files) and integrate `SafeEditor` protections into the tool registry.
- **Issues Addressed:** ISSUE-04, ISSUE-12 (part 1).
- **Files Expected to Change:**
  - `src/coder/tools/registry.py`
  - `src/coder/tools/patch.py`
  - `src/coder/safety/editor.py`
  - `src/coder/agent/orchestrator.py`
  - `tests/test_patch.py`
  - `tests/test_editor.py`
  - `tests/test_tools.py`
  - `tests/test_orchestrator.py`
  - `src/coder/tools/code_search.py`
- **Implementation Tasks:**
  1. Enhance `_extract_code_for_file` in `src/coder/agent/orchestrator.py` to reject JSON objects/tool blocks and ensure extracted Python code passes `ast.parse`.
  2. Connect `ToolRegistry`'s `write_file` and `edit_file` to `SafeEditor` or enforce pre-write syntax checks, single-match validations, and atomic rollback on failure.
  3. Reject writes containing JSON action keys (`"thought"`, `"tool"`, `"arguments"`) when writing `.py` files.
  4. Verify post-write UTF-8 readback on disk matches expected bytes.
- **Dependencies:** Phase 1.
- **Acceptance Criteria:**
  - Code extraction never saves raw JSON tool calls into `.py` files.
  - Syntax-invalid code proposals are rejected before touching disk.
  - `pytest tests/test_patch.py tests/test_editor.py tests/test_tools.py` pass.
- **Verification Commands:**
  ```powershell
  pytest tests/test_patch.py tests/test_editor.py tests/test_tools.py
  ```
- **Risks & Unresolved Questions:** Non-Python files (JSON, Markdown, YAML) need appropriate validation without applying `ast.parse`.
- **Status:** `COMPLETED`

---

### Phase 4: Tool Execution Loop, Intent Routing, and Truthful Completion

- **Objective:** Fix intent classification routing so file-creation requests don't degrade into conversational explanations, prevent repeated identical failed edit attempts, and ensure truthful task completion reporting.
- **Issues Addressed:** ISSUE-07, ISSUE-08, ISSUE-10.
- **Files Expected to Change:**
  - `src/coder/agent/intent.py`
  - `src/coder/cli.py`
  - `src/coder/agent/orchestrator.py`
  - `tests/test_intent.py`
  - `tests/test_intent_extended.py`
  - `tests/test_orchestrator.py`
  - `src/coder/agent/action.py`
  - `tests/test_agent_workflow.py`
  - `tests/test_cli.py`
- **Implementation Tasks:**
  1. Expand `CREATE_FILE_PATTERNS` in `intent.py` to recognize imperative phrases (e.g. "Implement the solution in solution.py", "Create a function ... in ...").
  2. Ensure `cli.py:run_once` and `cli.py:run_session` route all modification and creation requests to `AgentOrchestrator`.
  3. In `AgentOrchestrator`, detect failed edits and prevent repeated identical calls on the second retry; provide line context or recent file contents to help the model adjust.
  4. Prevent false success reports: if tool operations fail or required files do not exist verified on disk, reject `finish` or mark `state.fail(...)`.
- **Dependencies:** Phase 3.
- **Acceptance Criteria:**
  - Prompts requesting file creation reliably invoke `AgentOrchestrator` and write files to disk.
  - Repeating the same failed tool call is halted early with corrective feedback.
  - Tasks ending at iteration limits or with unhandled errors report `FAILED` status, never false `COMPLETE`.
  - `pytest tests/test_intent.py tests/test_intent_extended.py tests/test_orchestrator.py` pass.
- **Verification Commands:**
  ```powershell
  pytest tests/test_intent.py tests/test_intent_extended.py tests/test_orchestrator.py
  ```
- **Risks & Unresolved Questions:** Need to preserve confirmation callbacks for intentional overwrites of existing files.
- **Status:** `COMPLETED`

---

### Phase 5: Test Failure Diagnosis & Bounded Repair Loop

- **Objective:** Fix diagnosis of pytest collection errors versus assertion failures, and integrate `CodeVerifier` and `BoundedRepairLoop` into the autonomous agent workflow.
- **Issues Addressed:** ISSUE-05, ISSUE-06, ISSUE-12 (part 2).
- **Files Expected to Change:**
  - `src/coder/tools/test_runner.py`
  - `src/coder/safety/verifier.py`
  - `src/coder/agent/orchestrator.py`
  - `tests/test_verifier.py`
- **Implementation Tasks:**
  1. Enhance `src/coder/tools/test_runner.py` to inspect pytest output and return codes: distinguish exit code 2 (collection errors / syntax / import failures) from code 1 (assertion failures).
  2. Parse collection errors to surface the exact missing module or syntax error in `CheckResult.error`.
  3. Wire `CodeVerifier` into `AgentOrchestrator` so that after editing files or upon user request to run tests, verification and bounded self-repair are executed.
  4. Ensure `test_ml_model.py` return contracts and missing imports are properly handled in test repair loops.
- **Dependencies:** Phase 4.
- **Acceptance Criteria:**
  - Pytest collection errors are diagnosed with specific error types (e.g., `ImportError: cannot import name ...`).
  - Verification failures trigger bounded self-repair (up to `CODER_MAX_REPAIR_ITERATIONS`) and roll back via checkpoint if exhausted.
  - `pytest tests/test_verifier.py` passes.
- **Verification Commands:**
  ```powershell
  pytest tests/test_verifier.py
  ```
- **Risks & Unresolved Questions:** Ensure test runner timeouts prevent hung test suites from blocking the agent loop indefinitely.
- **Status:** `COMPLETED`

---

### Phase 6: Repetition Detection & Generation Termination

- **Objective:** Implement deterministic repetition detection in local inference streaming and generation to truncate runaway repetitive loops.
- **Issues Addressed:** ISSUE-09.
- **Files Expected to Change:**
  - `src/coder/inference/local_model.py`
  - `tests/test_inference.py`
- **Implementation Tasks:**
  1. Add an n-gram or line-based repetition detector in `LocalModel.stream` and `LocalModel.generate_chat`.
  2. Detect when the same token sequence (e.g. 10-token sequence repeated 3+ times) occurs and terminate streaming cleanly.
  3. Add tests verifying that repeating token loops trigger clean early truncation.
- **Dependencies:** Phase 2.
- **Acceptance Criteria:**
  - Generation containing infinite repeating loops is halted without crashing.
  - Standard non-repeating code generation streams completely without false positive truncation.
  - `pytest tests/test_inference.py` passes.
- **Verification Commands:**
  ```powershell
  pytest tests/test_inference.py
  ```
- **Risks & Unresolved Questions:** Avoid false positives on legitimate repetitive patterns (e.g., large data tables, indentation, repeated boilerplate).
- **Status:** `COMPLETED`

---

### Phase 7: Repository Context & Project-Level Understanding

- **Objective:** Ensure project-level and architectural questions receive adequate repository context and AST symbols rather than being dismissed as general queries.
- **Issues Addressed:** ISSUE-11.
- **Files Expected to Change:**
  - `src/coder/agent/intent.py`
  - `src/coder/cli.py`
  - `src/coder/agent/context.py`
  - `tests/test_context.py`
  - `tests/test_intent.py`
- **Implementation Tasks:**
  1. Update `detect_intent` to classify inquiries referencing project components, entry points, or repo mechanics as `WHOLE_PROJECT` or `PROJECT_ARCHITECTURE`.
  2. In `cli.py`, attach repository file trees and prioritized core file snapshots to user prompts for repo-aware queries.
  3. Ensure context attachments remain within the budgeted prompt tokens.
- **Dependencies:** Phase 2, Phase 4.
- **Acceptance Criteria:**
  - Questions like "How does this project handle checkpoints?" or "Where is the main entry point?" receive repository context.
  - `pytest tests/test_context.py tests/test_intent.py` pass.
- **Verification Commands:**
  ```powershell
  pytest tests/test_context.py tests/test_intent.py
  ```
- **Risks & Unresolved Questions:** Ensure context builder remains bounded and secret-safe on large repositories.
- **Status:** `COMPLETED`

---

### Phase 8: Regression Tests, Integration Testing & Final Verification

- **Objective:** Run the full automated test suite, lint checks, CLI smoke tests, and benchmark verifications to guarantee system stability and truthful reporting.
- **Issues Addressed:** All issues (ISSUE-01 through ISSUE-13).
- **Files Expected to Change:**
  - Entire test suite (`tests/test_*.py`)
  - `PLAN.md` (final handoff log)
- **Implementation Tasks:**
  1. Run `ruff check .` across the repository.
  2. Run the complete pytest test suite across all 18 test modules.
  3. Verify CLI commands (`iqbyte --help`, `iqbyte status`, `iqbyte index`, `iqbyte search`, `iqbyte verify`).
  4. Update `PLAN.md` with final verification results and production readiness notes.
- **Dependencies:** Phases 1 through 7.
- **Acceptance Criteria:**
  - 100% of tests pass (all ~189+ tests passing, 0 errors, 0 failures).
  - Ruff linting passes with zero errors.
  - All CLI subcommands execute cleanly.
- **Verification Commands:**
  ```powershell
  ruff check .
  pytest -v
  iqbyte status
  ```
- **Risks & Unresolved Questions:** None.
- **Status:** `COMPLETED`

---

## 4. Progress and Handoff Log

### Session Log: 2026-10-19 (Phase 8: Final Verification)

- **Status:** Completed; all planned phases are implemented.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase8` — 228 passed.
- **Lint:** `venv\Scripts\ruff.exe check .` — all checks passed.
- **CLI smoke checks:** `iqbyte --help`, `status`, `index`, `search "AgentOrchestrator"`, and `verify src/coder/agent/intent.py --no-tests` succeeded. Indexing excluded pytest temp folders after adding `.pytest-*/` to `.gitignore`.
- **Outstanding limitation:** Root `test_ml_model.py` is outside configured pytest `testpaths` and imports `ml_model.py`, which is absent. It also assumes a three-item `train_model` return contract; this standalone test was not run and remains unresolved.
- **Files changed:** `.gitignore`, `PLAN.md`, `src/coder/agent/orchestrator.py`, `src/coder/tools/patch.py`, `test_ml_model.py`, `tests/test_cli.py`.

### Session Log: 2026-10-19 (Phase 7: Repository Context)

- **Status:** Completed; the next phase is Phase 8.
- **Implementation:** Added intent recognition for repository mechanics, entry-point questions, named CamelCase components, and common subsystems. Existing CLI project snapshots are attached and bounded through the context budget manager.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase7 tests\test_context.py tests\test_intent.py tests\test_cli.py` — 87 passed.
- **Files changed:** `src/coder/agent/intent.py`, `tests/test_intent.py`, `tests/test_cli.py`.

### Session Log: 2026-10-19 (Phase 6: Repetition Detection)

- **Status:** Completed; the next phase is Phase 7.
- **Implementation:** `LocalModel.generate_chat` truncates three consecutive copies of a ten-token sequence; streaming detects the same loop across chunk boundaries and stops generation while preserving ordinary output.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase6 tests\test_inference.py` — 11 passed.
- **Files changed:** `src/coder/inference/local_model.py`, `tests/test_inference.py`.

### Session Log: 2026-10-19 (Phase 5: Test Diagnosis & Bounded Repair)

- **Status:** Completed; the next phase is Phase 6.
- **Implementation:** Pytest exit code 2 and collection markers now return collection-specific diagnostics, while assertion failures remain distinct. The orchestrator verifies modified files before `finish`, applies bounded syntax/lint repair, and rolls back to a checkpoint if repairs exhaust; failed test runs feed their diagnostic context back into the agent loop.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase5 tests\test_verifier.py tests\test_orchestrator.py tests\test_agent_workflow.py` — 33 passed.
- **Files changed:** `src/coder/tools/test_runner.py`, `src/coder/agent/orchestrator.py`, `tests/test_verifier.py`.

### Session Log: 2026-10-19 (Phase 4: Routing & Truthful Completion)

- **Status:** Completed; the next phase is Phase 5.
- **Implementation:** Expanded file-targeted intent patterns and one-shot orchestration routing; corrected empty action arguments; stopped unchanged failed retries with file context; rejected finishes with unresolved failures or missing outputs; marked model errors and iteration exhaustion as failed.
- **CLI behavior:** One-shot implementation failures now return exit code 1.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase4 tests\test_intent.py tests\test_intent_extended.py tests\test_orchestrator.py tests\test_agent_workflow.py tests\test_cli.py` — 100 passed.
- **Files changed:** `src/coder/agent/action.py`, `src/coder/agent/intent.py`, `src/coder/agent/orchestrator.py`, `src/coder/cli.py`, `tests/test_agent_workflow.py`, `tests/test_cli.py`, `tests/test_intent_extended.py`.

### Session Log: 2026-10-19 (Phase 3: Tool Schemas & Safe File Operations)

- **Status:** Completed; the next phase is Phase 4.
- **Implementation:** Routed registry and direct write/edit helpers through `SafeEditor`; Python writes require valid syntax, JSON tool-action payloads are rejected, edits require one exact match, and checkpoints restore failed writes.
- **Verification:** Readback compares exact UTF-8 bytes. Code extraction now rejects malformed Python and JSON action objects.
- **Related cleanup:** Normalized ripgrep paths to remove a leading `./`, matching the repository search tool's relative-path output.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-phase3 tests\test_patch.py tests\test_editor.py tests\test_tools.py tests\test_orchestrator.py tests\test_agent_workflow.py` — 52 passed.
- **Files changed:** `src/coder/agent/orchestrator.py`, `src/coder/safety/editor.py`, `src/coder/tools/code_search.py`, `src/coder/tools/patch.py`, `src/coder/tools/registry.py`, `tests/test_editor.py`, `tests/test_orchestrator.py`, `tests/test_patch.py`, `tests/test_tools.py`.

### Session Log: 2026-10-19 (Phase 2: Inference Reliability & Context Budgeting)

- **Status:** Completed; the next phase is Phase 3.
- **Implementation:** Enforced `ContextBudgetManager.fit_messages` in CLI streaming and at the `LocalModel` request boundary; added one emergency retry with a reduced prompt budget after context-length rejection.
- **Budget behavior:** Fitting now accounts for message framing, truncates oversized system/latest messages, preserves the latest task content, and strictly bounds dense punctuation and long lines.
- **Tests:** `venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp .pytest-tmp tests\test_budget.py tests\test_inference.py tests\test_cli.py` — 32 passed.
- **Files changed:** `src/coder/agent/budget.py`, `src/coder/cli.py`, `src/coder/inference/local_model.py`, `tests/test_budget.py`, `tests/test_inference.py`, `tests/test_cli.py`.

### Session Log: 2026-10-19 (Phase 0 Baseline Inspection)

- **Historical baseline:** Phase 0 completed before implementation began. Its initial failures and recommendations below are retained as a record, not as current status.
- **Last Completed Task:** Comprehensive repository inspection, failure reproduction, test suite execution, root cause analysis, and creation of `PLAN.md`.
- **Files Inspected:**
  - `pyproject.toml`, `README.md`, `AGENTS.md`, `test_ml_model.py`
  - `src/coder/exceptions.py`
  - `src/coder/cli.py`
  - `src/coder/agent/orchestrator.py`, `context.py`, `budget.py`, `intent.py`, `planner.py`, `state.py`
  - `src/coder/inference/local_model.py`, `baseline.py`
  - `src/coder/repository/index.py`, `scanner.py`, `symbols.py`, `ignore.py`
  - `src/coder/safety/editor.py`, `checkpoint.py`, `verifier.py`, `command_policy.py`, `permissions.py`, `secrets.py`
  - `src/coder/tools/registry.py`, `patch.py`, `test_runner.py`, `file_reader.py`, `file_search.py`, `code_search.py`
  - All 18 test suites in `tests/`.
- **Test Suite Execution Results:**
  - Executed all 18 test files individually:
    - 14 test files PASSED: `test_agent_workflow.py`, `test_baseline.py`, `test_benchmark.py`, `test_budget.py`, `test_config.py`, `test_context.py`, `test_editor.py`, `test_inference.py`, `test_intent.py`, `test_intent_extended.py`, `test_orchestrator.py`, `test_patch.py`, `test_planner.py`, `test_safety.py`, `test_tools.py`, `test_verifier.py`.
    - 4 test files FAILED / ERRORED:
      1. `tests/test_repository.py`: Collection error due to missing `CodeIndexError` in `coder.exceptions`.
      2. `tests/test_cli_commands.py`: Failed due to missing `CodeIndexError` import when running index/search.
      3. `tests/test_cli.py`: 4 tests failed due to `ensure_server_available` attempting to unpack mock `check_connection()`.
      4. `tests/test_iqbyte_cli.py`: 2 tests failed (path ellipsis in Rich 80-col table and non-tty stdin in CliRunner).
- **Final Status:** Phases 1–8 are completed. The full configured pytest suite passes (228 tests), Ruff passes, and CLI smoke checks succeed; see the Phase 8 session log.
- **Remaining Note:** Root `test_ml_model.py` is outside configured pytest `testpaths` and references the absent `ml_model.py`; its assumed three-value return contract remains unverified.
- **Historical Phase 1 Decisions (Implemented):**
  - Keep all custom exceptions inheriting from `CodingAgentError`.
  - Make `ensure_server_available` resilient to mock models without breaking real health checks.
- **Outstanding Questions:** None for the completed roadmap; resolve the standalone ML test before treating it as supported functionality.
