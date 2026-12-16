from collections.abc import AsyncIterator, Callable, Sequence
from typing import Literal

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from coach.config import Settings
from coach.db.models import LLMCall
from coach.db.session import SessionFactory
from coach.llm.base import (
    AssistantMessage,
    Capabilities,
    Completion,
    ErrorKind,
    LLMError,
    LLMProvider,
    LLMRequest,
    StopReason,
    StreamEvent,
    TextDelta,
    ToolCall,
    Usage,
    UserMessage,
)
from coach.llm.gateway import LLMGateway
from coach.llm.pricing import estimate_cost
from coach.llm.registry import ProviderRegistry
from coach.llm.secrets import MemorySecrets
from coach.services.model_settings import AgentRole, ModelChoice, set_choice, set_local_only

pytestmark = pytest.mark.anyio

HI = [UserMessage("Hola")]
CLAUDE = ModelChoice("anthropic", "claude-opus-5-5", "low")
LOCAL = ModelChoice("ollama", "small-model")


class Card(BaseModel):
    word: str
    gender: Literal["m", "f"]


GOOD = '{"word": "casa", "gender": "f"}'
BAD = '{"word": "casa", "gender": "feminine"}'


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


type Connect = Callable[[LLMProvider], LLMGateway]


@pytest.fixture
def connect(session_factory: SessionFactory, monkeypatch: pytest.MonkeyPatch) -> Connect:
    def build(provider: LLMProvider) -> LLMGateway:
        registry = ProviderRegistry(Settings(), MemorySecrets(anthropic="key", gemini="key"))
        monkeypatch.setattr(registry, "get", lambda _id: provider)
        return LLMGateway(registry, session_factory)

    return build


def logged_calls(sessions: SessionFactory) -> list[LLMCall]:
    with sessions() as session:
        return list(session.scalars(select(LLMCall).order_by(LLMCall.id)))


async def test_each_agent_uses_its_own_model(connect: Connect, session_factory: SessionFactory):
    with session_factory.begin() as session:
        set_choice(session, AgentRole.EVALUATION, ModelChoice("ollama", "small-model", "high"))
    provider = ScriptedProvider(["a", "b"])
    gateway = connect(provider)
    await gateway.complete(AgentRole.GENERATION, HI)
    await gateway.complete(AgentRole.EVALUATION, HI)
    assert [(r.model, r.effort) for r in provider.requests] == [
        ("gemini-3.5-flash-lite", None),
        ("small-model", "high"),
    ]


async def test_structured_reply(connect: Connect):
    provider = ScriptedProvider([GOOD])
    result = await connect(provider).generate(AgentRole.GENERATION, Card, HI, system="Be brief.")
    assert result.value == Card(word="casa", gender="f")
    assert result.attempts == 1
    assert provider.requests[0].output_type is Card
    assert provider.requests[0].system == "Be brief."


async def test_a_model_without_schema_support_gets_it_in_the_prompt(connect: Connect):
    provider = ScriptedProvider(
        [f"```json\n{GOOD}\n```"], capabilities=Capabilities(native_schema=False)
    )
    result = await connect(provider).generate(AgentRole.GENERATION, Card, HI)
    assert result.value.word == "casa"
    assert provider.requests[0].output_type is None
    assert '"gender"' in provider.requests[0].system


async def test_a_wrong_reply_is_corrected_once(connect: Connect, session_factory: SessionFactory):
    provider = ScriptedProvider([BAD, GOOD])
    result = await connect(provider).generate(AgentRole.GENERATION, Card, HI)
    assert (result.value.gender, result.attempts) == ("f", 2)
    original, wrong, correction = provider.requests[1].messages
    assert original == HI[0]
    assert isinstance(wrong, AssistantMessage) and wrong.text == BAD
    assert isinstance(correction, UserMessage) and "gender" in correction.text
    assert len(logged_calls(session_factory)) == 2


