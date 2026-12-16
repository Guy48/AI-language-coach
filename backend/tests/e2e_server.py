"""The real app for browser tests, with a made-up language and a scripted model.

Playwright starts this, see frontend/playwright.config.ts. Nothing leaves the machine, and the
data is thrown away afterwards. With E2E_NO_MODEL=1 every model call fails.
"""

import json
import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import uvicorn

from coach.api.app import create_app
from coach.config import Settings
from coach.llm.base import (
    AssistantMessage,
    Capabilities,
    Completion,
    ErrorKind,
    LLMError,
    LLMRequest,
    StopReason,
    StreamEvent,
    ToolCall,
)
from coach.llm.registry import ProviderRegistry
from coach.llm.secrets import MemorySecrets
from tests.fake_language import FakeEmbedder, write_pack
from tests.fake_server import run_fake_server

TIP = {"tip": "Practice with feedback helps.", "source_ids": ["li-2010"]}
DRAFTS = {
    "translate": {
        "intro": "Add -j to a noun to talk about more than one.",
        "tasks": [
            {"question": "A cat is big.", "answers": ["Kato estas granda."]},
            {"question": "A house is big.", "answers": ["Domo estas granda."]},
            {"question": "Cats are big.", "answers": ["Katoj estas granda."]},
        ],
    },
    "questions in English": {
        "intro": "Kato estas granda. Domo estas granda. " * 6,
        "tasks": [
            {"question": "What is big?", "answers": ["the cat and the house"]},
            {"question": "What size is the cat?", "answers": ["big"]},
            {"question": "How many houses are there?", "answers": ["one"]},
        ],
    },
    "goals in English": {
        "intro": "You are in a pet shop and want to buy a cat.",
        "tasks": [
            {"question": "Find out if the cat is big.", "answers": ["It is very big"]},
            {"question": "Find out what it costs.", "answers": ["Ten coins"]},
        ],
    },
    "example text": {
        "intro": "Write about your cat. Say how big it is and where it lives.",
        "tasks": [{"question": "Write 3 to 6 sentences.", "answers": ["Kato estas granda."]}],
    },
}


class ScriptedModel:
    """Answers by looking at what is asked, so tests can do things in any order."""

    id = "scripted"

    async def capabilities(self, model: str) -> Capabilities:
        return Capabilities()

    async def runs_locally(self, model: str) -> bool:
        return True

    async def complete(self, request: LLMRequest) -> Completion:
        if os.environ.get("E2E_NO_MODEL"):
            raise LLMError(ErrorKind.UNREACHABLE, "The model is switched off for this test.")
        calls: tuple[ToolCall, ...] = ()
        text = ""
        if request.tools:
            query = {"query": "corrective feedback", "collection": "techniques"}
            note = {"language": "eo", "key": "plural"}
            calls = (
                ToolCall("a", "coach_search_knowledge", query),
                ToolCall("b", "coach_get_grammar_point", note),
            )
        elif request.output_type is None:
            text = "Saluton! Jes, la kato estas granda."
        else:
            reply = self._structured(request.output_type.__name__, request.system)
            text = json.dumps(reply)
        stop = StopReason.TOOL_CALLS if calls else StopReason.DONE
        return Completion(AssistantMessage(text, calls), stop, request.model)

    def _structured(self, kind: str, system: str) -> dict:
        match kind:
            case "Plan":
                focus = "plural" if "grammar topic" in system else "pets"
                return {"focus": focus, "reason": "This comes up in almost every conversation."}
            case "Draft":
                return next(draft for hint, draft in DRAFTS.items() if hint in system) | TIP
            case "Review":
                item = {"explanation": "Remember the ending.", "category": "grammar"}
                wrong = {"number": 3, "correct": False, "corrected": "Katoj estas granda"}
                right = {"number": 2, "correct": True, "corrected": ""}
                return {"items": [item | wrong, item | right]}
            case _:
                fix = {
                    "learner_text": "du kato",
                    "correction": "du katoj",
                    "explanation": "Use -j for more than one.",
                    "category": "grammar",
                }
                return {
                    "mistakes": [fix],
                    "goals_reached": [1],
                    "comment": "Clear and friendly. Watch your plurals.",
                }

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        yield await self.complete(request)

    async def list_models(self) -> list[str]:
        return ["scripted-model"]

    async def close(self) -> None:
        pass


def main() -> None:
    model = ScriptedModel()
    ProviderRegistry.get = lambda _self, _id: model  # type: ignore[method-assign]
    with run_fake_server() as files, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        write_pack(Path(tmp) / "languages", files)
        settings = Settings(
            data_dir=Path(tmp) / "data",
            languages_dir=Path(tmp) / "languages",
            crossref_url=f"{files.url}/crossref/",
        )
        app = create_app(settings, MemorySecrets(gemini="key"), FakeEmbedder())
        uvicorn.run(app, port=int(os.environ["E2E_PORT"]), log_level="warning")


if __name__ == "__main__":
    main()
