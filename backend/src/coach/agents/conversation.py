"""The chat in a Conversation exercise.

LangGraph's checkpointer remembers every turn, so a chat survives a restart. A turn is only
remembered once the partner has answered, so a failed request can simply be sent again.
"""

import operator
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from coach.context import AppContext
from coach.exercises.catalog import CATALOG, Style
from coach.exercises.content import Content
from coach.llm.base import AssistantMessage, UserMessage
from coach.services import practice
from coach.services.errors import NotFoundError, NotReadyError
from coach.services.model_settings import AgentRole

# Long enough to reach every goal, short enough to stay focused.
MAX_TURNS = 12


class Turn(TypedDict):
    speaker: Literal["learner", "partner"]
    text: str


class ChatState(TypedDict):
    turns: Annotated[list[Turn], operator.add]
    incoming: str


@dataclass(frozen=True)
class Scene:
    app: AppContext
    content: Content
    language_name: str
    thread_id: str

    @property
    def thread(self) -> RunnableConfig:
        return {"configurable": {"thread_id": self.thread_id}}

    @property
    def role(self) -> str:
        """What the partner is told. The learner never sees the facts."""
        facts = "\n".join(
            f"- The learner wants to: {task.prompt} The answer: {task.answers[0]}"
            for task in self.content.tasks
        )
        return (
            f"You are the other person in a role-play with someone learning "
            f"{self.language_name}.\nScene, as told to the learner: {self.content.intro}\n"
            f"What you know:\n{facts}\n\n"
            f"Stay in character and write only simple {self.language_name}, at most 2 short "
            "sentences at a time. Tell a fact only when the learner asks about it. If a message "
            "is hard to understand, say so naturally and ask what they mean. Never correct "
            "their language, translate, or mention the exercise."
        )


async def reply(state: ChatState, runtime: Runtime[Scene]) -> dict[str, Any]:
    scene = runtime.context
    messages = [
        UserMessage(turn["text"])
        if turn["speaker"] == "learner"
        else AssistantMessage(turn["text"])
        for turn in state["turns"]
    ]
    completion = await scene.app.gateway.complete(
        AgentRole.GENERATION, [*messages, UserMessage(state["incoming"])], system=scene.role
    )
    return {
        "turns": [
            Turn(speaker="learner", text=state["incoming"]),
            Turn(speaker="partner", text=completion.message.text.strip()),
        ]
    }


class Conversations:
    def __init__(self, app: AppContext, memory: BaseCheckpointSaver):
        self._app = app
        graph = StateGraph(ChatState, context_schema=Scene)
        graph.add_node("reply", reply)
        graph.add_edge(START, "reply")
        graph.add_edge("reply", END)
        self._graph = graph.compile(checkpointer=memory, name="conversation")

    async def turns(self, learner_id: int, exercise_id: int) -> list[Turn]:
        """Everything said so far."""
        scene = self._open(learner_id, exercise_id)
        state = await self._graph.aget_state(scene.thread)
        return state.values.get("turns", [])

    async def say(self, learner_id: int, exercise_id: int, text: str) -> list[Turn]:
        """Send the learner's message and return the whole chat, with the partner's answer."""
        scene = self._open(learner_id, exercise_id)
        with self._app.sessions() as session:
            if practice.list_attempts(session, exercise_id):
                raise NotReadyError("This conversation is finished. Start a new one.")
        if len(await self.turns(learner_id, exercise_id)) >= 2 * MAX_TURNS:
            raise NotReadyError("That's enough for one conversation. Finish it to get feedback.")
        # LangGraph can send runs to a web service. Learner data stays here, whatever is set.
        with tracing_context(enabled=False):
            state = await self._graph.ainvoke(
                ChatState(incoming=text, turns=[]), scene.thread, context=scene
            )
        return state["turns"]

    def _open(self, learner_id: int, exercise_id: int) -> Scene:
        with self._app.sessions() as session:
            exercise = practice.get_exercise(session, learner_id, exercise_id)
        if CATALOG[exercise.type].style is not Style.CONVERSATION:
            raise NotFoundError(f"Exercise {exercise_id} isn't a conversation")
        language = self._app.packs[exercise.language].manifest.name
        # The creation time keeps old chats apart if the main database is ever started afresh.
        thread = f"{exercise.id}-{exercise.created_at.isoformat()}"
        return Scene(self._app, Content.model_validate(exercise.content), language, thread)


@asynccontextmanager
async def open_conversations(app: AppContext, data_dir: Path) -> AsyncIterator[Conversations]:
    # In a file of its own. The checkpointer saves in the background, so in the main database it
    # would hold a lock that the rest of the app waits for, while it waits for the app.
    async with AsyncSqliteSaver.from_conn_string(str(data_dir / "conversations.db")) as memory:
        await memory.setup()
        yield Conversations(app, memory)