async def test_two_wrong_replies_are_an_error(connect: Connect):
    with pytest.raises(LLMError, match="gender") as caught:
        await connect(ScriptedProvider([BAD, BAD])).generate(AgentRole.GENERATION, Card, HI)
    assert caught.value.kind is ErrorKind.INVALID_OUTPUT


@pytest.mark.parametrize(
    ("stop", "kind"),
    [
        (StopReason.REFUSED, ErrorKind.REFUSED),
        (StopReason.MAX_TOKENS, ErrorKind.TRUNCATED),
    ],
)
async def test_incomplete_replies_are_never_used(
    connect: Connect, session_factory: SessionFactory, stop: StopReason, kind: ErrorKind
):
    half_written = reply_with(GOOD, stop, calls=(ToolCall("a", "coach_record_result", {}),))
    gateway = connect(ScriptedProvider([half_written, half_written]))
    with pytest.raises(LLMError) as caught:
        await gateway.generate(AgentRole.GENERATION, Card, HI)
    assert caught.value.kind is kind
    with pytest.raises(LLMError):
        await gateway.complete(AgentRole.GENERATION, HI)
    assert [call.outcome for call in logged_calls(session_factory)] == [kind.value] * 2


async def test_local_only_blocks_everything_that_leaves_the_machine(
    connect: Connect, session_factory: SessionFactory
):
    with session_factory.begin() as session:
        set_local_only(session, True)
    remote, local = ScriptedProvider(["no"]), ScriptedProvider(["yes"], local=True)

    for choice in (CLAUDE, LOCAL):  # LOCAL here is an Ollama model that runs in the cloud
        with pytest.raises(LLMError) as caught:
            await connect(remote).complete("check", HI, choice=choice)
        assert caught.value.kind is ErrorKind.BLOCKED_LOCAL_ONLY
    with pytest.raises(LLMError):
        _ = [e async for e in connect(remote).stream("check", HI, choice=CLAUDE)]
    assert remote.requests == []

    reply = await connect(local).complete("check", HI, choice=LOCAL)
    assert reply.message.text == "yes"


async def test_calls_are_logged_with_cost(connect: Connect, session_factory: SessionFactory):
    failure = LLMError(ErrorKind.RATE_LIMITED, "slow down")
    gateway = connect(ScriptedProvider(["ok", failure], local=False))
    await gateway.complete(AgentRole.LEARNING, HI, choice=CLAUDE)
    with pytest.raises(LLMError):
        await gateway.complete(AgentRole.LEARNING, HI, choice=CLAUDE)
    await connect(ScriptedProvider(["ok"], local=True)).complete("check", HI, choice=LOCAL)

    paid, failed, local = logged_calls(session_factory)
    assert (paid.agent, paid.outcome, paid.input_tokens) == ("learning", "ok", 1000)
    assert paid.cost_usd == pytest.approx(0.006)
    assert (failed.outcome, failed.cost_usd) == ("rate_limited", None)
    assert local.cost_usd == 0


async def test_streaming_passes_text_through_and_logs(
    connect: Connect, session_factory: SessionFactory
):
    gateway = connect(ScriptedProvider(["uno dos", "uno dos"]))
    events = [event async for event in gateway.stream(AgentRole.GENERATION, HI)]
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["uno", "dos"]

    stopped_early = gateway.stream(AgentRole.GENERATION, HI)
    await anext(stopped_early)
    await stopped_early.aclose()  # pyright: ignore[reportAttributeAccessIssue]
    assert [call.outcome for call in logged_calls(session_factory)] == ["ok", "cancelled"]


def test_cost_counts_cached_tokens_separately():
    usage = Usage(1_000_000, 100_000, cache_read_tokens=500_000, cache_write_tokens=100_000)
    cost = estimate_cost("claude-opus-5-5", usage, local=False)
    assert cost == pytest.approx(0.4 * 4 + 0.1 * 5 + 0.5 * 0.20 + 0.1 * 20)
    assert estimate_cost("some-new-model", usage, local=False) is None
