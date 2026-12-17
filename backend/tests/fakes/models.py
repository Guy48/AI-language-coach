"""A stand-in for the language models."""

from pathlib import Path
from typing import Any

from langchain.messages import AIMessage

from coach.config import Settings
from coach.llm import ModelError, Models

# Saving a model here fails, so a test can never change the real .env.
NOWHERE = Path("no-such-folder/.env")


class FakeModels(Models):
    """Gives prepared replies in order. An error fails the request, and so does having none left."""

    def __init__(self, *replies: Any, settings: Settings | None = None):
        super().__init__(settings or Settings(env_file=NOWHERE))
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def chat(self, messages, tools) -> AIMessage:
        return self._next(messages)

    async def write(self, output_type, messages) -> Any:
        return output_type.model_validate(self._next(messages)), AIMessage("")

    def _next(self, messages: list) -> Any:
        self.prompts.append("\n".join(str(message.content) for message in messages))
        if not self.replies:
            raise ModelError("There is no model.")
        reply = self.replies.pop(0)
        if isinstance(reply, ModelError):
            raise reply
        return reply


def use_tools(*calls: tuple[str, dict[str, Any]]) -> AIMessage:
    """A reply in which the model asks for tools."""
    tool_calls = [
        {"name": name, "args": args, "id": str(number)} for number, (name, args) in enumerate(calls)
    ]
    return AIMessage("", tool_calls=tool_calls)


# What the agents would say to make a grammar exercise.
PLAN = {"focus": "plural", "reason": "Plurals come up everywhere."}
LOOKUPS = use_tools(
    ("coach_get_grammar_point", {"language": "eo", "key": "plural"}),
    ("coach_search_knowledge", {"query": "explicit instruction", "collection": "techniques"}),
    ("coach_find_sentences", {"word_id": 2}),
)
DRAFT: dict[str, Any] = {
    "intro": "Add -j to a noun to talk about more than one.",
    "tasks": [
        {"question": "A cat is big.", "answers": ["Kato estas granda."]},
        {"question": "A house is big.", "answers": ["Domo estas granda."]},
        {"question": "The cats are big.", "answers": ["Katoj estas granda."]},
    ],
    "tip": "Clear rules help you use a pattern correctly.",
    "source_ids": ["li-sun-2024"],
}
