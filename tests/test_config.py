"""Tests for application settings and configuration."""

from __future__ import annotations

import os
from unittest.mock import patch

from coder.config import Settings, settings


def test_default_settings():
    """Verify default configuration attributes."""
    assert settings.app_name == "Local Coding Agent"
    assert settings.model_name == "local-model"
    assert settings.model_base_url.startswith("http")
    assert settings.model_timeout == 120
    assert settings.max_context_chars > 0
    assert settings.max_file_bytes > 0
    assert settings.max_project_files > 0

    defaults = Settings(_env_file=None)
    assert defaults.max_context_tokens == 8192
    assert defaults.reserved_generation_tokens == 2048
    assert defaults.max_generation_continuations == 2


def test_settings_with_env_aliases():
    """Verify settings resolve environment variable aliases."""
    env_vars = {
        "CODER_MODEL": "custom-qwen",
        "CODER_BASE_URL": "http://127.0.0.1:8080/v1",
        "CODER_API_KEY": "test-key",
        "CODER_CONTEXT_BUDGET": "3000",
        "CODER_MAX_CONTINUATIONS": "4",
    }
    with patch.dict(os.environ, env_vars, clear=False):
        custom = Settings()
        assert custom.model_name == "custom-qwen"
        assert custom.model_base_url == "http://127.0.0.1:8080/v1"
        assert custom.model_api_key == "test-key"
        assert custom.max_context_chars == 3000
        assert custom.max_generation_continuations == 4
