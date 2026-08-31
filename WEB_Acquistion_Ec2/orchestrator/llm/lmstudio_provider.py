from openai import AsyncOpenAI
from orchestrator.llm.base import LLMProvider, LLMCompletionResult
from orchestrator.llm.openai_provider import _usage_from_openai
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


class LMStudioProvider(LLMProvider):
    """LM Studio exposes an OpenAI-compatible local API."""

    def __init__(self, base_url: str = "http://host.docker.internal:1234/v1"):
        self._client = AsyncOpenAI(api_key="lm-studio", base_url=base_url)

    async def complete(self, req: EnrichRequest) -> LLMCompletionResult:
        try:
            resp = await self._client.chat.completions.create(
                model=req.model,
                messages=[{"role": "user", "content": f"{req.prompt}\n\n{req.content}"}],
            )
            text = resp.choices[0].message.content or ""
            return LLMCompletionResult(text=text, usage=_usage_from_openai(resp))
        except Exception as exc:
            raise PlatformError(status_code=502, detail=f"lmstudio error: {exc}")
