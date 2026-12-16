"""The graph that makes an exercise.

Learning picks a topic, Retrieval finds material, Generation writes, and code checks the result.
Each model call has a backup written in code, so the learner always gets an exercise.
"""

from typing import Any, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from pydantic import BaseModel, Field

from coach.agents.agent import Found
from coach.agents.trace import Action, Trace
from coach.agents.work import CODE, Work, to_json
from coach.context import AppContext
from coach.exercises import build
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Content, Draft, Task
from coach.llm.base import LLMError
from coach.rag.index import Collection
from coach.services import knowledge, practice
from coach.services.model_settings import AgentRole

MAX_DRAFTS = 2

type Changes = dict[str, Any]


class Plan(BaseModel):
    """What the Learning agent decides."""

    grammar_key: str = Field(description="The key of one topic from the list")
    reason: str = Field(
        description="One friendly English sentence telling the learner why this topic is next"
    )


class Material(TypedDict):
    """What the Retrieval agent finds."""

    note: dict[str, Any]
    research: list[dict[str, Any]]


class MakeState(TypedDict):
    """Filled in step by step. Each step returns only what it adds or changes."""

    plan: Plan
    level: str
    words: list[str]
    material: Material
    draft: Draft | None
    drafts: int
    problems: list[str]
    content: Content
    exercise_id: int


async def make_from_words(state: MakeState, runtime: Runtime[Work]) -> Changes:
    work = runtime.context
    with work.app.sessions() as session:
        content = build.build_word_review(session, work.learner_id, work.language)
    work.trace.add(CODE, Action.DECISION, f"Picked {len(content.tasks)} words to practise")
    return {"content": content}


