"""The graph that makes an exercise.

The Learning agent decides what it is about, the Retrieval agent finds material, the Generation
agent writes it, and code checks the result. A bad version is sent back with the reasons.
"""

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from coach.agents.agent import open_agent
from coach.agents.trace import Action, Trace
from coach.context import AppContext
from coach.db.models import Exercise
from coach.exercises import checks, word_review
from coach.exercises.catalog import CATALOG, ExerciseType
from coach.exercises.content import Content, Draft, Task
from coach.llm import ModelError
from coach.mcp_server.server import AgentRole
from coach.rag.index import Collection
from coach.services import practice
from coach.services.errors import NotReadyError

logger = logging.getLogger(__name__)

MAX_DRAFTS = 3
# Small models can write a whole paragraph here, and make things up.
LONGEST_REASON = 200
# What the Generation agent gets to read. More makes a local model much slower.
MOST_PASSAGES, MOST_SENTENCES = 2, 8
DEFAULT_THEME = "a normal day"
# Models often start a task with this, although the app adds its own.
LABEL = re.compile(r"^translate[^:]*:\s*", re.IGNORECASE)

# What a step adds to the state, or changes in it.
type Changes = dict[str, Any]


@dataclass(frozen=True)
class Work:
    """What every step of the graph can use."""

    app: AppContext
    trace: Trace
    learner_id: int
    language: str
    exercise: ExerciseType

    @property
    def language_name(self) -> str:
        return self.app.packs[self.language].name

    def agent(self, role: AgentRole):
        return open_agent(self.app, role, self.learner_id, self.trace)


class Plan(BaseModel):
    """What the Learning agent decides."""

    focus: str = Field(description="The key of a topic from the list, or a theme in a few words")
    reason: str = Field(
        description="One friendly English sentence telling the learner why this is next"
    )


class MakeState(TypedDict):
    """Filled in step by step."""

    plan: Plan
    level: str
    words: list[dict[str, Any]]
    # What the Retrieval agent finds. There is only a note when the exercise teaches grammar.
    note: dict[str, Any] | None
    research: list[dict[str, Any]]
    sentences: list[str]
    draft: Draft | None
    drafts: int
    # Why there is no exercise yet, in words for the agent and the learner.
    problems: list[str]
    content: Content


