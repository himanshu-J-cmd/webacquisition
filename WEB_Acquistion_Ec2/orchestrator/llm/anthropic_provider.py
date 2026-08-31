import anthropic
from orchestrator.llm.base import LLMProvider, LLMCompletionResult, LLMTokenUsage
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str):
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

    async def complete(self, req: EnrichRequest) -> LLMCompletionResult:
        try:
            message = await self._client.messages.create(
                model=req.model,
                max_tokens=4096,
                messages=[{"role": "user", "content": f"{req.prompt}\n\n{req.content}"}],
            )
            usage = LLMTokenUsage(
                input_tokens=getattr(message.usage, "input_tokens", 0) or 0,
                output_tokens=getattr(message.usage, "output_tokens", 0) or 0,
            )
            return LLMCompletionResult(text=message.content[0].text, usage=usage)
        except anthropic.APIStatusError as exc:
            raise PlatformError(
                status_code=502,
                detail=f"anthropic error {exc.status_code}: {exc.message}",
            )