async def learning(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Decide what the learner needs next."""
    work = runtime.context
    async with work.agent(AgentRole.LEARNING) as agent:
        profile = await agent.call("coach_get_profile", language=work.language)
        topics = await agent.call("coach_list_grammar", language=work.language)
        history = await agent.call("coach_get_history", language=work.language, limit=10)
        words = await agent.call("coach_get_practice_words", language=work.language, limit=8)
        recent = [past["grammar_key"] for past in history if past["grammar_key"]]
        try:
            plan = await agent.write(
                Plan,
                f"You plan lessons for someone learning {work.language_name}. Choose the one "
                "grammar topic that helps them most now. Fix weak spots first. Otherwise move "
                "on to the next topic at their level, and avoid ones they just practised. "
                "Treat an unknown level as A1.",
                f"Learner: {to_json(profile)}\n"
                f"Practised lately, newest first: {to_json(recent)}\n"
                f"Topics: {to_json(topics)}",
                doing="Choosing a topic",
            )
            if plan.grammar_key not in {topic["key"] for topic in topics}:
                raise ValueError(f"There is no topic called {plan.grammar_key}")
        except (LLMError, ValueError) as error:
            plan = plan_without_model(profile, topics, recent)
            work.trace.add(agent.role, Action.BACKUP, "Chose by rule instead", why=str(error))
    work.trace.add(agent.role, Action.DECISION, f"Chose {plan.grammar_key}", reason=plan.reason)
    return {
        "plan": plan,
        "level": profile["level"] or "A1",
        "words": [word["word"] for word in [*words["due"], *words["new"]]],
    }


def plan_without_model(profile: dict, topics: list[dict], recent: list[str]) -> Plan:
    """The weakest topic, or else the next one at the learner's level."""
    if profile["weak_grammar"]:
        weakest = profile["weak_grammar"][0]
        return Plan(
            grammar_key=weakest["key"], reason=f"“{weakest['title']}” has been tricky for you."
        )
    level = profile["level"] or "A1"
    fresh = [topic for topic in topics if topic["key"] not in recent]
    at_level = [topic for topic in fresh if topic["level"] >= level]
    topic = [*at_level, *fresh, *topics][0]
    return Plan(grammar_key=topic["key"], reason=f"“{topic['title']}” is a good next step.")


async def retrieval(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Find the grammar note to teach from, and research on why the method works."""
    work, key = runtime.context, state["plan"].grammar_key
    with work.app.sessions() as session:
        names = {t.key: t.name for t in knowledge.list_techniques(session)}
    methods = [names[technique] for technique in work.exercise.techniques]

    def notes(found: Found) -> list[dict]:
        return [
            note for tool, note in found if tool == "coach_get_grammar_point" and note["key"] == key
        ]

    def research(found: Found) -> list[dict]:
        """Passages that come with a paper to cite."""
        searches = [data for tool, data in found if tool == "coach_search_knowledge"]
        return [passage for data in searches for passage in data if passage["sources"]]

    async with work.agent(AgentRole.RETRIEVAL) as agent:
        found: Found = []
        try:
            if await work.app.gateway.supports_tools(agent.role):
                found = await agent.explore(
                    "You collect material for a language exercise. Use the tools, then stop. "
                    "Don't write the exercise.",
                    f"Language: {work.language}\nRead the grammar note {key!r}. Also search the "
                    "collection 'research' or 'techniques' for evidence that these methods "
                    f"work: {'; '.join(methods)}.",
                    enough=lambda found: bool(notes(found) and research(found)),
                )
        except LLMError as error:
            work.trace.add(agent.role, Action.BACKUP, "Looked it up by rule", why=str(error))

        # Whatever the model missed, code fetches. The next agent can't work without it.
        note, passages = next(iter(notes(found)), None), research(found)
        if note is None:
            note = await agent.call("coach_get_grammar_point", language=work.language, key=key)
        if not passages:
            passages = await agent.call(
                "coach_search_knowledge",
                query=methods[0],
                collection=Collection.TECHNIQUES.value,
                limit=2,
            )
    unique = {passage["key"]: passage for passage in passages}
    work.trace.add(
        agent.role,
        Action.DECISION,
        f"Found the note “{note['title']}” and {len(unique)} research passages",
        passages=", ".join(unique),
    )
    return {"material": {"note": note, "research": list(unique.values())}}


async def generation(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Write the exercise from the material found."""
    work, material = runtime.context, state["material"]
    number = state.get("drafts", 0) + 1
    prompt = (
        f"Learner level: {state['level']}\n\nGrammar note:\n{to_json(material['note'])}\n\n"
        f"Words to use where they fit naturally: {', '.join(state['words'])}\n\n"
        f"Research:\n{to_json(material['research'])}"
    )
    if problems := state.get("problems"):
        prompt += "\n\nYour last version was rejected. Fix this:\n- " + "\n- ".join(problems)
    async with work.agent(AgentRole.GENERATION) as agent:
        try:
            draft = await agent.write(
                Draft,
                f"You write {work.language_name} exercises for English speakers. Base the rule "
                "only on the grammar note, and the tip only on the research. Keep the language "
                f"at the learner's level.\n{work.exercise.brief}",
                prompt,
                doing="Writing the exercise" if number == 1 else "Rewriting the exercise",
            )
        except LLMError as error:
            work.trace.add(agent.role, Action.BACKUP, "Couldn't write it", why=str(error))
            return {"draft": None, "drafts": MAX_DRAFTS}
    return {"draft": draft, "drafts": number}


async def validate(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Check the draft with code before a learner sees it."""
    work, draft = runtime.context, state.get("draft")
    if draft is None:
        return {"problems": ["There is no draft."]}
    allowed = {
        source["source_id"]
        for passage in state["material"]["research"]
        for source in passage["sources"]
    }
    with work.app.sessions() as session:
        problems = build.find_problems(session, work.language, draft, allowed)
    if problems:
        work.trace.add(CODE, Action.CHECK, "Rejected the exercise", problems="\n".join(problems))
        return {"problems": problems}
    work.trace.add(CODE, Action.CHECK, "The exercise passed every check")
    content = Content(
        intro=draft.intro,
        tasks=[
            Task(prompt=f"Translate: {task.english}", answers=task.answers) for task in draft.tasks
        ],
        grammar_key=state["plan"].grammar_key,
        reason=state["plan"].reason,
        tip=draft.tip,
        source_ids=draft.source_ids,
    )
    return {"problems": [], "content": content}


async def make_from_note(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """The backup: use the examples in the grammar note itself."""
    work, note = runtime.context, state["material"]["note"]
    intro, tasks = build.lesson_from_note(note["text"])
    work.trace.add(CODE, Action.BACKUP, f"Used {len(tasks)} examples from the grammar note instead")
    content = Content(
        intro=intro, tasks=tasks, grammar_key=note["key"], reason=state["plan"].reason
    )
    return {"content": content}


async def save(state: MakeState, runtime: Runtime[Work]) -> Changes:
    work = runtime.context
    with work.app.sessions.begin() as session:
        exercise = practice.save_exercise(
            session,
            work.learner_id,
            work.language,
            work.exercise.key,
            state["content"].model_dump(),
        )
        work.trace.save(session, exercise.id)
        return {"exercise_id": exercise.id}


def _start(state: MakeState, runtime: Runtime[Work]) -> str:
    return "learning" if runtime.context.exercise.uses_agents else "make_from_words"


def _after_check(state: MakeState) -> str:
    if not state.get("problems"):
        return "save"
    return "generation" if state.get("drafts", 0) < MAX_DRAFTS else "make_from_note"


def _build():
    graph = StateGraph(MakeState, context_schema=Work)
    graph.add_node("make_from_words", make_from_words)
    graph.add_node("learning", learning)
    graph.add_node("retrieval", retrieval)
    graph.add_node("generation", generation)
    graph.add_node("validate", validate)
    graph.add_node("make_from_note", make_from_note)
    graph.add_node("save", save)

    graph.add_conditional_edges(START, _start, ["learning", "make_from_words"])
    graph.add_edge("make_from_words", "save")
    graph.add_edge("learning", "retrieval")
    graph.add_edge("retrieval", "generation")
    graph.add_edge("generation", "validate")
    graph.add_conditional_edges("validate", _after_check, ["save", "generation", "make_from_note"])
    graph.add_edge("make_from_note", "save")
    graph.add_edge("save", END)
    return graph.compile(name="make_exercise")


GRAPH = _build()


async def make_exercise(
    app: AppContext, trace: Trace, learner_id: int, language: str, exercise_key: str
) -> int:
    """Make an exercise and return its ID. Follow `trace` to see the progress."""
    work = Work(app, trace, learner_id, language, CATALOG[exercise_key])
    # LangGraph can send runs to a web service. Learner data stays here, whatever is set.
    with tracing_context(enabled=False):
        state = await GRAPH.ainvoke(cast(MakeState, {}), context=work)
    return state["exercise_id"]
