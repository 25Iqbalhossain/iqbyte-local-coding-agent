# Coding Agent Architecture and Guidelines

This document outlines the architecture, roles, and extension guidelines for the Local Coding Agent.

## Agent System Overview

The system is designed to operate locally on developer machines with bounded resources (e.g. 4GB VRAM, 16GB RAM):

1. **Context Management (`coder.agent.context`)**:
   - `ProjectContextBuilder` generates bounded snapshots of repository structure and key source files.
   - Enforces context budget limits to fit local LLM context windows (e.g. 2048 tokens).
   - Guarantees safety: secret files (`.env`, tokens, private keys) are never read or passed to models. Symlinks and path traversal attempts are skipped.

2. **Intent Routing (`coder.agent.intent`)**:
   - Classifies prompts into `WHOLE_PROJECT`, `PROJECT_ARCHITECTURE`, `EXPLICIT_FILE`, or `GENERAL_QUERY`.
   - Routes whole-project questions to project context, explicit file questions to file reader, and general queries without unnecessary context loading.

3. **Orchestration (`coder.agent.orchestrator`)**:
   - Coordinates repository inspection, file explanation, and implementation planning.

4. **Task Planning (`coder.agent.planner`)**:
   - Produces structured implementation plans with steps, testing strategies, risks, and criteria.

5. **Local Inference (`coder.inference.local_model`)**:
   - Communicates with local inference servers (e.g. llama.cpp) via OpenAI-compatible endpoints.
