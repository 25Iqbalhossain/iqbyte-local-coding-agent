"""Tests for local model inference client, parameters, and error handling."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from openai import APIConnectionError

from coder.agent.budget import ContextBudgetManager, estimate_messages_tokens
from coder.config import settings
from coder.exceptions import InferenceError
from coder.inference.local_model import LocalModel


def test_local_model_init():
    """Verify LocalModel initialization options."""
    mock_client = MagicMock()
    model = LocalModel(client=mock_client, timeout=60.0)
    assert model.timeout == 60.0
    assert model.client is mock_client


def test_parameter_validation():
    """Verify temperature and max_tokens parameter validation."""
    model = LocalModel(client=MagicMock())

    with pytest.raises(ValueError):
        model.generate("")

    with pytest.raises(ValueError):
        model.generate("test", temperature=-0.5)

    with pytest.raises(ValueError):
        model.generate("test", temperature=2.5)

    with pytest.raises(ValueError):
        model.generate("test", max_tokens=0)

    with pytest.raises(TypeError):
        model.generate("test", max_tokens="100")


def test_generate_chat_success():
    """Verify successful chat generation with mocked OpenAI client."""
    mock_client = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = "Mock response from local model"
    mock_response = MagicMock(choices=[mock_choice])
    mock_client.chat.completions.create.return_value = mock_response

    model = LocalModel(client=mock_client)
    res = model.generate("Hello")
    assert res == "Mock response from local model"


def test_generate_chat_continues_when_server_reports_output_limit():
    mock_client = MagicMock()
    first_choice = MagicMock()
    first_choice.message.content = "First part"
    first_choice.finish_reason = "length"
    second_choice = MagicMock()
    second_choice.message.content = " continues here."
    second_choice.finish_reason = "stop"
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[first_choice]),
        MagicMock(choices=[second_choice]),
    ]

    result = LocalModel(client=mock_client).generate_chat(
        [{"role": "user", "content": "Give a detailed answer."}]
    )

    assert result == "First part continues here."
    assert mock_client.chat.completions.create.call_count == 2
    first_request = mock_client.chat.completions.create.call_args_list[0].kwargs
    second_request = mock_client.chat.completions.create.call_args_list[1].kwargs
    assert first_request["max_tokens"] == settings.reserved_generation_tokens
    assert "Continue from the exact point" in second_request["messages"][-1]["content"]


def test_empty_response_raises_inference_error():
    """Verify that an empty response or missing choices raises InferenceError."""
    mock_client = MagicMock()
    mock_response = MagicMock(choices=[])
    mock_client.chat.completions.create.return_value = mock_response

    model = LocalModel(client=mock_client)
    with pytest.raises(InferenceError, match="no response choices"):
        model.generate("test")

    # Empty content string
    mock_choice = MagicMock()
    mock_choice.message.content = "   "
    mock_response2 = MagicMock(choices=[mock_choice])
    mock_client.chat.completions.create.return_value = mock_response2

    with pytest.raises(InferenceError, match="empty response"):
        model.generate("test")


def test_openai_connection_error_raises_inference_error():
    """Verify that OpenAIError is translated into InferenceError."""
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = APIConnectionError(request=MagicMock())

    model = LocalModel(client=mock_client)
    with pytest.raises(InferenceError, match="Model request failed"):
        model.generate("test")


def test_stream_success():
    """Verify streaming yields delta pieces."""
    mock_client = MagicMock()
    chunk1 = MagicMock()
    chunk1.choices = [MagicMock(delta=MagicMock(content="Hello "))]
    chunk2 = MagicMock()
    chunk2.choices = [MagicMock(delta=MagicMock(content="world!"))]
    mock_client.chat.completions.create.return_value = [chunk1, chunk2]

    model = LocalModel(client=mock_client)
    chunks = list(model.stream([{"role": "user", "content": "hi"}]))
    assert chunks == ["Hello ", "world!"]


def test_stream_continues_when_server_reports_output_limit():
    mock_client = MagicMock()
    first_content = MagicMock(delta=MagicMock(content="First part"), finish_reason=None)
    first_end = MagicMock(delta=MagicMock(content=None), finish_reason="length")
    second_content = MagicMock(delta=MagicMock(content=" continues here."), finish_reason=None)
    second_end = MagicMock(delta=MagicMock(content=None), finish_reason="stop")
    mock_client.chat.completions.create.side_effect = [
        [MagicMock(choices=[first_content]), MagicMock(choices=[first_end])],
        [MagicMock(choices=[second_content]), MagicMock(choices=[second_end])],
    ]

    model = LocalModel(client=mock_client)
    result = "".join(model.stream([{"role": "user", "content": "Give a detailed answer."}]))

    assert result == "First part continues here."
    assert mock_client.chat.completions.create.call_count == 2
    second_request = mock_client.chat.completions.create.call_args_list[1].kwargs
    assert second_request["max_tokens"] == settings.reserved_generation_tokens
    assert "Continue from the exact point" in second_request["messages"][-1]["content"]


def test_context_manager():
    """Verify LocalModel can be used as a context manager."""
    mock_client = MagicMock()
    with LocalModel(client=mock_client) as model:
        assert model is not None
    mock_client.close.assert_called_once()


def test_context_length_exceeded_error_detection():
    """Verify llama.cpp context window exceeded error raises ContextLengthExceededError."""
    from openai import OpenAIError

    from coder.exceptions import ContextLengthExceededError

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = OpenAIError(
        "request (2061 tokens) exceeds the available context size (2048 tokens)"
    )

    model = LocalModel(client=mock_client)
    with pytest.raises(ContextLengthExceededError, match="context length exceeded"):
        model.generate("test prompt")

    with pytest.raises(ContextLengthExceededError, match="context length exceeded"):
        list(model.stream([{"role": "user", "content": "test prompt"}]))


def test_model_requests_are_fitted_before_sending():
    """The inference boundary enforces the prompt cap for every caller."""
    mock_client = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = "response"
    mock_client.chat.completions.create.return_value = MagicMock(choices=[mock_choice])
    model = LocalModel(client=mock_client)
    messages = [
        {"role": "system", "content": "Follow the system instructions."},
        {"role": "user", "content": "Earlier " + "x" * 9000},
        {"role": "assistant", "content": "Answer " + "y" * 9000},
        {"role": "user", "content": "Latest task " + "z" * 9000},
    ]

    model.generate_chat(messages)
    sent_messages = mock_client.chat.completions.create.call_args.kwargs["messages"]
    assert estimate_messages_tokens(sent_messages) <= ContextBudgetManager().max_prompt_tokens

    mock_client.chat.completions.create.return_value = []
    list(model.stream(messages))
    sent_messages = mock_client.chat.completions.create.call_args.kwargs["messages"]
    assert estimate_messages_tokens(sent_messages) <= ContextBudgetManager().max_prompt_tokens


def test_generate_chat_truncates_repeated_ngrams():
    repeated = "one two three four five six seven eight nine ten "
    suffix = "The rest of the answer is preserved."
    mock_client = MagicMock()
    choice = MagicMock()
    choice.message.content = repeated * 4 + suffix
    mock_client.chat.completions.create.return_value = MagicMock(choices=[choice])

    result = LocalModel(client=mock_client).generate_chat([{"role": "user", "content": "repeat"}])
    assert result == (repeated + suffix).strip()


def test_stream_truncates_repeated_ngrams_and_preserves_normal_text():
    repeated = "one two three four five six seven eight nine ten "
    suffix = "The rest of the answer is preserved."
    mock_client = MagicMock()
    chunks = []
    for content in (repeated, repeated, repeated, repeated, suffix):
        chunk = MagicMock()
        chunk.choices = [MagicMock(delta=MagicMock(content=content))]
        chunks.append(chunk)
    mock_client.chat.completions.create.return_value = chunks
    result = "".join(
        LocalModel(client=mock_client).stream([{"role": "user", "content": "repeat"}])
    ).strip()
    assert result == (repeated + suffix).strip()

    normal_client = MagicMock()
    normal_chunks = []
    for content in ("alpha beta gamma ", "delta epsilon zeta"):
        chunk = MagicMock()
        chunk.choices = [MagicMock(delta=MagicMock(content=content))]
        normal_chunks.append(chunk)
    normal_client.chat.completions.create.return_value = normal_chunks
    assert (
        "".join(LocalModel(client=normal_client).stream([{"role": "user", "content": "normal"}]))
        == "alpha beta gamma delta epsilon zeta"
    )
