"""The single way agents reach a model.

It picks the model set for the agent, enforces the "local only" switch, checks structured
replies and records every call.
"""

import json
import re
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace

from pydantic import BaseModel, ValidationError

from coach.db.models import LLMCall
from coach.db.session import SessionFactory
from coach.llm.base import (
    Completion,
    ErrorKind,
    LLMError,
    LLMProvider,
    LLMRequest,
    Message,
    StopReason,
    StreamEvent,
    ToolSpec,
    UserMessage,
)
from coach.llm.pricing import estimate_cost
from coach.llm.registry import ProviderRegistry
from coach.services.model_settings import AgentRole, ModelChoice, get_choice, is_local_only

STRUCTURED_ATTEMPTS = 2


@dataclass(frozen=True)
class Structured[T: BaseModel]:
    value: T
    completion: Completion
    attempts: int


@dataclass(frozen=True)
class _Target:
    """Where a call goes."""

    agent: str
    choice: ModelChoice
    provider: LLMProvider
    local: bool


class LLMGateway:
    def __init__(self, registry: ProviderRegistry, sessions: SessionFactory):
        self._registry = registry
        self._sessions = sessions

    async def supports_tools(self, agent: AgentRole) -> bool:
        target = await self._resolve(agent, None)
        return (await target.provider.capabilities(target.choice.model)).tools

    async def complete(
        self,
        agent: AgentRole | str,
        messages: Sequence[Message],
        *,
        system: str = "",
        tools: Sequence[ToolSpec] = (),
        choice: ModelChoice | None = None,
    ) -> Completion:
        """Get a free-text reply or tool calls."""
        target = await self._resolve(agent, choice)
        request = LLMRequest(
            target.choice.model, messages, system, tools, effort=target.choice.effort
        )
        completion = await self._call(target, request)
        _raise_if_unusable(completion)
        return completion

    async def generate[T: BaseModel](
        self,
        agent: AgentRole | str,
        output_type: type[T],
        messages: Sequence[Message],
        *,
        system: str = "",
        choice: ModelChoice | None = None,
    ) -> Structured[T]:
        """Get a reply that matches `output_type`, letting the model correct itself once."""
        target = await self._resolve(agent, choice)
        capabilities = await target.provider.capabilities(target.choice.model)
        if capabilities.schema_in_prompt or not capabilities.native_schema:
            schema = json.dumps(output_type.model_json_schema(), ensure_ascii=False)
            system = f"{system}\n\nReply with only a JSON object matching this schema:\n{schema}"
        request = LLMRequest(
            target.choice.model,
            list(messages),
            system.strip(),
            output_type=output_type if capabilities.native_schema else None,
            effort=target.choice.effort,
        )
        problem = ""
        for attempt in range(1, STRUCTURED_ATTEMPTS + 1):
            completion = await self._call(target, request)
            _raise_if_unusable(completion)
            try:
                value = output_type.model_validate_json(_extract_json(completion.message.text))
            except ValidationError as error:
                problem = _describe(error)
                correction = (
                    f"That reply doesn't match the schema. Send it again, fixing:\n{problem}"
                )
                request = replace(
                    request,
                    messages=[*request.messages, completion.message, UserMessage(correction)],
                )
            else:
                return Structured(value, completion, attempt)
        raise LLMError(
            ErrorKind.INVALID_OUTPUT,
            f"{target.choice.model} sent a reply in the wrong format: {problem}",
        )

    async def stream(
        self,
        agent: AgentRole | str,
        messages: Sequence[Message],
        *,
        system: str = "",
        choice: ModelChoice | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Yield a free-text reply as it's written, ending with the full `Completion`."""
        target = await self._resolve(agent, choice)
        request = LLMRequest(target.choice.model, messages, system, effort=target.choice.effort)
        started = time.perf_counter()
        completion: Completion | None = None
        outcome = "cancelled"  # unless the stream reaches its end
        try:
            async for event in target.provider.stream(request):
                if isinstance(event, Completion):
                    completion, outcome = event, _outcome(event)
                    _raise_if_unusable(event)
                yield event
        except LLMError as error:
            outcome = error.kind.value
            raise
        finally:
            self._record(target, started, outcome, completion)

    async def _resolve(self, agent: AgentRole | str, choice: ModelChoice | None) -> _Target:
        with self._sessions() as session:
            choice = choice or get_choice(session, AgentRole(agent))
            local_only = is_local_only(session)
        blocked = LLMError(
            ErrorKind.BLOCKED_LOCAL_ONLY,
            f"Local only is on, and {choice.model} isn't a model installed on this computer.",
        )
        cloud = self._registry.info(choice.provider).cloud
        if local_only and cloud:
            raise blocked
        provider = self._registry.get(choice.provider)
        local = not cloud and await provider.runs_locally(choice.model)
        if local_only and not local:
            raise blocked
        return _Target(str(agent), choice, provider, local)

    async def _call(self, target: _Target, request: LLMRequest) -> Completion:
        started = time.perf_counter()
        outcome, completion = "cancelled", None
        try:
            completion = await target.provider.complete(request)
            outcome = _outcome(completion)
            return completion
        except LLMError as error:
            outcome = error.kind.value
            raise
        finally:
            self._record(target, started, outcome, completion)

    def _record(
        self, target: _Target, started: float, outcome: str, completion: Completion | None
    ) -> None:
        call = LLMCall(
            agent=target.agent,
            provider=target.choice.provider,
            model=target.choice.model,
            outcome=outcome,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        if completion:
            call.served_model = completion.model
            call.input_tokens = completion.usage.input_tokens
            call.output_tokens = completion.usage.output_tokens
            call.cost_usd = estimate_cost(completion.model, completion.usage, local=target.local)
        with self._sessions.begin() as session:
            session.add(call)


def _outcome(completion: Completion) -> str:
    match completion.stop_reason:
        case StopReason.REFUSED:
            return ErrorKind.REFUSED.value
        case StopReason.MAX_TOKENS:
            return ErrorKind.TRUNCATED.value
        case _:
            return "ok"


def _raise_if_unusable(completion: Completion) -> None:
    """Stop before anyone uses half an answer or runs a half-written tool call."""
    if completion.stop_reason is StopReason.REFUSED:
        raise LLMError(ErrorKind.REFUSED, f"{completion.model} declined to answer.")
    if completion.stop_reason is StopReason.MAX_TOKENS:
        raise LLMError(ErrorKind.TRUNCATED, f"{completion.model} ran out of room to answer.")


def _extract_json(text: str) -> str:
    """Remove the code fence some models put around JSON."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL)
    return fenced[1] if fenced else text


def _describe(error: ValidationError) -> str:
    return "\n".join(
        f"- {'.'.join(map(str, item['loc'])) or 'reply'}: {item['msg']}"
        for item in error.errors(include_url=False, include_input=False)
    )
