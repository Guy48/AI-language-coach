"""A stand-in for the language models."""

from typing import Any

from langchain.messages import AIMessage

from coach.llm import ModelError, Models


class FakeModels(Models):
    """Gives prepared replies in order. Without any left, every request fails."""

    def __init__(self, *replies: Any):
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def chat(self, role, messages, tools) -> AIMessage:
        return self._next(messages)

    async def write(self, role, output_type, messages) -> Any:
        return output_type.model_validate(self._next(messages)), AIMessage("")

    def _next(self, messages: list) -> Any:
        self.prompts.append("\n".join(str(message.content) for message in messages))
        if not self.replies:
            raise ModelError("There is no model.")
        return self.replies.pop(0)


def use_tools(*calls: tuple[str, dict[str, Any]]) -> AIMessage:
    """A reply in which the model asks for tools."""
    tool_calls = [
        {"name": name, "args": args, "id": str(number)} for number, (name, args) in enumerate(calls)
    ]
    return AIMessage("", tool_calls=tool_calls)