async def learning(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Decide what the learner needs next."""
    work = runtime.context
    async with work.agent(AgentRole.LEARNING) as agent:
        profile = await agent.call("coach_get_profile", language=work.language)
        history = await agent.call("coach_get_history", language=work.language)
        words = await agent.call("coach_get_practice_words", language=work.language, limit=8)
        topics = []
        if work.exercise.teaches_grammar:
            topics = await agent.call("coach_list_grammar", language=work.language)
            task = (
                "Choose the one grammar topic that helps them most now. If they have weak grammar, "
                "choose from that, even if they just practised it. Otherwise move on to a topic at "
                "their level that they haven't practised lately."
            )
        else:
            task = (
                "Choose an everyday theme for a short text, in 2 to 6 English words. It should "
                "suit their level, give a reason to use the words they are learning, and differ "
                "from what they practised lately."
            )
        all_words = [*words["due"], *words["new"]]
        try:
            plan = await agent.write(
                Plan,
                f"You plan lessons for someone learning {work.language_name}. {task}",
                f"Learner: {to_json(profile)}\n"
                f"Latest exercises, newest first: {to_json(history)}\n"
                f"Words being learned: {', '.join(word['word'] for word in all_words)}\n"
                f"Topics: {to_json(topics)}",
                doing="Choosing what to practise",
            )
            if topics and plan.focus not in {topic["key"] for topic in topics}:
                raise ModelError(f"There is no topic called {plan.focus}")
        except ModelError as error:
            work.trace.add(agent.role, Action.BACKUP, "Chose by rule instead", why=str(error))
            plan = plan_by_rule(profile, topics, [past["focus"] for past in history])
        if len(plan.reason) > LONGEST_REASON:
            plan.reason = ""
        work.trace.add(agent.role, Action.DECISION, f"Chose {plan.focus}", reason=plan.reason)
    return {"plan": plan, "level": profile["level"], "words": all_words}


def plan_by_rule(profile: dict, topics: list[dict], recent: list[str]) -> Plan:
    """The weakest grammar topic, or else the next one at the learner's level."""
    if not topics:
        return Plan(focus=DEFAULT_THEME, reason=f"Today's theme is {DEFAULT_THEME}.")
    if profile["weak_grammar"]:
        weakest = profile["weak_grammar"][0]
        return Plan(focus=weakest["key"], reason=f"“{weakest['title']}” has been tricky for you.")
    at_level = [topic for topic in topics if topic["level"] >= profile["level"]]
    fresh = [topic for topic in at_level if topic["key"] not in recent]
    topic = [*fresh, *at_level, *topics][0]
    return Plan(focus=topic["key"], reason=f"“{topic['title']}” is a good next step.")


@dataclass
class Material:
    """What the Retrieval agent found."""

    note: dict[str, Any] | None
    research: list[dict[str, Any]]
    sentences: list[str]

    @classmethod
    def of(cls, found: list[tuple[str, Any]], topic: str) -> "Material":
        notes = [data for tool, data in found if tool == "coach_get_grammar_point"]
        passages = [p for tool, data in found if tool == "coach_search_knowledge" for p in data]
        return cls(
            note=next((note for note in notes if note["key"] == topic), None),
            research=[passage for passage in passages if passage["sources"]],
            sentences=[
                s["text"] for tool, data in found if tool == "coach_find_sentences" for s in data
            ],
        )


async def retrieval(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Find the grammar note, research on why the method works, and real example sentences."""
    work, focus = runtime.context, state["plan"].focus
    needs_note = work.exercise.teaches_grammar
    method = work.exercise.techniques[0].replace("-", " ")
    words = ", ".join(f"{word['word']} (ID {word['word_id']})" for word in state["words"][:4])
    request = (
        f"1. Search the research for evidence that this method works: {method}.\n"
        f"2. Find one example sentence for each of these words: {words}."
    )
    if needs_note:
        request += f"\n3. Read the grammar note {focus!r} of the language {work.language!r}."

    def is_enough(found: list[tuple[str, Any]]) -> bool:
        material = Material.of(found, focus)
        has_note = bool(material.note) or not needs_note
        return has_note and bool(material.research and material.sentences)

    async with work.agent(AgentRole.RETRIEVAL) as agent:
        found = await agent.explore(
            "You collect material for a language exercise. Use the tools for everything on the "
            "list, then stop. Don't write the exercise.",
            request,
            is_enough,
        )
        material = Material.of(found, focus)
        # The next agent can't work without these, so code fetches what the model missed.
        if needs_note and not material.note:
            material.note = await agent.call(
                "coach_get_grammar_point", language=work.language, key=focus
            )
        if not material.research:
            material.research = await agent.call(
                "coach_search_knowledge", query=method, collection=Collection.RESEARCH, limit=2
            )
        research = material.research[:MOST_PASSAGES]
        sentences = material.sentences[:MOST_SENTENCES]
        work.trace.add(
            agent.role,
            Action.DECISION,
            "Collected the material",
            research_passages=len(research),
            example_sentences=len(sentences),
        )
    note = material.note if needs_note else None
    return {"note": note, "research": research, "sentences": sentences}


async def generation(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Write the exercise from the material found."""
    work, plan = runtime.context, state["plan"]
    brief = work.exercise.brief.format(language=work.language_name)
    prompt = (
        f"Learner level: {state['level']}\n"
        f"Grammar note or theme: {to_json(state['note'] or plan.focus)}\n"
        f"Words to use where they fit: {', '.join(word['word'] for word in state['words'])}\n"
        f"Real sentences, as examples: {to_json(state['sentences'])}\n"
        f"Research: {to_json(state['research'])}"
    )
    if problems := state["problems"]:
        prompt += "\n\nYour last version was rejected. Fix this:\n- " + "\n- ".join(problems)
    async with work.agent(AgentRole.GENERATION) as agent:
        try:
            draft = await agent.write(
                Draft,
                f"You write {work.language_name} exercises for English speakers. Keep the language "
                f"at the learner's level. Take the tip only from the research.\n{brief}",
                prompt,
                doing="Rewriting the exercise" if problems else "Writing the exercise",
            )
        except ModelError as error:
            return {"draft": None, "drafts": MAX_DRAFTS, "problems": [str(error)]}
    if note := state["note"]:
        # The learner reads the app's own note, so a model can't get the rule wrong.
        draft.intro = note["text"]
    return {"draft": draft, "drafts": state["drafts"] + 1}


async def check(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Let code check the draft before a learner sees it."""
    work, plan, draft = runtime.context, state["plan"], state["draft"]
    if draft is None:
        return {}
    pack = work.app.packs[work.language]
    with work.app.sessions() as session:
        tasks, problems = checks.check_draft(session, pack, work.exercise, draft)
    if problems:
        work.trace.add("code", Action.CHECK, "Rejected the exercise", problems="\n".join(problems))
        logger.warning("Rejected an exercise: %s\n%s", problems, draft.model_dump_json(indent=1))
        return {"problems": problems}

    left_out = len(draft.tasks) - len(tasks)
    result = "The exercise passed every check"
    if left_out:
        result = f"The exercise, and left out {left_out} of {len(draft.tasks)} questions"
    work.trace.add("code", Action.CHECK, result)
    # A model can only cite what it was given. Without a real paper, its tip isn't shown.
    given = {source["source_id"] for passage in state["research"] for source in passage["sources"]}
    source_ids = [id for id in draft.source_ids if id in given]
    content = Content(
        title=state["note"]["title"] if state["note"] else "",
        intro=draft.intro,
        tasks=[
            Task(
                prompt=work.exercise.task_label + LABEL.sub("", task.question),
                answers=task.answers,
            )
            for task in tasks
        ],
        focus=plan.focus,
        grammar_key=plan.focus if work.exercise.teaches_grammar else None,
        reason=plan.reason,
        tip=draft.tip if source_ids else "",
        source_ids=source_ids,
    )
    return {"problems": [], "content": content}


def after_check(state: MakeState) -> str:
    return "generation" if state["problems"] and state["drafts"] < MAX_DRAFTS else END


def build_graph():
    graph = StateGraph(MakeState, context_schema=Work)
    for step in (learning, retrieval, generation, check):
        graph.add_node(step.__name__, step)
    graph.add_edge(START, "learning")
    graph.add_edge("learning", "retrieval")
    graph.add_edge("retrieval", "generation")
    graph.add_edge("generation", "check")
    graph.add_conditional_edges("check", after_check, [END, "generation"])
    return graph.compile()


GRAPH = build_graph()


async def make_exercise(
    app: AppContext, learner_id: int, language: str, exercise_key: str, words: int = 5
) -> Exercise:
    """Make an exercise and save it, or say why that didn't work.

    `words` is the length of a word review.
    """
    exercise, trace = CATALOG[exercise_key], Trace()
    if exercise.brief:
        work = Work(app, trace, learner_id, language, exercise)
        start: Any = {"drafts": 0, "problems": []}
        state = await GRAPH.ainvoke(start, context=work)
        if state["draft"] is None:
            raise NotReadyError(state["problems"][0])
        if state["problems"]:
            raise NotReadyError(
                f"The model wrote {MAX_DRAFTS} versions, but none was good enough. "
                f"The last problem: {state['problems'][0]}"
            )
        content = state["content"]
    else:
        with app.sessions() as session:
            content = word_review.make(session, learner_id, language, words)
        trace.add("code", Action.DECISION, f"Picked {len(content.tasks)} words to practise")
    with app.sessions.begin() as session:
        return practice.save_exercise(
            session, learner_id, language, exercise_key, content.model_dump(), trace.to_json()
        )


def to_json(value: Any) -> str:
    """For prompts. Keeps accents readable."""
    return json.dumps(value, ensure_ascii=False)
