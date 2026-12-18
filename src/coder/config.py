"""Application configuration for the coding agent."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration for the coding agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Local Coding Agent"
    debug: bool = False

    model_name: str = Field(
        "local-model",
        validation_alias=AliasChoices("model_name", "CODER_MODEL"),
    )
    model_base_url: str = Field(
        "http://127.0.0.1:1234/v1",
        validation_alias=AliasChoices("model_base_url", "CODER_BASE_URL"),
    )
    model_api_key: str = Field(
        "local",
        validation_alias=AliasChoices("model_api_key", "CODER_API_KEY"),
    )
    model_timeout: int = Field(
        120,
        validation_alias=AliasChoices("model_timeout", "CODER_TIMEOUT"),
    )

    # Keep these aligned with the inference server's configured context window.
    max_context_tokens: int = Field(
        8192,
        validation_alias=AliasChoices("max_context_tokens", "CODER_CONTEXT_TOKENS"),
    )
    reserved_generation_tokens: int = Field(
        2048,
        validation_alias=AliasChoices("reserved_generation_tokens", "CODER_RESERVED_TOKENS"),
    )
    max_generation_continuations: int = Field(
        2,
        ge=0,
        le=5,
        validation_alias=AliasChoices("max_generation_continuations", "CODER_MAX_CONTINUATIONS"),
    )
    max_agent_iterations: int = Field(
        10,
        validation_alias=AliasChoices("max_agent_iterations", "CODER_MAX_ITERATIONS"),
    )

    # Character context limits maintained for backward compatibility
    max_context_chars: int = Field(
        4500,
        validation_alias=AliasChoices("max_context_chars", "CODER_CONTEXT_BUDGET"),
    )
    max_file_bytes: int = Field(
        100_000,
        validation_alias=AliasChoices("max_file_bytes", "CODER_MAX_FILE_BYTES"),
    )
    max_file_chars: int = Field(
        800,
        validation_alias=AliasChoices("max_file_chars", "CODER_MAX_FILE_CHARS"),
    )
    max_project_files: int = Field(
        200,
        validation_alias=AliasChoices("max_project_files", "CODER_MAX_PROJECT_FILES"),
    )

    model_temperature: float = Field(
        0.2,
        validation_alias=AliasChoices("model_temperature", "CODER_TEMPERATURE"),
    )
    index_db_path: str = Field(
        ".coder/index.db",
        validation_alias=AliasChoices("index_db_path", "CODER_INDEX_PATH"),
    )
    benchmark_results_dir: str = Field(
        "benchmarks/results",
        validation_alias=AliasChoices("benchmark_results_dir", "CODER_BENCHMARK_DIR"),
    )
    enable_speculative_decoding: bool = Field(
        False,
        validation_alias=AliasChoices(
            "enable_speculative_decoding", "CODER_ENABLE_SPECULATIVE_DECODING"
        ),
    )
    max_repair_iterations: int = Field(
        3,
        validation_alias=AliasChoices("max_repair_iterations", "CODER_MAX_REPAIR_ITERATIONS"),
    )
    enable_git_checkpoints: bool = Field(
        True,
        validation_alias=AliasChoices("enable_git_checkpoints", "CODER_ENABLE_GIT_CHECKPOINTS"),
    )


settings = Settings()
