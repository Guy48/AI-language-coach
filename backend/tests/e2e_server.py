"""The real app for the browser tests, with a made-up language and a fake model.

Playwright starts this, see frontend/playwright.config.ts. With E2E_NO_MODEL=1, every request
to a model fails.
"""

import os
import tempfile
from pathlib import Path
from typing import Any

import uvicorn
from langchain.messages import AIMessage

from coach.agents.ask import Answer
from coach.agents.make import Plan
from coach.api.app import create_app
from coach.config import Settings
from coach.exercises.content import Draft
from coach.llm import PROVIDERS, ModelError
from tests.fakes.language import FakeEmbedder, write_pack
from tests.fakes.models import FakeModels, use_tools
from tests.fakes.server import run_fake_server

LOOKUPS = use_tools(
    ("coach_get_grammar_point", {"language": "eo", "key": "plural"}),
    ("coach_search_knowledge", {"query": "corrective feedback", "collection": "techniques"}),
    ("coach_find_sentences", {"word_id": 2}),
)
TIP = {"tip": "Practice with feedback helps.", "source_ids": ["li-2010"]}
GRAMMAR = TIP | {
    "intro": "Add -j to a noun to talk about more than one.",
    "tasks": [
        {"question": "A cat is big.", "answers": ["Kato estas granda."]},
        {"question": "A house is big.", "answers": ["Domo estas granda."]},
        {"question": "Cats are big.", "answers": ["Katoj estas granda."]},
    ],
}
READING = TIP | {
    "intro": "Kato estas granda. Domo estas granda. " * 6,
    "tasks": [
        {"question": "What is big?", "answers": ["the cat and the house"]},
        {"question": "What size is the cat?", "answers": ["big"]},
        {"question": "How many houses are there?", "answers": ["one"]},
    ],
}
REVIEW = [
    {"number": 2, "correct": True, "corrected": ""},
    {"number": 3, "correct": False, "corrected": "Katoj estas granda"},
]


class ScriptedModels(FakeModels):
    """Answers by looking at what is asked, so tests can do things in any order."""

    async def chat(self, messages, tools) -> AIMessage:
        self._check()
        return use_tools() if len(messages) > 2 else LOOKUPS

    async def write(self, output_type, messages) -> Any:
        self._check()
        prompt = str(messages)
        if output_type is Plan:
            focus = "plural" if "grammar topic" in prompt else "pets"
            reply = {"focus": focus, "reason": "This comes up in almost every conversation."}
        elif output_type is Draft:
            reply = GRAMMAR if "explain the rule" in prompt else READING
        elif output_type is Answer:
            reply = {"answer": "Add -j to the noun.", "used": ["plural"]}
        else:
            about = {"explanation": "Remember the ending.", "category": "grammar"}
            reply = {"items": [about | item for item in REVIEW]}
        return output_type.model_validate(reply), AIMessage("")

    async def _try(self, provider, model, key) -> Any:
        self._check()

    def _check(self) -> None:
        if os.environ.get("E2E_NO_MODEL"):
            raise ModelError("The model is switched off for this test.")


def main() -> None:
    with run_fake_server() as files, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        write_pack(Path(tmp) / "languages", files)
        write_pack(Path(tmp) / "languages", files, "io", "Ido")
        settings = Settings(
            data_dir=Path(tmp) / "data",
            languages_dir=Path(tmp) / "languages",
            crossref_url=f"{files.url}/crossref/",
            env_file=Path(tmp) / ".env",
            model="google_genai:first-model",
        )
        # Not the keys of whoever runs the tests.
        for provider in PROVIDERS.values():
            os.environ.pop(provider.key_name, None)
        os.environ["OLLAMA_HOST"] = files.url
        if not os.environ.get("E2E_NO_MODEL"):
            os.environ["GOOGLE_API_KEY"] = "test"
        app = create_app(settings, FakeEmbedder(), ScriptedModels(settings=settings))
        uvicorn.run(app, port=int(os.environ["E2E_PORT"]), log_level="warning")


if __name__ == "__main__":
    main()
