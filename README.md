# Iqbyte

**A local-first, repository-aware AI software engineering agent powered by `llama.cpp` and local open-weight models.**

---

[![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![CLI Framework](https://img.shields.io/badge/CLI-Typer%20%7C%20Rich-orange.svg)](https://typer.tiangolo.com/)
[![Local Inference](https://img.shields.io/badge/inference-llama.cpp-green.svg)](https://github.com/ggerganov/llama.cpp)
[![Test Suite](https://img.shields.io/badge/tests-187%20passed-brightgreen.svg)](tests/)
[![Linting](https://img.shields.io/badge/linter-ruff-black.svg)](https://github.com/astral-sh/ruff)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20tested-lightgrey.svg)]()

---

## Table of Contents

- [Overview](#overview)
- [Why Iqbyte?](#why-iqbyte)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
  - [Architectural Dataflow](#architectural-dataflow)
  - [Core Module Map](#core-module-map)
- [System Requirements](#system-requirements)
- [Installation](#installation)
- [Model Server Configuration](#model-server-configuration)
- [CLI Usage Reference](#cli-usage-reference)
  - [Interactive Mode (REPL)](#interactive-mode-repl)
  - [One-Shot Commands](#one-shot-commands)
  - [Task Planning](#task-planning)
  - [Code Search and Indexing](#code-search-and-indexing)
  - [Automated Verification](#automated-verification)
  - [Benchmarking and Profiling](#benchmarking-and-profiling)
  - [Configuration Status](#configuration-status)
- [Code Search & Context Management](#code-search--context-management)
- [Safe Editing & Verification Pipeline](#safe-editing--verification-pipeline)
- [Configuration Reference](#configuration-reference)
- [Project Structure](#project-structure)
- [Testing & Quality Assurance](#testing--quality-assurance)
- [Performance & Benchmarks](#performance--benchmarks)
- [Troubleshooting](#troubleshooting)
- [Security & Privacy](#security--privacy)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License & Acknowledgments](#license--acknowledgments)

---

## Overview

**Iqbyte** is a local-first AI software engineering agent designed to help developers navigate, modify, and verify real-world codebases using locally hosted language models.

Rather than acting as a simple chat wrapper that emits unverified code blocks, Iqbyte operates as an autonomous, tool-driven engineering assistant. It runs directly inside a terminal, connects to an OpenAI-compatible `llama.cpp` server on `localhost`, queries a persistent local SQLite FTS5 repository index, performs targeted code edits, validates modifications against compiler and linter rules, and executes non-destructive rollbacks if verification fails.

> [!NOTE]
> Iqbyte is an independent, local-first engineering tool. It is not equivalent to or affiliated with commercial cloud-based coding products (such as OpenAI Codex or Claude Code). Its capabilities and context budgets are tailored specifically to resource-bounded local developer hardware (e.g., 4 GB VRAM, 16 GB RAM).

---

## Why Iqbyte?

Running software engineering agents on local developer machines introduces distinct architectural challenges:

1. **Strict Context Constraints**: Local models have bounded context windows that depend on the model and server configuration. Ingesting whole codebases causes context overflow. Iqbyte uses a **Context Budget Manager** and **SQLite FTS5 inverted search index** to retrieve only relevant snippets and AST symbols.
2. **Hallucinated and Destructive Edits**: Standard chat models often emit incomplete diffs, introduce syntax errors, or rewrite entire files unnecessarily. Iqbyte enforces **AST pre-parsing**, **exact snippet matching**, **unified diff offsets**, and **post-write disk readback verification**.
3. **Missing Feedback Loops**: Generating code without testing often results in broken builds. Iqbyte integrates a **Multi-Stage Code Verifier** (syntax, Ruff, Pytest) and a **Bounded Self-Repair Loop** that feeds diagnostic errors back to the model for iterative repair.
4. **Safety and Source Control Integrity**: Autonomous tools risk overwriting untracked changes or leaking secrets. Iqbyte uses **isolated Git checkpoints** stored in `.coder/checkpoints` without executing destructive commands like `git reset --hard`. It strictly shields `.env`, keys, and configuration secrets from model context.
5. **Data Privacy and Sovereignty**: Proprietary codebases cannot always be transmitted to cloud APIs. Iqbyte keeps all prompt data, code analysis, and inference requests strictly on `localhost`.

---

## Key Features

- **Local Inference via `llama.cpp`**: Interfaces with local GGUF models (`Qwen2.5-Coder-3B-Instruct-GGUF`) via an OpenAI-compatible HTTP endpoint.
- **Smart Code Search**: SQLite FTS5 full-text code index with Python AST symbol extraction (classes, methods, functions) and automatic fallback to a pure-Python regex scanner when `ripgrep` is absent.
- **Deterministic Context Budgeting**: Enforces a configurable 8,192-token context budget, reserving 2,048 tokens per generation call and continuing boundedly when the server reports output-length termination.
- **Safe File Editing**:
  - Exact targeted snippet replacement with single-match validation.
  - Unified diff application with hunk offset tolerance (±15 lines).
  - Pre-write Python syntax validation using `ast.parse`.
  - UTF-8 disk readback verification to ensure bytes written match expectations.
- **Non-Destructive Git Checkpoints**: Backs up target files under `.coder/checkpoints` before modification, allowing clean rollback of created and modified files without altering uncommitted work.
- **Automated Verification Pipeline**:
  - Python AST syntax validation.
  - JSON syntax validation.
  - Ruff linting checks.
  - Mypy type checks (gracefully skipped if uninstalled).
  - Pytest automated test execution.
- **Bounded Self-Repair Loop**: Automatically detects verification failures, feeds error diagnostics back to the model, and attempts up to 3 repair iterations before rolling back to the snapshot.
- **Interactive REPL & CLI**: Built with Typer and Rich, supporting live markdown streaming, agent thought inspection, and interactive slash commands (`/plan`, `/status`, `/clear`, `/exit`, `/help`).
- **Inference & Task Benchmarking**: Includes an inference profiler measuring Time to First Token (TTFT), generation throughput, process memory, and GPU VRAM, alongside a standardized 10-task evaluation suite (`benchmarks/tasks.json`).

---

## System Architecture

### Architectural Dataflow

```mermaid
flowchart TD
    User([Developer / Terminal]) --> CLI[CLI Entrypoint & REPL]
    CLI --> Router{Intent Classifier}

    Router -->|Explain / Architecture| Builder[Project Context Builder]
    Router -->|Code Search| Index[SQLite FTS5 / Search Engine]
    Router -->|Plan Task| Planner[Task Planner]
    Router -->|Coding / Editing| Loop[Agent Orchestrator Loop]
    Router -->|Verify Repository| Verifier[Multi-Stage Code Verifier]

    subgraph AgentLoop[Autonomous Agent Loop]
        Loop --> Budget[Context Budget Manager]
        Budget --> Model[Local llama.cpp Server]
        Model --> Parser[JSON Action Protocol Parser]
        Parser --> Approval[Approval Policy & Path Guards]
        Approval --> Checkpoint[Git Checkpoint Manager]
        Checkpoint --> Tools[SafeEditor / Command Tools]
        Tools --> Verifier
        Verifier -->|Failed Checks| Repair[Bounded Self-Repair Loop]
        Repair -->|Retry up to 3| Loop
        Repair -->|Exhausted| Rollback[Checkpoint Rollback]
        Verifier -->|All Passed| Complete([Task Complete & Disk Verified])
    end
```

### Core Module Map

| Module Path                                                                | Primary Responsibility                                                                             |
| :------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------- |
| [`src/coder/cli.py`](src/coder/cli.py)                                     | CLI entry point, Typer subcommands, Rich terminal formatting, interactive REPL.                    |
| [`src/coder/config.py`](src/coder/config.py)                               | Pydantic BaseSettings application configuration and `.env` parsing.                                |
| [`src/coder/agent/orchestrator.py`](src/coder/agent/orchestrator.py)       | Autonomous tool execution loop, loop detection, and emergency context recovery.                    |
| [`src/coder/agent/budget.py`](src/coder/agent/budget.py)                   | Subword token estimation, reserved token budgeting, prompt truncation, message pruning.            |
| [`src/coder/agent/intent.py`](src/coder/agent/intent.py)                   | Regex and heuristic intent classification routing user tasks to optimal execution paths.           |
| [`src/coder/agent/planner.py`](src/coder/agent/planner.py)                 | Multi-step implementation planning with testing strategies and criteria.                           |
| [`src/coder/agent/action.py`](src/coder/agent/action.py)                   | JSON action block parsing, validation, and schema enforcement for tool calls.                      |
| [`src/coder/agent/context.py`](src/coder/agent/context.py)                 | Bounded project file tree and source snapshot builder with secret exclusion.                       |
| [`src/coder/repository/index.py`](src/coder/repository/index.py)           | SQLite FTS5 full-text code index, AST symbol extraction, incremental updates, corruption recovery. |
| [`src/coder/safety/editor.py`](src/coder/safety/editor.py)                 | SafeEditor: snippet replace, unified diff application, syntax checks, disk readback.               |
| [`src/coder/safety/checkpoint.py`](src/coder/safety/checkpoint.py)         | Non-destructive snapshot creation, metadata tracking, and targeted file rollback.                  |
| [`src/coder/safety/verifier.py`](src/coder/safety/verifier.py)             | CodeVerifier pipeline (syntax, lint, type, tests) and BoundedRepairLoop.                           |
| [`src/coder/safety/command_policy.py`](src/coder/safety/command_policy.py) | Whitelisted subprocess execution, timeout enforcement, command injection blocking.                 |
| [`src/coder/safety/secrets.py`](src/coder/safety/secrets.py)               | Secret filename and regex pattern shielding (`.env`, private keys, tokens).                        |
| [`src/coder/safety/permissions.py`](src/coder/safety/permissions.py)       | Operation permission policies (read, write, overwrite, execute, delete).                           |
| [`src/coder/inference/local_model.py`](src/coder/inference/local_model.py) | OpenAI client wrapper for llama.cpp, context error classification, streaming.                      |
| [`src/coder/inference/baseline.py`](src/coder/inference/baseline.py)       | Inference runtime benchmark: TTFT, throughput, resident process memory, GPU VRAM.                  |
| [`src/coder/evaluation/benchmark.py`](src/coder/evaluation/benchmark.py)   | Standardized task suite runner, sandbox isolation, and JSONL/Markdown reporting.                   |

---

## System Requirements

### Tested Environment

- **Operating System**: Windows 11 (64-bit), PowerShell 5.1 / 7+.
- **Python**: Python 3.11 or later (tested on Python 3.13).
- **Git**: Git for Windows (must be installed and available in `PATH`).

### Hardware Specifications

- **System RAM**: 16 GB physical RAM recommended (66 MB agent resident memory).
- **GPU VRAM**: 4 GB dedicated VRAM (tested with NVIDIA GPU, allocating ~1.6 GB VRAM with `-ngl 10`).
- **Disk Storage**: ~2.5 GB free space (model weights: 2.0 GB, project & dependencies: ~200 MB).

### Required External Dependencies

- **Inference Runtime**: [`llama.cpp`](https://github.com/ggerganov/llama.cpp) (`llama-server.exe`).
- **Model Weights**: `Qwen2.5-Coder-3B-Instruct-GGUF` (Quantization: `Q4_K_M`).

### Optional Tooling (Graceful Fallbacks Implemented)

- **ripgrep (`rg`)**: If present, accelerates code searches; if absent, Iqbyte falls back automatically to its built-in Python search engine.
- **Ruff**: For automated Python linting (installed via optional dev dependencies).
- **Mypy**: For optional static type checking (skipped cleanly if not installed).
- **Pytest**: For test execution and verification.

---

## Installation

Follow these steps in Windows PowerShell to set up Iqbyte:

### 1. Clone the Repository

```powershell
git clone https://github.com/your-username/Local-coding-agent.git Iqbyte
Set-Location Iqbyte
```

### 2. Set Up Python Virtual Environment

```powershell
# Create virtual environment
python -m venv venv

# Activate virtual environment
.\venv\Scripts\Activate.ps1

# Upgrade pip
python -m pip install --upgrade pip
```

### 3. Install Package and Dependencies

```powershell
# Install Iqbyte in editable mode with development tools
pip install -e ".[dev]"
```

Verify that the CLI entry point is installed:

```powershell
coder --help
```

---

## Model Server Configuration

Iqbyte relies on a local `llama-server` instance.

### 1. Download Model Weights

Download the tested `Qwen2.5-Coder-3B-Instruct` model in GGUF `Q4_K_M` format:

```powershell
# Create a dedicated directory for local AI models
New-Item -ItemType Directory -Force -Path "C:\AI\models"

# Download the model weights (~1.93 GB)
curl.exe -L "https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF/resolve/main/qwen2.5-coder-3b-instruct-q4_k_m.gguf" -o "C:\AI\models\qwen2.5-coder-3b-instruct-q4_k_m.gguf"
```

### 2. Start `llama-server`

Launch the server with GPU offloading and an 8,192-token context window. The Iqbyte context setting must not exceed this server value:

```powershell
llama-server -m "C:\AI\models\qwen2.5-coder-3b-instruct-q4_k_m.gguf" --host 127.0.0.1 --port 1234 -c 8192 -ngl 10
```

#### Server Parameter Details:

- `-m <path>`: Absolute path to the GGUF model file.
- `--host 127.0.0.1 --port 1234`: Host and port for the local OpenAI-compatible endpoint.
- `-c 8192`: Configured total context window (prompt plus generated tokens). Reduce `CODER_CONTEXT_TOKENS` and `CODER_RESERVED_TOKENS` together if the model or available memory cannot support this context.
- `-ngl 10`: Number of model layers offloaded to GPU. On a 4 GB VRAM GPU, 10 layers allocate approximately 1.6 GB VRAM, leaving ample room for system overhead.

### 3. Verify Server Connectivity

In another PowerShell window, verify the server is responding:

```powershell
curl.exe http://127.0.0.1:1234/v1/models
```

### 4. Configure Environment Variables (Optional)

Iqbyte works out of the box with default settings pointing to `http://127.0.0.1:1234/v1`. To customize settings, copy `.env.example`:

```powershell
Copy-Item .env.example .env
```

---

## CLI Usage Reference

The CLI entrypoint is `coder`. All commands can also be run via `python -m coder.cli <command>`.

### Interactive Mode (REPL)

Start an interactive terminal session:

```powershell
coder
```

Inside the interactive REPL, you can type plain-language queries or use slash commands:

- `/plan <task>`: Generate a structured implementation plan without editing files.
- `/status`: Display active model configuration, endpoints, and token budget limits.
- `/clear`: Clear conversation history while preserving system instructions.
- `/help`: Display available interactive commands.
- `/exit` or `/quit`: Terminate the interactive session.

### One-Shot Commands

Ask a single question and exit:

```powershell
coder ask "How does the IntentClassifier route queries?"
```

Execute a single prompt, stream the response, and exit:

```powershell
coder -p "Explain src/coder/safety/editor.py"
```

Execute autonomous file creation with automatic disk readback verification:

```powershell
coder -p "Create src/coder/utils.py with a format_timestamp function."
```

### Task Planning

Generate an architectural implementation plan:

```powershell
coder plan "Add rate-limiting middleware to prevent model connection flooding"
```

### Code Search and Indexing

Index repository files into the local SQLite FTS5 search index (`.coder/index.db`):

```powershell
# Incrementally update index (modified/added/deleted files)
coder index

# Force full index rebuild from scratch
coder index --rebuild
```

Search across repository code, symbol definitions, and docstrings:

```powershell
coder search "AgentOrchestrator"
coder search "def fit_prompt" --limit 5
```

### Automated Verification

Run syntax checks, linting, and automated tests on a specific file:

```powershell
coder verify src/coder/agent/budget.py
```

Run file verification without running the test suite:

```powershell
coder verify src/coder/agent/budget.py --no-tests
```

Run test suite verification across the entire repository:

```powershell
coder verify
```

### Benchmarking and Profiling

Run the inference runtime baseline benchmark against the active local model:

```powershell
coder benchmark --baseline
```

Run the 10-task autonomous agent evaluation suite in sandboxed directories:

```powershell
coder benchmark
```

Run benchmark with custom task definition and custom output directory:

```powershell
coder benchmark --tasks benchmarks/tasks.json --output benchmarks/results
```

### Configuration Status

Display current runtime settings and token limits:

```powershell
coder status
```

---

## Code Search & Context Management

Iqbyte avoids feeding entire codebases into the model. Instead, it utilizes a multi-stage deterministic retrieval pipeline:

1. **Repository Discovery & Secret Shielding**:
   - Discovers project source files while ignoring `.git`, virtual environments (`venv`, `.venv`), build artifacts (`dist`, `build`, `__pycache__`), and dependencies (`node_modules`).
   - Ignores sensitive files: `.env`, `.secrets`, private keys (`*.pem`, `id_rsa`), and credentials.
2. **SQLite FTS5 Full-Text Search**:
   - Indexes file contents and AST symbol declarations into `.coder/index.db`.
   - Uses BM25 ranking to retrieve matching lines and surrounding code context.
   - Recovers automatically from index corruption by rebuilding the database schema if corrupted.
3. **AST Symbol Discovery**:
   - Parses Python files using `ast.walk` to identify classes, functions, and methods with exact line numbers.
4. **Context Budget Manager**:
   - Operates within `CODER_CONTEXT_TOKENS` (default: 8,192; keep aligned with the server's `-c` value).
   - Reserves `CODER_RESERVED_TOKENS` (default: 2,048) strictly for each model generation request.
   - Continues responses up to `CODER_MAX_CONTINUATIONS` (default: 2) when the server reports a token-limit stop.
   - Available prompt budget: `8192 - 2048 = 6144` tokens.
   - Fits prompts using subword split patterns and character heuristics via binary search.
   - Automatically prunes older conversation turns when context overflows, preserving the system prompt and current task.

---

## Safe Editing & Verification Pipeline

All modifications performed by Iqbyte are safeguarded by deterministic Python guards:

```text
[Proposed Modification]
       │
       ▼
1. Safety Checks ──────────► Path Traversal / Outside Project Root? -> Reject
       │                     Secret File (.env, key)?                -> Reject
       │                     Symlink or Junction Target?             -> Reject
       ▼
2. Edit Context ───────────► Target snippet count != 1?              -> Reject
       │                     Diff context mismatch?                  -> Reject
       ▼
3. Syntax Check ───────────► ast.parse(new_code) syntax error?       -> Reject
       │
       ▼
4. Git Snapshot ───────────► Backup target files to .coder/checkpoints/<id>
       │
       ▼
5. Disk Write & Readback ──► Write UTF-8 bytes to disk
       │                     Read back from disk and verify byte match
       ▼
6. Verifier Pipeline ──────► Run syntax, Ruff linting, Mypy, and Pytest
       │
    ┌──┴──┐
 [PASS] [FAIL]
    │      │
    │      ▼
    │   Bounded Self-Repair Loop (up to 3 iterations)
    │      ├─► Model fixes error -> Re-verify
    │      └─► Iterations exhausted -> Rollback from Checkpoint
    ▼
[Complete]
```

### Safety Limitations

- Iqbyte safeguards file structure, syntax, and known test cases; it cannot guarantee semantic business correctness.
- Shell command execution is restricted to safe development commands (`pytest`, `ruff`, `mypy`, `git status`, `git diff`). Shell chaining operators (`;`, `&&`, `|`) are blocked.
- Developers should maintain clean Git working states prior to running agent sessions.

---

## Configuration Reference

Iqbyte is configured using environment variables or a `.env` file via `pydantic-settings`:

| Environment Variable                | Config Property               | Type    | Default                      | Description                                 |
| :---------------------------------- | :---------------------------- | :------ | :--------------------------- | :------------------------------------------ |
| `CODER_MODEL`                       | `model_name`                  | `str`   | `"local-model"`              | Model identifier passed to local server.    |
| `CODER_BASE_URL`                    | `model_base_url`              | `str`   | `"http://127.0.0.1:1234/v1"` | URL of the local OpenAI-compatible server.  |
| `CODER_API_KEY`                     | `model_api_key`               | `str`   | `"local"`                    | API key for local server authentication.    |
| `CODER_TIMEOUT`                     | `model_timeout`               | `int`   | `120`                        | HTTP request timeout in seconds.            |
| `CODER_CONTEXT_TOKENS`              | `max_context_tokens`          | `int`   | `8192`                       | Maximum model context window; align with the server's context setting. |
| `CODER_RESERVED_TOKENS`             | `reserved_generation_tokens`  | `int`   | `2048`                       | Tokens requested for each model generation call. |
| `CODER_MAX_CONTINUATIONS`            | `max_generation_continuations`| `int`   | `2`                          | Bounded extra calls when generation stops at its token limit (0–5). |
| `CODER_MAX_ITERATIONS`              | `max_agent_iterations`        | `int`   | `10`                         | Maximum autonomous loop steps per task.     |
| `CODER_TEMPERATURE`                 | `model_temperature`           | `float` | `0.2`                        | Sampling temperature for model generation.  |
| `CODER_INDEX_PATH`                  | `index_db_path`               | `str`   | `".coder/index.db"`          | Path to local SQLite FTS5 search index.     |
| `CODER_MAX_PROJECT_FILES`           | `max_project_files`           | `int`   | `200`                        | Maximum files indexed in repository tree.   |
| `CODER_MAX_FILE_BYTES`              | `max_file_bytes`              | `int`   | `100000`                     | Maximum file size (bytes) for reading.      |
| `CODER_MAX_FILE_CHARS`              | `max_file_chars`              | `int`   | `800`                        | Character snippet limit in context trees.   |
| `CODER_MAX_REPAIR_ITERATIONS`       | `max_repair_iterations`       | `int`   | `3`                          | Maximum self-repair retry iterations.       |
| `CODER_ENABLE_GIT_CHECKPOINTS`      | `enable_git_checkpoints`      | `bool`  | `true`                       | Enable non-destructive Git checkpoints.     |
| `CODER_ENABLE_SPECULATIVE_DECODING` | `enable_speculative_decoding` | `bool`  | `false`                      | Experimental speculative decoding flag.     |
| `CODER_BENCHMARK_DIR`               | `benchmark_results_dir`       | `str`   | `"benchmarks/results"`       | Directory for benchmark JSONL/MD reports.   |

---

## Project Structure

```text
Local-coding-agent/
├── benchmarks/                     # Benchmark suite and task definitions
│   ├── tasks.json                  # Standardized 10-task evaluation dataset
│   └── results/                    # Generated benchmark output reports
├── docs/                           # Architecture and security specifications
│   ├── architecture.md             # Subsystem design and dataflow
│   └── security.md                 # Security model, sandbox rules, secret policy
├── src/
│   └── coder/                      # Primary package source
│       ├── agent/                  # Agent core logic
│       │   ├── action.py           # JSON action block parser
│       │   ├── budget.py           # ContextBudgetManager and token heuristics
│       │   ├── context.py          # ProjectContextBuilder and repository tree
│       │   ├── intent.py           # IntentClassifier and query routing
│       │   ├── orchestrator.py     # AgentOrchestrator autonomous loop
│       │   ├── planner.py          # TaskPlanner implementation planner
│       │   └── state.py            # AgentState and status tracking
│       ├── evaluation/             # Evaluation and benchmarking engine
│       │   ├── benchmark.py        # BenchmarkRunner and task execution
│       │   ├── evaluator.py        # TaskEvaluator and acceptance checkers
│       │   └── metrics.py          # TaskMetric and benchmark summaries
│       ├── inference/              # Inference client and runtime profiling
│       │   ├── base.py             # BaseInferenceModel interface
│       │   ├── baseline.py         # InferenceBenchmarker and hardware profiling
│       │   └── local_model.py      # OpenAI SDK client for llama.cpp
│       ├── repository/             # Repository indexer
│       │   └── index.py            # SQLite FTS5 index and symbol extractor
│       ├── safety/                 # Safety guards, policies, and checkpoints
│       │   ├── audit.py            # AuditLog immutable action recorder
│       │   ├── checkpoint.py       # GitCheckpointManager non-destructive rollback
│       │   ├── command_policy.py   # Whitelisted command runner
│       │   ├── editor.py           # SafeEditor pre-validation and diff engine
│       │   ├── permissions.py      # ApprovalPolicy permission model
│       │   ├── secrets.py          # Secret file and pattern detection
│       │   └── verifier.py         # CodeVerifier and BoundedRepairLoop
│       ├── tools/                  # Deterministic filesystem & analysis tools
│       │   ├── code_search.py      # Pure-Python and Ripgrep search engine
│       │   ├── file_reader.py      # Bounded UTF-8 file reader
│       │   ├── file_search.py      # Filename matcher and fuzzy finder
│       │   ├── patch.py            # Patch parser and unified diff generator
│       │   ├── registry.py         # ToolRegistry dispatcher
│       │   └── test_runner.py      # Subprocess Pytest test runner
│       ├── cli.py                  # Typer CLI application and REPL
│       ├── config.py               # Pydantic Settings configuration
│       └── exceptions.py           # Custom exception hierarchy
├── tests/                          # Automated Pytest test suite (187 tests)
├── .env.example                    # Sample configuration template
├── AGENTS.md                       # Coding agent architecture guidelines
├── pyproject.toml                  # Packaging and tool configurations
└── README.md                       # Technical product documentation
```

---

## Testing & Quality Assurance

Iqbyte includes a comprehensive automated test suite verifying every component without requiring a live inference server during unit testing.

### Running Automated Tests

```powershell
# Run the complete test suite
pytest -v

# Run tests with short summary
pytest -q
```

**Current Test Results**:

```text
187 passed in 2.81s (0 failed, 0 warnings)
```

### Running Linting Checks

```powershell
# Check code style with Ruff
ruff check .

# Automatically apply safe fixes
ruff check --fix .
```

---

## Performance & Benchmarks

### Live Inference Baseline Measurements

Measured against `Qwen2.5-Coder-3B-Instruct-GGUF` (`Q4_K_M`) served via `llama-server`:

- **Operating System**: Windows 11
- **System Memory**: 15.83 GB RAM (Process Resident RAM: **66.3 MB**)
- **GPU VRAM**: **1,625 MB** allocated (`-ngl 10` on 4 GB GPU)
- **Context Size**: 2,048 tokens

| Workload                                     | Prompt / Gen Tokens | TTFT         | Prompt Time  | Throughput        | Total Latency | Peak RAM    | Status   |
| :------------------------------------------- | :------------------ | :----------- | :----------- | :---------------- | :------------ | :---------- | :------- |
| **#1: Code Generation** (Function creation)  | 46 / 364            | 677.0 ms     | 677.0 ms     | **16.0 tokens/s** | 23.38 s       | 66.3 MB     | PASS     |
| **#2: Code Explanation** (GIL explanation)   | 49 / 22             | 61.6 ms      | 61.6 ms      | **16.8 tokens/s** | 1.32 s        | 66.3 MB     | PASS     |
| **#3: Code Refactoring** (Function refactor) | 65 / 265            | 1374.0 ms    | 1374.0 ms    | **17.3 tokens/s** | 16.59 s       | 66.3 MB     | PASS     |
| **Average**                                  | —                   | **704.2 ms** | **704.2 ms** | **16.7 tokens/s** | **13.77 s**   | **66.3 MB** | **PASS** |

### Benchmark Evaluation Suite

Iqbyte includes a versioned 10-task evaluation suite located at `benchmarks/tasks.json` testing:

1. File creation with exact function signatures.
2. Bug diagnosis and targeted snippet replacement.
3. Class refactoring and method extraction.
4. Test failure detection and bounded repair.
5. Search retrieval and multi-file cross-referencing.

Run the suite using:

```powershell
coder benchmark
```

Results are saved to `benchmarks/results/benchmark_report_<timestamp>.jsonl` and `.md`.

---

## Troubleshooting

### 1. `InferenceError: Model request failed: Connection refused`

- **Cause**: The `llama-server` process is not running or listening on a different port.
- **Solution**: Confirm `llama-server` is active:
  ```powershell
  curl.exe http://127.0.0.1:1234/v1/models
  ```
  If using another port, set `CODER_BASE_URL` in `.env`.

### 2. `ContextLengthExceededError: Model context length exceeded`

- **Cause**: The prompt plus requested generation tokens exceed the model's server context (`-c`).
- **Solution**: Iqbyte automatically prunes intermediate turns and retries. If the task requires more context, increase `-c` on `llama-server` (e.g., `-c 4096`) and update `CODER_CONTEXT_TOKENS=4096` in `.env` if your VRAM allows.

### 3. Out-of-Memory (CUDA OOM / System RAM exhaustion)

- **Cause**: Offloading too many layers (`-ngl`) to GPU.
- **Solution**: Reduce GPU layers in the server command:
  ```powershell
  llama-server -m <path> -c 8192 -ngl 6
  ```

### 4. `Search failed: file is not a database`

- **Cause**: Corrupted SQLite FTS5 index file (`.coder/index.db`).
- **Solution**: Iqbyte auto-rebuilds corrupted indexes on init, or you can force a clean rebuild:
  ```powershell
  coder index --rebuild
  ```

### 5. `PatchError: Target snippet matches 2 locations`

- **Cause**: The targeted code snippet appears multiple times in the file.
- **Solution**: Provide more surrounding context lines so the target snippet matches exactly one location.

---

## Security & Privacy

Iqbyte is engineered for local-first developer security:

- **Local Data Boundary**: Prompt content and source files are processed entirely on `localhost`. No telemetry, external API requests, or tracking metrics are transmitted.
- **Secret Shielding**: `.env`, credentials, cloud keys (`.aws/`, `.ssh/`), and private keys are excluded from search indexes, context builder snapshots, and model prompts.
- **Path Traversal Protection**: All filesystem targets are resolved strictly within the project repository root. Path traversals (`../`), UNC paths, and symlink escapes are rejected.
- **Restricted Command Execution**: Shell commands are executed without `shell=True` and governed by an allowlist. Chained commands (`&&`, `;`, `|`) are blocked.
- **Non-Destructive Rollback**: Checkpoints are stored in `.coder/checkpoints` and restore files individually without executing `git reset --hard`.

---

## Roadmap

Planned improvements and experimental areas:

- [ ] **Tree-sitter Parsing**: Multi-language concrete syntax tree parsing for Go, Rust, TypeScript, and C++ (currently AST parsing is Python-focused).
- [ ] **Speculative Decoding**: Support for draft model speculative decoding once stable runtime support is benchmarked.
- [ ] **Multi-File Refactoring Workflows**: Enhanced dependency graph tracking for simultaneous multi-file symbol renames.
- [ ] **Cross-Platform Verification**: Dedicated CI testing on Linux and macOS environments.

---

## Contributing

Contributions to Iqbyte are welcome! Every change enters `main` via a reviewed and CI-verified Pull Request (direct pushes to `main` are strictly prohibited).

Please read [CONTRIBUTING.md](CONTRIBUTING.md) for the full contributor and maintainer workflow, branch naming conventions, and local verification checks, and review our [Code of Conduct](CODE_OF_CONDUCT.md) and [Security Policy](SECURITY.md).

1. Fork the repository and create a branch (`feature/<name>`, `fix/<name>`, `docs/<name>`, `chore/<name>`, or `refactor/<name>`):
   ```powershell
   git checkout -b feature/your-feature-name
   ```
2. Set up the development environment and install dependencies:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
3. Run all verification checks before opening a pull request:
   ```powershell
   ruff check .
   ruff format --check .
   pytest -v
   ```
4. Submit a pull request targeting `main` describing the changes, tests added, and rationale.

---

## License & Acknowledgments

### License

This project is licensed under the [MIT License](LICENSE).

### Acknowledgments

- **Qwen Team (Alibaba Cloud)** for releasing the [Qwen2.5-Coder](https://github.com/QwenLM/Qwen2.5-Coder) family of open-weight coding models.
- **Georgi Gerganov & llama.cpp Contributors** for providing high-efficiency local LLM inference runtime.
- **Tiangolo & Textualize** for [Typer](https://typer.tiangolo.com/) and [Rich](https://github.com/Textualize/rich).
- **Astral** for [Ruff](https://github.com/astral-sh/ruff).
