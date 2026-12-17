"""One agent: its own model, its own MCP tools, and a record of every step."""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from langchain.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from mcp import Client
from mcp.types import TextContent
from pydantic import BaseModel

from coach.agents.trace import Action, Trace
from coach.context import AppContext
from coach.llm import ModelError, Models
from coach.mcp_server.server import AGENT_TOOLS, AgentRole, create_server

# Stops a confused model from using tools forever.
MAX_ROUNDS = 3


class Agent:
    def __init__(self, role: AgentRole, models: Models, client: Client, trace: Trace):
        self.role = role
        self._models = models
        self._client = client
        self._trace = trace

    async def call(self, tool: str, **arguments: Any) -> Any:
        """Use a tool because code decided to."""
        data, error = await self._use(tool, arguments)
        if error:
            raise RuntimeError(error)
        return data

    async def explore(
        self, system: str, prompt: str, is_enough: Callable[[list[tuple[str, Any]]], bool]
    ) -> list[tuple[str, Any]]:
        """Let the model use its tools until it stops, or until code sees that it has enough.

        Returns the name and result of every call that worked. If the model fails, what it
        found until then is still returned.
        """
        tools = [
            {"name": tool.name, "description": tool.description, "parameters": tool.input_schema}
            for tool in (await self._client.list_tools()).tools
        ]
        messages: list[AnyMessage] = [SystemMessage(system), HumanMessage(prompt)]
        found = []
        for _ in range(MAX_ROUNDS):
            with self._trace.timed(self.role, Action.MODEL, "Choosing what to look up") as step:
                try:
                    reply = await self._models.chat(messages, tools)
                except ModelError as error:
                    step.detail["error"] = str(error)
                    break
                step.detail = _usage(reply)
            if not reply.tool_calls:
                break
            messages.append(reply)
            for call in reply.tool_calls:
                data, error = await self._use(call["name"], call["args"])
                content = error or json.dumps(data, ensure_ascii=False)
                messages.append(ToolMessage(content, tool_call_id=call["id"]))
                if not error:
                    found.append((call["name"], data))
            if is_enough(found):
                break
        return found

    async def write[T: BaseModel](
        self, output_type: type[T], system: str, prompt: str, *, doing: str
    ) -> T:
        """Get a structured answer from the model."""
        with self._trace.timed(self.role, Action.MODEL, doing) as step:
            value, reply = await self._models.write(
                output_type, [SystemMessage(system), HumanMessage(prompt)]
            )
            step.detail = _usage(reply)
        return value

    async def _use(self, tool: str, arguments: dict[str, Any]) -> tuple[Any, str]:
        """Returns the tool's data, and what went wrong if it failed."""
        with self._trace.timed(self.role, Action.TOOL, tool, arguments=arguments) as step:
            result = await self._client.call_tool(tool, arguments)
            if result.is_error:
                error = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
                step.detail["error"] = error
                return None, error
            data = result.structured_content or {}
            # MCP wraps lists, because structured content has to be an object.
            return data.get("result", data), ""


@asynccontextmanager
async def open_agent(
    context: AppContext, role: AgentRole, learner_id: int, trace: Trace
) -> AsyncIterator[Agent]:
    """Start an agent with an MCP server that only has the tools it needs."""
    server = create_server(context, learner_id, AGENT_TOOLS[role])
    async with Client(server) as client:
        yield Agent(role, context.models, client, trace)


def _usage(reply: AIMessage) -> dict[str, Any]:
    usage = reply.usage_metadata or {}
    return {
        "model": reply.response_metadata.get("model_name", ""),
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
