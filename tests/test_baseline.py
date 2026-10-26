"""Tests for local inference baseline profiler and hardware detection."""

from __future__ import annotations

from unittest.mock import MagicMock

from coder.inference.baseline import (
    InferenceBaselineResult,
    InferenceBenchmarker,
    get_process_memory_mb,
)


def test_hardware_info_detection():
    """Verify hardware info captures OS, machine, RAM, and VRAM."""
    info = InferenceBenchmarker.get_hardware_info()
    assert "os" in info
    assert "machine" in info
    assert "total_ram_gb" in info
    assert "gpu_vram_used_mb" in info


def test_process_memory_mb():
    """Verify process memory returns non-negative float and detects real memory on Windows."""
    import platform

    mem = get_process_memory_mb()
    assert isinstance(mem, float)
    if platform.system() == "Windows":
        assert mem > 0.0
    else:
        assert mem >= 0.0


def test_measure_inference_mocked():
    """Verify measure_inference computes tokens and throughput from mocked response."""
    mock_model = MagicMock()
    mock_resp = MagicMock()
    mock_resp.usage.prompt_tokens = 25
    mock_resp.usage.completion_tokens = 50
    mock_resp.usage.total_tokens = 75
    mock_resp.timings = {
        "prompt_ms": 320.5,
        "predicted_per_second": 18.2,
    }
    mock_choice = MagicMock()
    mock_choice.message.content = "def add(a, b): return a + b"
    mock_resp.choices = [mock_choice]

    mock_model.client.chat.completions.create.return_value = mock_resp
    mock_model.client.models.list.return_value = MagicMock(data=[])

    bench = InferenceBenchmarker(model=mock_model)
    res = bench.measure_inference("Write an add function")

    assert res.success is True
    assert res.prompt_tokens == 25
    assert res.completion_tokens == 50
    assert res.total_tokens == 75
    assert res.prompt_processing_ms == 320.5
    assert res.generation_throughput_tps == 18.2
    assert res.total_latency_seconds >= 0.0


def test_measure_streaming_mocked():
    """Verify measure_streaming records TTFT and generated tokens."""
    mock_model = MagicMock()
    mock_model.stream.return_value = iter(["def ", "greet(): ", "return 'hi'"])
    mock_model.client.models.list.return_value = MagicMock(data=[])

    bench = InferenceBenchmarker(model=mock_model)
    res, full_text = bench.measure_streaming("Write a greeting function")

    assert res.success is True
    assert full_text == "def greet(): return 'hi'"
    assert res.completion_tokens >= 3
    assert res.time_to_first_token_ms >= 0.0


def test_format_report():
    """Verify format_report renders valid Markdown with environment and summary."""
    r1 = InferenceBaselineResult(
        model_name="test-model",
        server_url="http://127.0.0.1:1234/v1",
        model_path="test.gguf",
        quantization="Q4_K_M",
        context_window=2048,
        prompt="Test prompt",
        prompt_tokens=10,
        completion_tokens=20,
        total_tokens=30,
        time_to_first_token_ms=150.0,
        prompt_processing_ms=150.0,
        generation_throughput_tps=20.0,
        total_latency_seconds=1.2,
        peak_memory_mb=45.0,
        gpu_vram_mb=1200.0,
        success=True,
        hardware_info={
            "os": "Windows",
            "os_release": "11",
            "total_ram_gb": 16.0,
            "gpu_vram_used_mb": 1200.0,
        },
    )

    report = InferenceBenchmarker.format_report([r1])
    assert "# Local Inference Baseline Report" in report
    assert "test-model" in report
    assert "16.0 GB" in report
    assert "1200.0 MB" in report
    assert "20.0 t/s" in report
