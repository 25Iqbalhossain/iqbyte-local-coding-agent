# Local Coding Agent Architecture

## 1. System Overview

The Local Coding Agent is a production-grade, local-first coding assistant designed to run autonomously on developer hardware with bounded resource constraints (e.g. 4 GB VRAM, 16 GB system RAM). The design follows the engineering principles of OpenAI Codex and modern autonomous coding agents, separating deterministic filesystem/code analysis operations from LLM reasoning.

```mermaid
flowchart TD
    User([User Request / CLI]) --> Intent[Intent Classifier]
    Intent -->|Explain / Architecture| Ctx[Context Builder & Budget Manager]
    Intent -->|Search Code| Search[SQLite FTS5 & Ripgrep Index]
    Intent -->|Create / Edit File| Loop[Agent Orchestrator Loop]
    Intent -->|Verify / Test| Verifier[Automated Verifier Pipeline]

    subgraph AgentLoop[Agent Loop]
        Loop --> LLM[Local llama.cpp Server]
        LLM --> Action[Action Protocol Parser]
        Action --> Safety[Approval Policy & Checkpoints]
        Safety --> ToolExec[Safe Tool Execution]
        ToolExec --> Verifier
        Verifier -->|Failures| Repair[Bounded Self-Repair Loop]
        Repair --> Loop
    end
```

---

## 2. Core Architecture Subsystems

### A. Intent Routing (`coder.agent.intent`)

Classifies incoming developer queries into deterministic intents without unnecessary LLM context consumption:

- `WHOLE_PROJECT`: Synthesizes repository structure and entrypoints.
- `PROJECT_ARCHITECTURE`: High-level system design and inter-module dependencies.
- `EXPLICIT_FILE`: Targeted explanation of an explicitly named source file.
- `CREATE_FILE`: New file generation (distinguished from file search to prevent "file not found" failures).
- `EDIT_FILE`: Targeted modifications to existing code.
- `DEBUG_ERROR`: Error traceback diagnosis and repair.
- `RUN_TESTS`: Automated test suite execution.
- `CREATE_PLAN`: Multi-step implementation planning without filesystem mutation.
- `SEARCH_CODE`: Symbol and lexical search across repository.
- `GENERAL_QUERY`: General programming questions without repository context.

### B. Context Management & Budgeting (`coder.agent.context`, `coder.agent.budget`)

- **Strict Context Budgeting**: Uses configurable context and generation budgets aligned with the local inference server; defaults are an 8,192-token context and 2,048 output tokens per generation call.
- **Token Estimation**: Dual heuristic combining subword splitting patterns and character length (~3.5 chars/token).
- **Prioritized Pruning**: History and retrieval snippets are pruned before system prompts and current task context.
- **Secret Isolation**: Prevents `.env`, secrets, binary files, build artifacts, and sensitive patterns from leaking into model prompts.

### C. Smart Code Search (`coder.repository.index`, `coder.tools.code_search`)

- **SQLite FTS5 Full-Text Index**: Local, rebuildable search index storing file content tokens, symbol definitions, and docstrings.
- **Symbol Extraction**: Python AST parser and multi-language regex extract classes, functions, and methods with exact line ranges.
- **Incremental Indexing**: Uses content hashes and file mtimes to update only modified files.
- **Ripgrep Integration**: Fast text search when ripgrep binary is present, with automatic fallback to pure-Python indexing.

### D. Safe Editing System (`coder.safety.editor`, `coder.tools.patch`)

- **Approval Policy**: Explicit permission gating for file creation, modification, overwrites, deletions, and command execution.
- **Unified Diff & Targeted Snippet Replacement**: Verifies exact matching source context before applying patches; rejects stale or ambiguous patches.
- **Path Traversal & Escape Prevention**: Resolves all target paths against the project root. Rejects `../`, UNC paths, symlink escapes, and Windows junction tricks.
- **Git Checkpoints & Rollback**: Records clean git state checkpoints before applying changes. Rolls back safely without executing destructive `git reset --hard` on unrelated user work.

### E. Automated Verification & Repair Loop (`coder.safety.verifier`)

- **Multi-Stage Verification Pipeline**:
  1. Python syntax validation via `ast.parse`
  2. Ruff linting checks
  3. Mypy type-checking (when configured)
  4. Automated Pytest execution
  5. Git diff inspection
- **Bounded Self-Repair Loop**: Automatically feeds compiler/linter error diagnostics back to the agent with a strict iteration limit (`settings.max_repair_iterations`). If repairs cannot resolve the error, automatically rolls back to the pre-change checkpoint.

### F. Inference Runtime & Benchmarking (`coder.inference`, `coder.evaluation`)

- **OpenAI-Compatible Local Endpoint**: Interfaces with local llama.cpp servers (`http://127.0.0.1:1234/v1`).
- **Baseline Profiler (`coder.inference.baseline`)**: Measures startup latency, Time to First Token (TTFT), prompt processing time, throughput (tokens/second), process RAM, and GPU VRAM.
- **Standardized Benchmark Suite (`benchmarks/tasks.json`)**: 10 versioned repository tasks with deterministic acceptance checks comparing 3B and 7B model configurations.
