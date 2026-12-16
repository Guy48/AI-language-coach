"""The provider-independent interface. Nothing outside `adapters/` imports a provider's SDK."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel

type Effort = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class UserMessage:
    text: str


@dataclass(frozen=True)
class NativeTurn:
    """A model's turn exactly as its provider sent it.

    Some providers attach signed reasoning that must be sent back unchanged in a tool loop,
    so the turn is replayed as-is to the provider that wrote it.
    """

    provider: str
    payload: Any


@dataclass(frozen=True)
class AssistantMessage:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    native: NativeTurn | None = None


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False


type Message = UserMessage | AssistantMessage | ToolResult


@dataclass(frozen=True)
class LLMRequest:
    model: str
    messages: Sequence[Message]
    system: str = ""
    tools: Sequence[ToolSpec] = ()
    # The reply must be JSON matching this model.
    output_type: type[BaseModel] | None = None
    # Includes any reasoning the model does before it answers.
    max_tokens: int = 16_000
    # None leaves the provider's own default.
    effort: Effort | None = None


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    # Parts of `input_tokens` that are billed at a different rate.
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class StopReason(StrEnum):
    DONE = "done"
    TOOL_CALLS = "tool_calls"
    MAX_TOKENS = "max_tokens"
    REFUSED = "refused"


@dataclass(frozen=True)
class Completion:
    message: AssistantMessage
    stop_reason: StopReason
    # The model that answered, which can differ from the one requested.
    model: str
    usage: Usage = field(default_factory=Usage)


@dataclass(frozen=True)
class TextDelta:
    text: str


type StreamEvent = TextDelta | Completion


@dataclass(frozen=True)
class Capabilities:
    tools: bool = True
    # The provider itself constrains replies to `output_type`.
    native_schema: bool = True
    # The model does better when the schema is also described in the prompt.
    schema_in_prompt: bool = False


class ErrorKind(StrEnum):
    NOT_CONFIGURED = "not_configured"
    BLOCKED_LOCAL_ONLY = "blocked_local_only"
    AUTHENTICATION = "authentication"
    RATE_LIMITED = "rate_limited"
    UNREACHABLE = "unreachable"
    MODEL_NOT_FOUND = "model_not_found"
    BAD_REQUEST = "bad_request"
    PROVIDER_ERROR = "provider_error"
    REFUSED = "refused"
    TRUNCATED = "truncated"
    INVALID_OUTPUT = "invalid_output"


class LLMError(Exception):
    """Any failure to get a usable reply. The message is safe to show to the user."""

    def __init__(self, kind: ErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


class LLMProvider(Protocol):
    """One connection to one provider. Failures raise `LLMError`."""

    id: str

    async def capabilities(self, model: str) -> Capabilities: ...

    async def runs_locally(self, model: str) -> bool:
        """Whether learner data stays on this machine. Must answer False when unsure."""
        ...

    async def complete(self, request: LLMRequest) -> Completion: ...

    def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        """Yield text as it arrives, then the full `Completion`. Plain text replies only."""
        ...

    async def list_models(self) -> list[str]: ...

    async def close(self) -> None: ...


def kind_for_status(status: int) -> ErrorKind:
    """The usual meaning of an HTTP error status, shared by all providers."""
    match status:
        case 401 | 403:
            return ErrorKind.AUTHENTICATION
        case 404:
            return ErrorKind.MODEL_NOT_FOUND
        case 429:
            return ErrorKind.RATE_LIMITED
        case _ if 400 <= status < 500:
            return ErrorKind.BAD_REQUEST
        case _:
            return ErrorKind.PROVIDER_ERROR


def is_this_machine(url: str) -> bool:
    return urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"}
