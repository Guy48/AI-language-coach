"""A stand-in for a language model that gives prepared replies and remembers what it was asked."""

from collections.abc import AsyncIterator, Sequence

from coach.llm.base import (
    AssistantMessage,
    Capabilities,
    Completion,
    LLMError,
    LLMRequest,
    StopReason,
    StreamEvent,
    TextDelta,
    Usage,
)


class ScriptedProvider:
    def __init__(
        self,
        replies: Sequence[str | Completion | LLMError],
        *,
        capabilities: Capabilities | None = None,
        local: bool = False,
    ):
        self.id = "scripted"
        self.replies = list(replies)
        self.requests: list[LLMRequest] = []
        self._capabilities = capabilities or Capabilities()
        self._local = local

    async def capabilities(self, model: str) -> Capabilities:
        return self._capabilities

    async def runs_locally(self, model: str) -> bool:
        return self._local

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, LLMError):
            raise reply
        if isinstance(reply, str):
            return reply_with(reply, model=request.model)
        return reply

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        completion = await self.complete(request)
        for word in completion.message.text.split():
            yield TextDelta(word)
        yield completion

    async def list_models(self) -> list[str]:
        return []

    async def close(self) -> None:
        pass


def reply_with(
    text: str, stop: StopReason = StopReason.DONE, model: str = "claude-opus-5-5", calls=()
) -> Completion:
    return Completion(AssistantMessage(text, calls), stop, model, Usage(1000, 100))
