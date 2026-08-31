from orchestrator.llm.base import LLMProvider
from orchestrator.llm.anthropic_provider import AnthropicProvider
from orchestrator.llm.openai_provider import OpenAIProvider
from orchestrator.llm.ollama_provider import OllamaProvider
from orchestrator.llm.vllm_provider import VLLMProvider
from orchestrator.llm.lmstudio_provider import LMStudioProvider
from shared.exceptions import PlatformError


def get_provider(name: str, settings) -> LLMProvider:
    match name:
        case "anthropic":
            return AnthropicProvider(api_key=settings.anthropic_api_key)
        case "openai":
            return OpenAIProvider(api_key=settings.openai_api_key)
        case "ollama":
            return OllamaProvider(base_url=settings.ollama_base_url)
        case "vllm":
            return VLLMProvider(base_url=settings.vllm_base_url)
        case "lmstudio":
            return LMStudioProvider(base_url=settings.lmstudio_base_url)
        case _:
            raise PlatformError(status_code=400, detail=f"Unknown LLM provider: {name}")
