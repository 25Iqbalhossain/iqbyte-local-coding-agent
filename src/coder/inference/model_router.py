"""Model routing and provider resolution for local inference."""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Any

from coder.config import settings
from coder.inference.base import BaseInferenceModel
from coder.inference.local_model import LocalModel


class ModelRouter:
    """Route and instantiate inference model backends."""

    def __init__(self, default_model: str | None = None) -> None:
        self.default_model = default_model or settings.model_name

    def get_model(
        self,
        model_name: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
    ) -> BaseInferenceModel:
        """Resolve and instantiate an inference model client."""
        _chosen_name = model_name or self.default_model
        # Local llama.cpp OpenAI-compatible server
        return LocalModel(timeout=timeout)

    @staticmethod
    def probe_server(
        base_url: str | None = None,
        *,
        timeout: float = 3.0,
    ) -> bool:
        """Check whether the local inference server endpoint is reachable."""
        url = (base_url or settings.model_base_url).rstrip("/")
        models_endpoint = f"{url}/models"
        try:
            req = urllib.request.Request(
                models_endpoint,
                headers={"User-Agent": "coder-healthcheck"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status in (200, 204)
        except (urllib.error.URLError, TimeoutError, OSError):
            # Also try base health if /models isn't found
            try:
                with urllib.request.urlopen(url, timeout=timeout) as resp:
                    return resp.status in (200, 204, 404)
            except (urllib.error.URLError, TimeoutError, OSError):
                return False

    def list_available_configurations(self) -> list[dict[str, Any]]:
        """Return predefined model configurations for 3B and 7B benchmarking."""
        return [
            {
                "id": "qwen2.5-coder-3b",
                "name": "Qwen2.5-Coder-3B-Instruct",
                "quantization": "Q4_K_M",
                "base_url": settings.model_base_url,
                "context_window": 2048,
                "recommended_vram_gb": 4,
                "active": settings.model_name == "local-model"
                or "3b" in settings.model_name.lower(),
            },
            {
                "id": "qwen2.5-coder-7b",
                "name": "Qwen2.5-Coder-7B-Instruct",
                "quantization": "Q4_K_M",
                "base_url": settings.model_base_url,
                "context_window": 4096,
                "recommended_vram_gb": 8,
                "active": "7b" in settings.model_name.lower(),
            },
        ]
