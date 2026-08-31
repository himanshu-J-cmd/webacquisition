from abc import ABC, abstractmethod
from pydantic import BaseModel, Field
from shared.types import EnrichRequest, EnrichResponse


class LLMTokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class LLMCompletionResult(BaseModel):
    text: str
    usage: LLMTokenUsage = Field(default_factory=LLMTokenUsage)


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, req: EnrichRequest) -> LLMCompletionResult: ...

    def build_response(self, req: EnrichRequest, result: LLMCompletionResult) -> EnrichResponse:
        return EnrichResponse(
            result=result.text,
            provider=req.provider,
            model=req.model,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            total_tokens=result.usage.total_tokens,
        )
