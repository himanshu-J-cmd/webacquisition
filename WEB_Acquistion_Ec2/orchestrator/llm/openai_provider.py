from openai import AsyncOpenAI
from orchestrator.llm.base import LLMProvider, LLMCompletionResult, LLMTokenUsage
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


def _usage_from_openai(resp) -> LLMTokenUsage:
    usage = getattr(resp, "usage", None)
    if not usage:
        return LLMTokenUsage()
    return LLMTokenUsage(
        input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(usage, "completion_tokens", 0) or 0,
    )


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str | None = None):
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def complete(self, req: EnrichRequest) -> LLMCompletionResult:
        try:
            resp = await self._client.chat.completions.create(
                model=req.model,
                messages=[
                    {"role": "user", "content": f"{req.prompt}\n\n{req.content}"},
                ],
            )
            text = resp.choices[0].message.content or ""
            return LLMCompletionResult(text=text, usage=_usage_from_openai(resp))
        except Exception as exc:
            raise PlatformError(status_code=502, detail=f"openai error: {exc}")
