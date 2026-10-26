"""Inference module for local LLM communication."""

from __future__ import annotations

from coder.inference.base import BaseInferenceModel, ChatMessage
from coder.inference.local_model import LocalModel
from coder.inference.model_router import ModelRouter

__all__ = [
    "BaseInferenceModel",
    "ChatMessage",
    "LocalModel",
    "ModelRouter",
]
