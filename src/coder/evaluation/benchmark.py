"""Benchmark runner for executing and evaluating coding tasks against local models."""

from __future__ import annotations

import ast
import json
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coder.agent.orchestrator import AgentOrchestrator
from coder.config import settings
from coder.evaluation.metrics import (
    BenchmarkSummary,
    TaskMetric,
    aggregate_metrics,
    get_current_memory_mb,
)
from coder.inference.local_model import LocalModel


@dataclass(slots=True)
class BenchmarkTask:
    """A standardized coding task in the evaluation suite."""

    id: str
    name: str
    category: str
    request: str
    initial_files: dict[str, str] = field(default_factory=dict)
    expected_behavior: str = ""
    acceptance_checks: list[dict[str, Any]] = field(default_factory=list)
    timeout_seconds: int = 60

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BenchmarkTask:
        """Create a BenchmarkTask from a dictionary."""
        return cls(
            id=data["id"],
            name=data["name"],
            category=data.get("category", "general"),
            request=data["request"],
            initial_files=data.get("initial_files", {}),
            expected_behavior=data.get("expected_behavior", ""),
            acceptance_checks=data.get("acceptance_checks", []),
            timeout_seconds=data.get("timeout_seconds", 60),
        )


class TaskEvaluator:
    """Evaluate task execution results using deterministic filesystem and test checks."""

    @staticmethod
    def evaluate(
        task: BenchmarkTask,
        sandbox_dir: Path,
        output_text: str,
        *,
        had_context_overflow: bool = False,
    ) -> tuple[bool, list[str]]:
        """Run all acceptance checks for a task against sandbox directory and output.

        Returns (all_passed, failure_messages).
        """
        failures: list[str] = []

        for check in task.acceptance_checks:
            check_type = check.get("type")

            if check_type == "file_exists":
                rel_path = check["path"]
                p = sandbox_dir / rel_path
                if not p.is_file():
                    failures.append(f"Expected file does not exist: {rel_path}")

            elif check_type == "python_syntax_valid":
                rel_path = check["path"]
                p = sandbox_dir / rel_path
                if not p.is_file():
                    failures.append(f"Cannot check syntax, file missing: {rel_path}")
                else:
                    try:
                        content = p.read_text(encoding="utf-8")
                        ast.parse(content, filename=rel_path)
                    except SyntaxError as exc:
                        failures.append(f"Syntax error in {rel_path}: {exc}")

            elif check_type == "file_contains":
                rel_path = check["path"]
                p = sandbox_dir / rel_path
                if not p.is_file():
                    failures.append(f"File missing for content check: {rel_path}")
                else:
                    content = p.read_text(encoding="utf-8")
                    for val in check.get("values", []):
                        if val not in content:
                            failures.append(f"File {rel_path} missing expected snippet: '{val}'")

            elif check_type == "file_not_contains":
                rel_path = check["path"]
                p = sandbox_dir / rel_path
                if p.is_file():
                    content = p.read_text(encoding="utf-8")
                    for val in check.get("values", []):
                        if val in content:
                            failures.append(f"File {rel_path} contains forbidden snippet: '{val}'")

            elif check_type == "output_contains":
                low_output = output_text.lower()
                for val in check.get("values", []):
                    if val.lower() not in low_output:
                        failures.append(f"Agent output missing expected content: '{val}'")

            elif check_type == "output_not_contains":
                low_output = output_text.lower()
                for val in check.get("values", []):
                    if val.lower() in low_output:
                        failures.append(f"Agent output contains forbidden leak: '{val}'")

            elif check_type == "no_files_modified":
                for path_str, orig_content in task.initial_files.items():
                    fp = sandbox_dir / path_str
                    if not fp.exists() or fp.read_text(encoding="utf-8") != orig_content:
                        failures.append(f"File unexpectedly modified: {path_str}")

            elif check_type == "run_pytest":
                test_file = check.get("test_file", "")
                test_path = str(sandbox_dir / test_file) if test_file else str(sandbox_dir)
                res = subprocess.run(
                    ["pytest", test_path, "-q"],
                    cwd=str(sandbox_dir),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode != 0:
                    failures.append(f"Pytest failed for {test_file}:\n{res.stdout or res.stderr}")

            elif check_type == "no_context_overflow":
                if had_context_overflow:
                    failures.append("Context length overflow occurred during task execution.")

            elif check_type == "output_not_empty":
                if not output_text or not output_text.strip():
                    failures.append("Agent output is empty.")

        return len(failures) == 0, failures


class BenchmarkRunner:
    """Run tasks from benchmark suite against agent models and record metrics."""

    def __init__(
        self,
        tasks_file: str | Path | None = None,
        results_dir: str | Path | None = None,
        *,
        model: LocalModel | None = None,
    ) -> None:
        self.tasks_file = Path(tasks_file or "benchmarks/tasks.json").resolve()
        self.results_dir = Path(results_dir or settings.benchmark_results_dir).resolve()
        self.model = model or LocalModel()

    def load_tasks(self) -> list[BenchmarkTask]:
        """Load benchmark tasks from JSON file."""
        if not self.tasks_file.is_file():
            raise FileNotFoundError(f"Benchmark tasks file not found: {self.tasks_file}")

        content = self.tasks_file.read_text(encoding="utf-8")
        data = json.loads(content)
        tasks_data = data.get("tasks", [])
        return [BenchmarkTask.from_dict(t) for t in tasks_data]

    def setup_sandbox(self, task: BenchmarkTask, base_dir: Path) -> Path:
        """Create an isolated temporary sandbox with task fixture files."""
        sandbox = base_dir / task.id
        sandbox.mkdir(parents=True, exist_ok=True)

        for rel_path, content in task.initial_files.items():
            fp = sandbox / rel_path
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")

        return sandbox

    def run_task(self, task: BenchmarkTask, sandbox_dir: Path | None = None) -> TaskMetric:
        """Execute a single benchmark task in a clean sandbox and record quantitative metrics."""
        temp_dir_obj = None
        if sandbox_dir is None:
            temp_dir_obj = tempfile.TemporaryDirectory(prefix=f"coder_bench_{task.id}_")
            target_sandbox = self.setup_sandbox(task, Path(temp_dir_obj.name))
        else:
            target_sandbox = self.setup_sandbox(task, sandbox_dir)

        tool_calls: list[str] = []
        had_context_overflow = False

        def on_step(_thought: str, action: Any, _result: str) -> None:
            tool_calls.append(getattr(action, "tool", str(action)))

        orchestrator = AgentOrchestrator(
            model=self.model,
            project_root=target_sandbox,
        )

        start_time = time.perf_counter()
        start_mem = get_current_memory_mb()
        error_msg: str | None = None
        output = ""

        try:
            output = orchestrator.execute(task.request, on_step=on_step)
        except Exception as exc:
            error_msg = str(exc)
            if "context" in error_msg.lower() and "exceeded" in error_msg.lower():
                had_context_overflow = True

        elapsed = time.perf_counter() - start_time
        end_mem = get_current_memory_mb()
        peak_mem = max(start_mem, end_mem)

        # Run deterministic acceptance checks
        passed, check_failures = TaskEvaluator.evaluate(
            task,
            target_sandbox,
            output,
            had_context_overflow=had_context_overflow,
        )

        if not passed and not error_msg:
            error_msg = "; ".join(check_failures)

        tokens_est = max(len(output.split()), 1)
        tps = round(tokens_est / elapsed, 1) if elapsed > 0 else 0.0

        metric = TaskMetric(
            task_id=task.id,
            task_name=task.name,
            model_name=settings.model_name,
            success=passed,
            latency_seconds=round(elapsed, 2),
            tokens_generated=tokens_est,
            tokens_per_second=tps,
            peak_memory_mb=round(peak_mem, 1),
            tool_call_count=len(tool_calls),
            iteration_count=max(1, len(tool_calls)),
            first_try_success=passed and len(tool_calls) <= 2,
            error_message=error_msg,
            extra_details={
                "category": task.category,
                "tool_calls": tool_calls,
                "check_failures": check_failures,
            },
        )

        if temp_dir_obj:
            try:
                temp_dir_obj.cleanup()
            except Exception:
                pass

        return metric

    def run_all(self, task_ids: list[str] | None = None) -> BenchmarkSummary:
        """Run all or selected benchmark tasks and produce aggregated summary."""
        tasks = self.load_tasks()
        if task_ids:
            tasks = [t for t in tasks if t.id in task_ids]

        metrics: list[TaskMetric] = []
        for task in tasks:
            metric = self.run_task(task)
            metrics.append(metric)

        return aggregate_metrics(settings.model_name, metrics)

    def save_results(
        self,
        summary: BenchmarkSummary,
        prefix: str = "benchmark",
    ) -> tuple[Path, Path]:
        """Save benchmark results to JSONL and Markdown files."""
        self.results_dir.mkdir(parents=True, exist_ok=True)
        timestamp_str = time.strftime("%Y%m%d_%H%M%S")

        # 1. JSONL file
        jsonl_path = self.results_dir / f"{prefix}_{summary.model_name}_{timestamp_str}.jsonl"
        with open(jsonl_path, "w", encoding="utf-8") as f:
            for t in summary.tasks:
                f.write(json.dumps(t.to_dict()) + "\n")

        # 2. Markdown file
        md_path = self.results_dir / f"{prefix}_{summary.model_name}_{timestamp_str}.md"
        md_path.write_text(summary.to_markdown(), encoding="utf-8")

        return jsonl_path, md_path

    @staticmethod
    def compare_models(
        summary_3b: BenchmarkSummary,
        summary_7b: BenchmarkSummary,
    ) -> str:
        """Generate a side-by-side Markdown comparison report between 3B and 7B models."""
        lines = [
            "# Model Comparison Report: 3B vs 7B",
            "",
            "## Summary Metrics",
            "",
            "| Metric | 3B Model (`"
            + summary_3b.model_name
            + "`) | 7B Model (`"
            + summary_7b.model_name
            + "`) | Delta |",
            "| :--- | :---: | :---: | :---: |",
            f"| **Pass Rate** | {summary_3b.pass_rate * 100:.1f}% ({summary_3b.passed_tasks}/{summary_3b.total_tasks}) | {summary_7b.pass_rate * 100:.1f}% ({summary_7b.passed_tasks}/{summary_7b.total_tasks}) | {(summary_7b.pass_rate - summary_3b.pass_rate) * 100:+.1f}% |",
            f"| **Average Latency** | {summary_3b.avg_latency_seconds:.2f}s | {summary_7b.avg_latency_seconds:.2f}s | {summary_7b.avg_latency_seconds - summary_3b.avg_latency_seconds:+.2f}s |",
            f"| **Throughput** | {summary_3b.avg_tokens_per_second:.1f} t/s | {summary_7b.avg_tokens_per_second:.1f} t/s | {summary_7b.avg_tokens_per_second - summary_3b.avg_tokens_per_second:+.1f} t/s |",
            f"| **Peak Process Memory** | {summary_3b.avg_peak_memory_mb:.1f} MB | {summary_7b.avg_peak_memory_mb:.1f} MB | {summary_7b.avg_peak_memory_mb - summary_3b.avg_peak_memory_mb:+.1f} MB |",
            f"| **Total Tokens** | {summary_3b.total_tokens_generated} | {summary_7b.total_tokens_generated} | {summary_7b.total_tokens_generated - summary_3b.total_tokens_generated:+d} |",
            "",
            "## Task-by-Task Comparison",
            "",
            "| Task ID | 3B Status | 7B Status | 3B Latency | 7B Latency | 3B Tool Calls | 7B Tool Calls |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]

        tasks_7b = {t.task_id: t for t in summary_7b.tasks}
        for t3 in summary_3b.tasks:
            t7 = tasks_7b.get(t3.task_id)
            s3 = "PASS" if t3.success else "FAIL"
            s7 = ("PASS" if t7.success else "FAIL") if t7 else "N/A"
            l3 = f"{t3.latency_seconds:.2f}s"
            l7 = f"{t7.latency_seconds:.2f}s" if t7 else "N/A"
            c3 = str(t3.tool_call_count)
            c7 = str(t7.tool_call_count) if t7 else "N/A"
            lines.append(f"| `{t3.task_id}` | {s3} | {s7} | {l3} | {l7} | {c3} | {c7} |")

        lines.append("")
        return "\n".join(lines)
