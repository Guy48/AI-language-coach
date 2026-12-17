"""The graph that makes an exercise.

The Learning agent decides what it is about, the Retrieval agent finds material, the Generation
agent writes it, and code checks the result. Every model call has a backup written in code, so
there is always an exercise.
"""

import json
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
from coach.exercises import checks, ready_made
from coach.exercises.catalog import CATALOG, ExerciseType
from coach.exercises.content import Content, Draft, Task
from coach.llm import ModelError
from coach.mcp_server.server import AgentRole
from coach.rag.index import Collection
from coach.services import practice

MAX_DRAFTS = 2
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


async def retrieval(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Find the grammar note, research on why the method works, and real example sentences."""
    work, focus = runtime.context, state["plan"].focus
    method = work.exercise.techniques[0].replace("-", " ")
    words = ", ".join(f"{word['word']} (ID {word['word_id']})" for word in state["words"][:4])
    request = (
        f"1. Search the research for evidence that this method works: {method}.\n"
        f"2. Find one example sentence for each of these words: {words}."
    )
    if work.exercise.teaches_grammar:
        request += f"\n3. Read the grammar note {focus!r} of the language {work.language!r}."

    async with work.agent(AgentRole.RETRIEVAL) as agent:
        found = await agent.explore(
            "You collect material for a language exercise. Use the tools for everything on the "
            "list, then stop. Don't write the exercise.",
            request,
        )
        notes = [data for tool, data in found if tool == "coach_get_grammar_point"]
        passages = [p for tool, data in found if tool == "coach_search_knowledge" for p in data]
        sentences = [
            s["text"] for tool, data in found if tool == "coach_find_sentences" for s in data
        ]

        # The next agent can't work without these, so code fetches what the model missed.
        note = next((note for note in notes if note["key"] == focus), None)
        if work.exercise.teaches_grammar and note is None:
            note = await agent.call("coach_get_grammar_point", language=work.language, key=focus)
        research = [passage for passage in passages if passage["sources"]]
        if not research:
            research = await agent.call(
                "coach_search_knowledge", query=method, collection=Collection.RESEARCH, limit=2
            )
        work.trace.add(
            agent.role,
            Action.DECISION,
            "Collected the material",
            research_passages=len(research),
            example_sentences=len(sentences),
        )
    return {"note": note, "research": research, "sentences": sentences}


async def generation(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Write the exercise from the material found."""
    work, plan = runtime.context, state["plan"]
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
                "at the learner's level. If you get a grammar note, take the rule only from it. "
                f"Take the tip only from the research.\n{work.exercise.brief}",
                prompt,
                doing="Rewriting the exercise" if problems else "Writing the exercise",
            )
        except ModelError as error:
            work.trace.add(agent.role, Action.BACKUP, "Couldn't write it", why=str(error))
            return {"draft": None, "drafts": MAX_DRAFTS}
    return {"draft": draft, "drafts": state["drafts"] + 1}


async def check(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Let code check the draft before a learner sees it."""
    work, plan, draft = runtime.context, state["plan"], state["draft"]
    if draft is None:
        return {"problems": ["There is no draft."]}
    allowed = {
        source["source_id"] for passage in state["research"] for source in passage["sources"]
    }
    with work.app.sessions() as session:
        problems = checks.find_problems(session, work.language, work.exercise, draft, allowed)
    if problems:
        work.trace.add("code", Action.CHECK, "Rejected the exercise", problems="\n".join(problems))
        return {"problems": problems}
    work.trace.add("code", Action.CHECK, "The exercise passed every check")
    content = Content(
        intro=draft.intro,
        tasks=[
            Task(
                prompt=work.exercise.task_label + LABEL.sub("", task.question),
                answers=task.answers,
            )
            for task in draft.tasks
        ],
        focus=plan.focus,
        grammar_key=plan.focus if work.exercise.teaches_grammar else None,
        reason=plan.reason,
        tip=draft.tip,
        source_ids=draft.source_ids,
    )
    return {"problems": [], "content": content}


async def make_backup(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Use examples from the grammar note, or real sentences."""
    work, plan, note = runtime.context, state["plan"], state["note"]
    if note:
        intro, tasks = ready_made.lesson_from_note(note["text"])
    else:
        intro = "Say in English what each sentence means."
        with work.app.sessions() as session:
            word_ids = [word["word_id"] for word in state["words"]]
            tasks = ready_made.sentences_to_understand(session, word_ids)
    work.trace.add("code", Action.BACKUP, f"Used {len(tasks)} ready-made examples instead")
    content = Content(
        intro=intro,
        tasks=tasks,
        focus=plan.focus,
        grammar_key=plan.focus if note else None,
        reason=plan.reason,
    )
    return {"content": content}


def after_check(state: MakeState) -> str:
    if not state["problems"]:
        return END
    return "generation" if state["drafts"] < MAX_DRAFTS else "make_backup"


def build_graph():
    graph = StateGraph(MakeState, context_schema=Work)
    for step in (learning, retrieval, generation, check, make_backup):
        graph.add_node(step.__name__, step)
    graph.add_edge(START, "learning")
    graph.add_edge("learning", "retrieval")
    graph.add_edge("retrieval", "generation")
    graph.add_edge("generation", "check")
    graph.add_conditional_edges("check", after_check, [END, "generation", "make_backup"])
    graph.add_edge("make_backup", END)
    return graph.compile()


GRAPH = build_graph()


async def make_exercise(
    app: AppContext, learner_id: int, language: str, exercise_key: str, words: int = 5
) -> Exercise:
    """Make an exercise and save it. `words` is the length of a word review."""
    exercise, trace = CATALOG[exercise_key], Trace()
    if exercise.brief:
        work = Work(app, trace, learner_id, language, exercise)
        start: Any = {"drafts": 0, "problems": []}
        state = await GRAPH.ainvoke(start, context=work)
        content = state["content"]
    else:
        with app.sessions() as session:
            content = ready_made.word_review(session, learner_id, language, words)
        trace.add("code", Action.DECISION, f"Picked {len(content.tasks)} words to practise")
    with app.sessions.begin() as session:
        return practice.save_exercise(
            session, learner_id, language, exercise_key, content.model_dump(), trace.to_json()
        )


def to_json(value: Any) -> str:
    """For prompts. Keeps accents readable."""
    return json.dumps(value, ensure_ascii=False)
