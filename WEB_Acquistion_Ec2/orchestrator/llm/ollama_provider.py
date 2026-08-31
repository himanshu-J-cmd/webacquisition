import httpx
from orchestrator.llm.base import LLMProvider, LLMCompletionResult, LLMTokenUsage
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str = "http://ollama:11434"):
        self._base_url = base_url.rstrip("/")

    async def complete(self, req: EnrichRequest) -> LLMCompletionResult:
        payload = {
            "model": req.model,
            "prompt": f"{req.prompt}\n\n{req.content}",
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                resp = await client.post(f"{self._base_url}/api/generate", json=payload)
                resp.raise_for_status()
                data = resp.json()
                usage = LLMTokenUsage(
                    input_tokens=int(data.get("prompt_eval_count") or 0),
                    output_tokens=int(data.get("eval_count") or 0),
                )
                return LLMCompletionResult(text=data.get("response", ""), usage=usage)
        except Exception as exc:
            raise PlatformError(status_code=502, detail=f"ollama error: {exc}")
