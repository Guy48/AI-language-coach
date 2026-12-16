"""One agent at work: its own model, its own MCP tools, and a record of every step."""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from mcp import Client
from mcp.types import TextContent
from pydantic import BaseModel

from coach.agents.trace import Action, Trace
from coach.context import AppContext
from coach.llm.base import Completion, LLMError, Message, ToolResult, ToolSpec, UserMessage
from coach.llm.gateway import LLMGateway
from coach.mcp_server.server import AGENT_TOOLS, create_server
from coach.services.model_settings import AgentRole

# Enough to look something up and follow it up, without letting a confused model go on forever.
MAX_ROUNDS = 2
MAX_CALLS_PER_ROUND = 4

# The tools that were used, with the data each returned.
type Found = list[tuple[str, Any]]


class ToolFailed(Exception):
    """A tool that code relies on returned an error."""


class Agent:
    def __init__(self, role: AgentRole, gateway: LLMGateway, client: Client, trace: Trace):
        self.role = role
        self._gateway = gateway
        self._client = client
        self._trace = trace

    async def call(self, tool: str, **arguments: Any) -> Any:
        """Use a tool because code decided to. Returns its data."""
        data, text, failed = await self._run(tool, arguments)
        if failed:
            raise ToolFailed(text)
        return data

    async def explore(self, system: str, prompt: str, enough: Callable[[Found], bool]) -> Found:
        """Let the model choose which tools to use, until it stops or has found enough.

        Returns (tool, data) for each call that worked. What was found is kept even if the model
        fails later on.
        """
        tools = [
            ToolSpec(tool.name, tool.description or "", tool.input_schema)
            for tool in (await self._client.list_tools()).tools
        ]
        messages: list[Message] = [UserMessage(prompt)]
        found: Found = []
        for _ in range(MAX_ROUNDS):
            with self._trace.timed(self.role, Action.MODEL, "Choosing what to look up") as step:
                try:
                    completion = await self._gateway.complete(
                        self.role, messages, system=system, tools=tools
                    )
                except LLMError as error:
                    step.detail["error"] = str(error)
                    break
                step.detail = _usage(completion)
            calls = completion.message.tool_calls
            if not calls:
                break
            messages.append(completion.message)
            for number, call in enumerate(calls):
                if number < MAX_CALLS_PER_ROUND:
                    data, text, failed = await self._run(call.name, call.arguments)
                else:
                    data, text, failed = None, "Too many calls at once. Ask for less.", True
                messages.append(ToolResult(call.id, call.name, text, is_error=failed))
                if not failed:
                    found.append((call.name, data))
            if enough(found):
                break
        return found

    async def write[T: BaseModel](
        self, output_type: type[T], system: str, prompt: str, *, doing: str
    ) -> T:
        """Get a structured answer from the model."""
        with self._trace.timed(self.role, Action.MODEL, doing) as step:
            result = await self._gateway.generate(
                self.role, output_type, [UserMessage(prompt)], system=system
            )
            step.detail = _usage(result.completion)
        return result.value

    async def _run(self, tool: str, arguments: dict[str, Any]) -> tuple[Any, str, bool]:
        """Returns the tool's data, the text a model reads, and whether it failed."""
        with self._trace.timed(self.role, Action.TOOL, tool, arguments=arguments) as step:
            result = await self._client.call_tool(tool, arguments)
            data = result.structured_content
            if isinstance(data, dict) and set(data) == {"result"}:
                data = data["result"]
            if result.is_error:
                text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
                step.detail["error"] = text
            else:
                text = json.dumps(data, ensure_ascii=False)
                if isinstance(data, list):
                    step.detail["found"] = len(data)
        return data, text, bool(result.is_error)


@asynccontextmanager
async def open_agent(
    context: AppContext, role: AgentRole, learner_id: int, trace: Trace
) -> AsyncIterator[Agent]:
    """Start an agent with an MCP server that only has the tools its job needs."""
    server = create_server(context, learner_id, AGENT_TOOLS[role])
    async with Client(server) as client:
        yield Agent(role, context.gateway, client, trace)


def _usage(completion: Completion) -> dict[str, Any]:
    return {
        "model": completion.model,
        "input_tokens": completion.usage.input_tokens,
        "output_tokens": completion.usage.output_tokens,
    }
