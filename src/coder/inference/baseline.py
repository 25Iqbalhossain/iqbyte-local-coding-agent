"""Baseline inference measurement and runtime profiling for local LLMs."""

from __future__ import annotations

import os
import platform
import subprocess
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from coder.config import settings
from coder.inference.local_model import LocalModel


def get_process_memory_mb() -> float:
    """Return the current process RSS memory in megabytes."""
    try:
        import psutil

        process = psutil.Process(os.getpid())
        return process.memory_info().rss / (1024 * 1024)
    except (ImportError, OSError, AttributeError):
        pass

    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                wintypes.DWORD,
            ]
            ctypes.windll.psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb
            ):
                return round(counters.WorkingSetSize / (1024 * 1024), 2)
        except (AttributeError, OSError, ValueError):
            pass

    return 0.0


def get_gpu_vram_mb() -> float | None:
    """Query nvidia-smi for current GPU memory used in megabytes if available."""
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,nounits,noheader"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip().splitlines()[0].strip())
    except (subprocess.SubprocessError, OSError, ValueError):
        pass
    return None


@dataclass(slots=True)
class InferenceBaselineResult:
    """Detailed measurements from an inference baseline run."""

    model_name: str
    server_url: str
    model_path: str = ""
    quantization: str = ""
    context_window: int = 2048
    prompt: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    time_to_first_token_ms: float = 0.0
    prompt_processing_ms: float = 0.0
    generation_throughput_tps: float = 0.0
    total_latency_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    gpu_vram_mb: float | None = None
    success: bool = True
    error: str | None = None
    raw_timings: dict[str, Any] = field(default_factory=dict)
    hardware_info: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary."""
        return asdict(self)


class InferenceBenchmarker:
    """Collect reproducible inference runtime measurements against local models."""

    def __init__(self, model: LocalModel | None = None) -> None:
        self.model = model or LocalModel()

    @staticmethod
    def get_hardware_info() -> dict[str, Any]:
        """Return platform and memory hardware specifications."""
        info: dict[str, Any] = {
            "os": platform.system(),
            "os_release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
        }
        try:
            import psutil

            vm = psutil.virtual_memory()
            info["total_ram_gb"] = round(vm.total / (1024**3), 2)
            info["available_ram_gb"] = round(vm.available / (1024**3), 2)
        except ImportError:
            if platform.system() == "Windows":
                try:
                    import ctypes

                    class MEMORYSTATUSEX(ctypes.Structure):
                        _fields_ = [
                            ("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                        ]

                    stat = MEMORYSTATUSEX()
                    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                        info["total_ram_gb"] = round(stat.ullTotalPhys / (1024**3), 2)
                        info["available_ram_gb"] = round(stat.ullAvailPhys / (1024**3), 2)
                    else:
                        info["total_ram_gb"] = 16.0
                except (AttributeError, OSError, ValueError):
                    info["total_ram_gb"] = 16.0
            else:
                info["total_ram_gb"] = 16.0

        vram = get_gpu_vram_mb()
        if vram is not None:
            info["gpu_vram_used_mb"] = vram
        else:
            info["gpu_vram_used_mb"] = "N/A or CPU-only"

        return info

    def get_server_metadata(self) -> dict[str, Any]:
        """Fetch model metadata directly from local server /v1/models endpoint."""
        meta: dict[str, Any] = {
            "model_path": "",
            "quantization": "Q4_K_M",
            "context_window": settings.max_context_tokens,
            "trained_context": 32768,
        }
        try:
            models_list = self.model.client.models.list()
            if models_list.data:
                m0 = models_list.data[0]
                meta["model_path"] = getattr(m0, "id", "")
                details = getattr(m0, "meta", {})
                if isinstance(details, dict):
                    meta["quantization"] = details.get("ftype", "Q4_K_M")
                    meta["context_window"] = details.get("n_ctx", settings.max_context_tokens)
                    meta["trained_context"] = details.get("n_ctx_train", 32768)
        except Exception:
            pass
        return meta

    def measure_inference(self, prompt: str) -> InferenceBaselineResult:
        """Execute a non-streaming completion and capture exact token and timing metrics."""
        hw = self.get_hardware_info()
        meta = self.get_server_metadata()
        start_mem = get_process_memory_mb()
        start_vram = get_gpu_vram_mb()

        start_time = time.perf_counter()
        try:
            request: dict[str, Any] = {
                "model": settings.model_name,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": settings.reserved_generation_tokens,
            }
            resp = self.model.client.chat.completions.create(**request)
            elapsed = time.perf_counter() - start_time

            usage = getattr(resp, "usage", None)
            p_tokens = usage.prompt_tokens if usage else len(prompt.split())
            c_tokens = usage.completion_tokens if usage else 0
            t_tokens = usage.total_tokens if usage else p_tokens + c_tokens

            timings = getattr(resp, "timings", {}) or {}
            prompt_ms = timings.get("prompt_ms", 0.0) if isinstance(timings, dict) else 0.0
            throughput = (
                timings.get("predicted_per_second", 0.0) if isinstance(timings, dict) else 0.0
            )

            if not throughput and elapsed > 0 and c_tokens > 0:
                throughput = c_tokens / elapsed

            end_mem = get_process_memory_mb()
            end_vram = get_gpu_vram_mb()

            return InferenceBaselineResult(
                model_name=settings.model_name,
                server_url=settings.model_base_url,
                model_path=meta.get("model_path", ""),
                quantization=meta.get("quantization", ""),
                context_window=meta.get("context_window", settings.max_context_tokens),
                prompt=prompt,
                prompt_tokens=p_tokens,
                completion_tokens=c_tokens,
                total_tokens=t_tokens,
                time_to_first_token_ms=round(prompt_ms, 2),
                prompt_processing_ms=round(prompt_ms, 2),
                generation_throughput_tps=round(throughput, 1),
                total_latency_seconds=round(elapsed, 3),
                peak_memory_mb=round(max(start_mem, end_mem), 1),
                gpu_vram_mb=end_vram or start_vram,
                success=True,
                raw_timings=timings if isinstance(timings, dict) else {},
                hardware_info=hw,
            )
        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            return InferenceBaselineResult(
                model_name=settings.model_name,
                server_url=settings.model_base_url,
                model_path=meta.get("model_path", ""),
                quantization=meta.get("quantization", ""),
                context_window=meta.get("context_window", settings.max_context_tokens),
                prompt=prompt,
                total_latency_seconds=round(elapsed, 3),
                peak_memory_mb=round(get_process_memory_mb(), 1),
                gpu_vram_mb=get_gpu_vram_mb(),
                success=False,
                error=str(exc),
                hardware_info=hw,
            )

    def measure_streaming(self, prompt: str) -> tuple[InferenceBaselineResult, str]:
        """Execute a streaming completion and measure exact Time to First Token (TTFT)."""
        hw = self.get_hardware_info()
        meta = self.get_server_metadata()
        start_mem = get_process_memory_mb()

        start_time = time.perf_counter()
        first_token_time: float | None = None
        chunks: list[str] = []

        try:
            for piece in self.model.stream([{"role": "user", "content": prompt}]):
                if first_token_time is None and piece.strip():
                    first_token_time = time.perf_counter()
                chunks.append(piece)

            total_elapsed = time.perf_counter() - start_time
            ttft_ms = (
                (first_token_time - start_time) * 1000 if first_token_time else total_elapsed * 1000
            )

            full_text = "".join(chunks)
            c_tokens = max(1, len(full_text.split()))
            tps = (
                c_tokens / (total_elapsed - (ttft_ms / 1000))
                if (total_elapsed - (ttft_ms / 1000)) > 0.05
                else c_tokens / total_elapsed
            )

            res = InferenceBaselineResult(
                model_name=settings.model_name,
                server_url=settings.model_base_url,
                model_path=meta.get("model_path", ""),
                quantization=meta.get("quantization", ""),
                context_window=meta.get("context_window", settings.max_context_tokens),
                prompt=prompt,
                prompt_tokens=len(prompt.split()),
                completion_tokens=c_tokens,
                total_tokens=len(prompt.split()) + c_tokens,
                time_to_first_token_ms=round(ttft_ms, 2),
                generation_throughput_tps=round(tps, 1),
                total_latency_seconds=round(total_elapsed, 3),
                peak_memory_mb=round(max(start_mem, get_process_memory_mb()), 1),
                gpu_vram_mb=get_gpu_vram_mb(),
                success=True,
                hardware_info=hw,
            )
            return res, full_text

        except Exception as exc:
            total_elapsed = time.perf_counter() - start_time
            res = InferenceBaselineResult(
                model_name=settings.model_name,
                server_url=settings.model_base_url,
                model_path=meta.get("model_path", ""),
                quantization=meta.get("quantization", ""),
                context_window=meta.get("context_window", settings.max_context_tokens),
                prompt=prompt,
                total_latency_seconds=round(total_elapsed, 3),
                peak_memory_mb=round(get_process_memory_mb(), 1),
                gpu_vram_mb=get_gpu_vram_mb(),
                success=False,
                error=str(exc),
                hardware_info=hw,
            )
            return res, ""

    def run_standard_baseline(self) -> list[InferenceBaselineResult]:
        """Run standard baseline evaluation workloads: short, medium, and code prompt."""
        test_prompts = [
            "Write a Python function named is_prime(n) that checks if a number is prime.",
            "Explain how the Python GIL (Global Interpreter Lock) works and how asyncio relates to it.",
            "Refactor this function to be more efficient:\ndef fib(n):\n    if n <= 1: return n\n    return fib(n-1) + fib(n-2)",
        ]
        results = []
        for prompt in test_prompts:
            res = self.measure_inference(prompt)
            results.append(res)
        return results

    @staticmethod
    def format_report(results: list[InferenceBaselineResult]) -> str:
        """Format baseline measurements as a clear Markdown report."""
        if not results:
            return "No baseline measurements recorded."

        r0 = results[0]
        lines = [
            "# Local Inference Baseline Report",
            "",
            "## Environment & Hardware",
            f"- **Model**: `{r0.model_name}`",
            f"- **Server URL**: `{r0.server_url}`",
            f"- **Model Path**: `{r0.model_path or 'local-gguf'}`",
            f"- **Quantization**: `{r0.quantization or 'Q4_K_M'}`",
            f"- **Context Window**: `{r0.context_window} tokens`",
            f"- **OS**: `{r0.hardware_info.get('os')} {r0.hardware_info.get('os_release')}`",
            f"- **System RAM**: `{r0.hardware_info.get('total_ram_gb')} GB`",
            f"- **GPU VRAM**: `{r0.hardware_info.get('gpu_vram_used_mb')} MB`",
            "",
            "## Baseline Measurements",
            "",
            "| Workload | Status | Tokens (Prompt/Gen) | TTFT | Prompt Time | Throughput | Total Latency | Peak RAM |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]

        for i, r in enumerate(results, 1):
            short_prompt = (r.prompt[:32] + "...") if len(r.prompt) > 35 else r.prompt
            status = "PASS" if r.success else "FAIL"
            ttft = f"{r.time_to_first_token_ms:.1f}ms" if r.time_to_first_token_ms else "N/A"
            p_time = f"{r.prompt_processing_ms:.1f}ms" if r.prompt_processing_ms else "N/A"
            tps = f"{r.generation_throughput_tps:.1f} t/s" if r.generation_throughput_tps else "N/A"
            lines.append(
                f"| #{i}: {short_prompt} | {status} | {r.prompt_tokens}/{r.completion_tokens} | "
                f"{ttft} | {p_time} | {tps} | {r.total_latency_seconds:.2f}s | {r.peak_memory_mb:.1f} MB |"
            )

        # Averages across successful runs
        succ = [r for r in results if r.success]
        if succ:
            avg_lat = sum(r.total_latency_seconds for r in succ) / len(succ)
            avg_tps = sum(
                r.generation_throughput_tps for r in succ if r.generation_throughput_tps
            ) / max(1, len([r for r in succ if r.generation_throughput_tps]))
            avg_mem = sum(r.peak_memory_mb for r in succ) / len(succ)
            lines.extend(
                [
                    "",
                    "## Summary Averages",
                    f"- **Average Latency**: {avg_lat:.2f}s",
                    f"- **Average Generation Throughput**: {avg_tps:.1f} tokens/s",
                    f"- **Average Process Memory**: {avg_mem:.1f} MB",
                ]
            )

        return "\n".join(lines)
