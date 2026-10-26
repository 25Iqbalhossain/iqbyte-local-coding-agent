"""Metrics collection and reporting for agent evaluations and benchmarks."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from coder.inference.baseline import get_process_memory_mb


def get_current_memory_mb() -> float:
    """Return the current process RSS memory in megabytes."""
    return get_process_memory_mb()


@dataclass(slots=True)
class TaskMetric:
    """Quantitative measurements for a single benchmark task."""

    task_id: str
    task_name: str
    model_name: str
    success: bool
    latency_seconds: float
    tokens_generated: int
    tokens_per_second: float
    peak_memory_mb: float
    tool_call_count: int
    iteration_count: int
    first_try_success: bool
    error_message: str | None = None
    extra_details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert metric to serializable dictionary."""
        return asdict(self)


@dataclass(slots=True)
class BenchmarkSummary:
    """Aggregated results across an evaluation suite."""

    model_name: str
    total_tasks: int
    passed_tasks: int
    failed_tasks: int
    pass_rate: float
    avg_latency_seconds: float
    avg_tokens_per_second: float
    avg_peak_memory_mb: float
    total_tokens_generated: int
    tasks: list[TaskMetric] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Convert summary to serializable dictionary."""
        return {
            "model_name": self.model_name,
            "total_tasks": self.total_tasks,
            "passed_tasks": self.passed_tasks,
            "failed_tasks": self.failed_tasks,
            "pass_rate": round(self.pass_rate, 3),
            "avg_latency_seconds": round(self.avg_latency_seconds, 2),
            "avg_tokens_per_second": round(self.avg_tokens_per_second, 1),
            "avg_peak_memory_mb": round(self.avg_peak_memory_mb, 1),
            "total_tokens_generated": self.total_tokens_generated,
            "timestamp": self.timestamp,
            "tasks": [t.to_dict() for t in self.tasks],
        }

    def to_json(self, indent: int = 2) -> str:
        """Serialize benchmark summary to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)

    def to_markdown(self) -> str:
        """Format benchmark summary as a Markdown report."""
        lines = [
            f"# Benchmark Evaluation Report: {self.model_name}",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| **Model** | `{self.model_name}` |",
            f"| **Total Tasks** | {self.total_tasks} |",
            f"| **Passed Tasks** | {self.passed_tasks} ({self.pass_rate * 100:.1f}%) |",
            f"| **Failed Tasks** | {self.failed_tasks} |",
            f"| **Average Latency** | {self.avg_latency_seconds:.2f}s |",
            f"| **Average Throughput** | {self.avg_tokens_per_second:.1f} tokens/s |",
            f"| **Peak Process Memory** | {self.avg_peak_memory_mb:.1f} MB |",
            f"| **Total Tokens** | {self.total_tokens_generated} |",
            "",
            "## Task Details",
            "",
            "| Task ID | Name | Status | Latency | Tokens/s | Tool Calls | First Try |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        ]

        for t in self.tasks:
            status = "PASS" if t.success else "FAIL"
            first_try = "Yes" if t.first_try_success else "No"
            lines.append(
                f"| `{t.task_id}` | {t.task_name} | {status} | "
                f"{t.latency_seconds:.2f}s | {t.tokens_per_second:.1f} | "
                f"{t.tool_call_count} | {first_try} |"
            )

        lines.append("")
        return "\n".join(lines)


def aggregate_metrics(model_name: str, task_metrics: list[TaskMetric]) -> BenchmarkSummary:
    """Aggregate individual task metrics into a comprehensive BenchmarkSummary."""
    total = len(task_metrics)
    if total == 0:
        return BenchmarkSummary(
            model_name=model_name,
            total_tasks=0,
            passed_tasks=0,
            failed_tasks=0,
            pass_rate=0.0,
            avg_latency_seconds=0.0,
            avg_tokens_per_second=0.0,
            avg_peak_memory_mb=0.0,
            total_tokens_generated=0,
        )

    passed = sum(1 for t in task_metrics if t.success)
    failed = total - passed
    pass_rate = passed / total
    avg_latency = sum(t.latency_seconds for t in task_metrics) / total
    avg_tps = sum(t.tokens_per_second for t in task_metrics) / total
    avg_mem = sum(t.peak_memory_mb for t in task_metrics) / total
    total_tokens = sum(t.tokens_generated for t in task_metrics)

    return BenchmarkSummary(
        model_name=model_name,
        total_tasks=total,
        passed_tasks=passed,
        failed_tasks=failed,
        pass_rate=pass_rate,
        avg_latency_seconds=avg_latency,
        avg_tokens_per_second=avg_tps,
        avg_peak_memory_mb=avg_mem,
        total_tokens_generated=total_tokens,
        tasks=task_metrics,
    )
