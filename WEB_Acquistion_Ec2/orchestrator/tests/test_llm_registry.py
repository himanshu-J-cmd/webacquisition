import pytest
from unittest.mock import MagicMock
from orchestrator.llm.registry import get_provider
from orchestrator.llm.anthropic_provider import AnthropicProvider
from orchestrator.llm.openai_provider import OpenAIProvider
from orchestrator.llm.ollama_provider import OllamaProvider
from shared.exceptions import PlatformError


def make_settings(**kwargs):
    s = MagicMock()
    s.anthropic_api_key = kwargs.get("anthropic_api_key", "test")
    s.openai_api_key = kwargs.get("openai_api_key", "test")
    s.ollama_base_url = kwargs.get("ollama_base_url", "http://ollama:11434")
    s.vllm_base_url = kwargs.get("vllm_base_url", "http://vllm:8000")
    s.lmstudio_base_url = kwargs.get("lmstudio_base_url", "http://host.docker.internal:1234")
    return s


def test_get_anthropic_provider():
    p = get_provider("anthropic", make_settings())
    assert isinstance(p, AnthropicProvider)


def test_get_openai_provider():
    p = get_provider("openai", make_settings())
    assert isinstance(p, OpenAIProvider)


def test_get_ollama_provider():
    p = get_provider("ollama", make_settings())
    assert isinstance(p, OllamaProvider)


def test_unknown_provider_raises():
    with pytest.raises(PlatformError) as exc_info:
        get_provider("unknown-llm", make_settings())
    assert exc_info.value.status_code == 400
