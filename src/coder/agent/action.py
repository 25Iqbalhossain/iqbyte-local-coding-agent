"""Action protocol parsing and validation for tool-using coding agent."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from coder.exceptions import ActionParseError

JSON_BLOCK_PATTERN = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass(slots=True)
class AgentAction:
    """A validated action requested by the agent."""

    tool: str
    arguments: dict[str, Any]
    thought: str = ""

    def is_finish(self) -> bool:
        """Check if this action signals task completion."""
        return self.tool in ("finish", "complete", "done")


def parse_action(text: str) -> AgentAction:
    """Extract and validate a structured agent action from model output text.

    Supports:
    - Markdown fenced JSON blocks: ```json { "tool": ..., "arguments": ... } ```
    - Plain JSON text: { "tool": ..., "arguments": ... }
    - Fallback heuristic for finish/answers
    """
    if not text or not text.strip():
        raise ActionParseError("Model output is empty.")

    cleaned = text.strip()

    # Strategy 1: Find fenced code blocks
    matches = JSON_BLOCK_PATTERN.findall(cleaned)
    raw_json = None

    if matches:
        raw_json = matches[0]
    else:
        # Strategy 2: Search for raw JSON object delimited by { and }
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            raw_json = cleaned[start : end + 1]

    if not raw_json:
        # If no JSON found, treat as conversational completion or general answer
        return AgentAction(
            tool="finish",
            arguments={"summary": cleaned},
            thought="Direct answer provided.",
        )

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        # Fallback 1: remove trailing commas and comments
        fixed_json = re.sub(r"//.*?\n", "\n", raw_json)
        fixed_json = re.sub(r",\s*([}\]])", r"\1", fixed_json)
        try:
            data = json.loads(fixed_json)
        except json.JSONDecodeError as exc:
            raise ActionParseError(
                f"Failed to parse action JSON: {exc}. "
                "Ensure the action is valid JSON with 'tool' and 'arguments' keys."
            ) from exc

    if isinstance(data, list) and data:
        data = data[0]

    if not isinstance(data, dict):
        raise ActionParseError("Parsed action must be a JSON object.")

    tool = data.get("tool") or data.get("action") or data.get("name")
    arguments = None

    if not tool or not isinstance(tool, str):
        # Support OpenAI-style tool_calls or function objects
        if "tool_calls" in data and isinstance(data["tool_calls"], list) and data["tool_calls"]:
            tc = data["tool_calls"][0]
            func = tc.get("function", {}) if isinstance(tc, dict) else {}
            tool = func.get("name")
            arguments = func.get("arguments")
        elif "function" in data and isinstance(data["function"], dict):
            func = data["function"]
            tool = func.get("name")
            arguments = func.get("arguments")
        elif "summary" in data or "answer" in data:
            return AgentAction(
                tool="finish",
                arguments={"summary": data.get("summary") or data.get("answer")},
                thought=str(data.get("thought", "")),
            )
        else:
            raise ActionParseError("Action missing required 'tool' field.")

    if arguments is None:
        for key in ("arguments", "args", "parameters"):
            if key in data and data[key] is not None:
                arguments = data[key]
                break

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (json.JSONDecodeError, ValueError, TypeError):
            arguments = {"raw": arguments}

    if arguments is None:
        # Fallback: flat arguments in JSON object
        arguments = {
            k: v
            for k, v in data.items()
            if k not in ("tool", "action", "name", "thought", "type")
        }

    if not isinstance(arguments, dict):
        raise ActionParseError("Action 'arguments' must be a dictionary/object.")

    thought = str(data.get("thought", ""))

    return AgentAction(
        tool=str(tool).strip(),
        arguments=arguments,
        thought=thought.strip(),
    )
