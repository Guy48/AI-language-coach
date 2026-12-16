"""The graph that makes an exercise.

Learning decides what it is about, Retrieval finds material, Generation writes, and code checks
the result. Each model call has a backup written in code. Only exercises that can't work without
a model, such as a conversation, ever fail.
"""

from typing import Any, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from pydantic import BaseModel, Field

from coach.agents.agent import Agent, Found
from coach.agents.trace import Action, Trace
from coach.agents.work import CODE, Work, to_json
from coach.context import AppContext
from coach.exercises import build
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Content, Draft, Task
from coach.llm.base import LLMError
from coach.rag.index import Collection
from coach.services import knowledge, practice
from coach.services.errors import NotReadyError
from coach.services.model_settings import AgentRole

MAX_DRAFTS = 2
RECENT_MISTAKES = 6
# How many words the Generation agent sees in a real sentence.
WORDS_WITH_EXAMPLES = 4

type Changes = dict[str, Any]


class Plan(BaseModel):
    """What the Learning agent decides."""

    focus: str = Field(description="The key of a topic from the list, or a theme in a few words")
    reason: str = Field(
        description="One friendly English sentence telling the learner why this is next"
    )


class Material(TypedDict):
    """What the Retrieval agent finds."""

    # Only for exercises that teach grammar.
    note: dict[str, Any] | None
    research: list[dict[str, Any]]


class MakeState(TypedDict):
    """Filled in step by step. Each step returns only what it adds or changes."""

    plan: Plan
    level: str
    words: list[dict[str, Any]]
    material: Material
    # Real ones, so the Generation agent has natural language to go by.
    sentences: list[str]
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
    teaches_grammar = work.exercise.teaches_grammar
    async with work.agent(AgentRole.LEARNING) as agent:
        profile = await agent.call("coach_get_profile", language=work.language)
        history = await agent.call("coach_get_history", language=work.language, limit=10)
        practice_words = await agent.call(
            "coach_get_practice_words", language=work.language, limit=8
        )
        words = [*practice_words["due"], *practice_words["new"]]
        topics = []
        if teaches_grammar:
            topics = await agent.call("coach_list_grammar", language=work.language)

        recent = [past["focus"] for past in history if past["focus"]]
        mistakes = [mistake for past in history for mistake in past["mistakes"]]
        if teaches_grammar:
            task = (
                "Choose the one grammar topic that helps them most now. If they have weak grammar, "
                "choose from that, even if they just practised it. Otherwise move on to a topic at "
                "their level that they haven't practised lately."
            )
        else:
            task = (
                f"Choose an everyday theme for “{work.exercise.name}”: {work.exercise.summary} "
                "Name it in 2 to 6 English words. It should suit their level, give them a reason "
                "to use the words they are learning, and differ from what they practised lately."
            )
        prompt = (
            f"Learner: {to_json(profile)}\n"
            f"Practised lately, newest first: {to_json(recent)}\n"
            f"Recent mistakes: {to_json(mistakes[:RECENT_MISTAKES])}\n"
            f"Words being learned: {', '.join(word['word'] for word in words)}"
        )
        if topics:
            prompt += f"\nTopics: {to_json(topics)}"
        try:
            plan = await agent.write(
                Plan,
                f"You plan lessons for someone learning {work.language_name}. {task} Treat an "
                "unknown level as A1.",
                prompt,
                doing="Choosing what to practise",
            )
            if teaches_grammar and plan.focus not in {topic["key"] for topic in topics}:
                raise ValueError(f"There is no topic called {plan.focus}")
        except (LLMError, ValueError) as error:
            plan = topic_by_rule(profile, topics, recent) if topics else theme_by_rule(recent)
            work.trace.add(agent.role, Action.BACKUP, "Chose by rule instead", why=str(error))
    work.trace.add(agent.role, Action.DECISION, f"Chose {plan.focus}", reason=plan.reason)
    return {"plan": plan, "level": profile["level"] or "A1", "words": words}


def topic_by_rule(profile: dict, topics: list[dict], recent: list[str]) -> Plan:
    """The weakest grammar topic, or else the next one at the learner's level."""
    if profile["weak_grammar"]:
        weakest = profile["weak_grammar"][0]
        return Plan(focus=weakest["key"], reason=f"“{weakest['title']}” has been tricky for you.")
    level = profile["level"] or "A1"
    fresh = [topic for topic in topics if topic["key"] not in recent]
    at_level = [topic for topic in fresh if topic["level"] >= level]
    topic = [*at_level, *fresh, *topics][0]
    return Plan(focus=topic["key"], reason=f"“{topic['title']}” is a good next step.")


def theme_by_rule(recent: list[str]) -> Plan:
    theme = next((theme for theme in build.THEMES if theme not in recent), build.THEMES[0])
    return Plan(focus=theme, reason=f"Today's theme is {theme}.")


async def retrieval(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Find research on why the method works, and the grammar note if there is one to teach."""
    work, focus = runtime.context, state["plan"].focus
    teaches_grammar = work.exercise.teaches_grammar
    with work.app.sessions() as session:
        names = {t.key: t.name for t in knowledge.list_techniques(session)}
    methods = [names[technique] for technique in work.exercise.techniques]

    def find_note(found: Found) -> dict | None:
        notes = [data for tool, data in found if tool == "coach_get_grammar_point"]
        return next((note for note in notes if note["key"] == focus), None)

    def research(found: Found) -> list[dict]:
        """Passages that come with a paper to cite."""
        searches = [data for tool, data in found if tool == "coach_search_knowledge"]
        return [passage for data in searches for passage in data if passage["sources"]]

    request = (
        "Search the collection 'research' or 'techniques' for evidence that these methods work: "
        f"{'; '.join(methods)}."
    )
    if teaches_grammar:
        request = f"Read the {work.language} grammar note {focus!r}. Also: {request}"
    async with work.agent(AgentRole.RETRIEVAL) as agent:
        found: Found = []
        try:
            if await work.app.gateway.supports_tools(agent.role):
                found = await agent.explore(
                    "You collect material for a language exercise. Use the tools, then stop. "
                    "Don't write the exercise.",
                    request,
                    enough=lambda found: bool(
                        research(found) and (find_note(found) or not teaches_grammar)
                    ),
                )
        except LLMError as error:
            work.trace.add(agent.role, Action.BACKUP, "Looked it up by rule", why=str(error))

        # Whatever the model missed, code fetches. The next agent can't work without it.
        note, passages = find_note(found), research(found)
        if teaches_grammar and note is None:
            note = await agent.call("coach_get_grammar_point", language=work.language, key=focus)
        if not passages:
            passages = await agent.call(
                "coach_search_knowledge",
                query=methods[0],
                collection=Collection.TECHNIQUES.value,
                limit=2,
            )
    unique = {passage["key"]: passage for passage in passages}
    summary = f"Found {len(unique)} research passages"
    if note:
        summary += f" and the note “{note['title']}”"
    work.trace.add(agent.role, Action.DECISION, summary, passages=", ".join(unique))
    return {"material": {"note": note, "research": list(unique.values())}}


async def generation(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Write the exercise from the material found."""
    work, note = runtime.context, state["material"]["note"]
    number = state.get("drafts", 0) + 1
    about = f"Grammar note:\n{to_json(note)}" if note else f"Theme: {state['plan'].focus}"
    prompt = (
        f"Learner level: {state['level']}\n\n{about}\n\n"
        f"Words to use where they fit: {', '.join(word['word'] for word in state['words'])}\n\n"
        f"Research:\n{to_json(state['material']['research'])}"
    )
    async with work.agent(AgentRole.GENERATION) as agent:
        sentences = state.get("sentences")
        if sentences is None:
            sentences = await _example_sentences(agent, work, state["words"])
        if sentences:
            prompt += f"\n\nReal {work.language_name} sentences, as examples:\n{to_json(sentences)}"
        if problems := state.get("problems"):
            prompt += "\n\nYour last version was rejected. Fix this:\n- " + "\n- ".join(problems)
        try:
            draft = await agent.write(
                Draft,
                f"You write {work.language_name} exercises for English speakers. Keep the "
                "language at the learner's level. If you get a grammar note, take the rule only "
                f"from it. Take the tip only from the research.\n{work.exercise.brief}",
                prompt,
                doing="Writing the exercise" if number == 1 else "Rewriting the exercise",
            )
        except LLMError as error:
            work.trace.add(agent.role, Action.BACKUP, "Couldn't write it", why=str(error))
            return {"draft": None, "drafts": MAX_DRAFTS}
    return {"draft": draft, "drafts": number, "sentences": sentences}


async def _example_sentences(agent: Agent, work: Work, words: list[dict[str, Any]]) -> list[str]:
    """One sentence for each of the first words, if the exercise needs any of the language."""
    if not (work.exercise.has_reading or work.exercise.answers_in_language):
        return []
    found = [
        await agent.call("coach_find_sentences", word_id=word["word_id"], limit=1)
        for word in words[:WORDS_WITH_EXAMPLES]
    ]
    return [sentence["text"] for sentences in found for sentence in sentences]


async def validate(state: MakeState, runtime: Runtime[Work]) -> Changes:
    """Check the draft with code before a learner sees it."""
    work, plan, draft = runtime.context, state["plan"], state.get("draft")
    if draft is None:
        return {"problems": ["There is no draft."]}
    allowed = {
        source["source_id"]
        for passage in state["material"]["research"]
        for source in passage["sources"]
    }
    with work.app.sessions() as session:
        problems = build.find_problems(session, work.language, work.exercise, draft, allowed)
    if problems:
        work.trace.add(CODE, Action.CHECK, "Rejected the exercise", problems="\n".join(problems))
        return {"problems": problems}
    work.trace.add(CODE, Action.CHECK, "The exercise passed every check")
    content = Content(
        intro=draft.intro,
        tasks=[
            Task(prompt=work.exercise.task_label + task.question, answers=task.answers)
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
    """Make the exercise from examples we already have."""
    work, plan, note = runtime.context, state["plan"], state["material"]["note"]
    if work.exercise.needs_model:
        raise NotReadyError(
            f"“{work.exercise.name}” needs a language model, and none could write it. Check your "
            "model in Settings, or try again in a minute."
        )
    if note:
        intro, tasks = build.lesson_from_note(note["text"])
        content = Content(
            intro=intro, tasks=tasks, focus=plan.focus, grammar_key=plan.focus, reason=plan.reason
        )
    else:
        with work.app.sessions() as session:
            tasks = build.sentences_to_understand(session, state["words"])
        if not tasks:
            raise NotReadyError("There are no words to practise with yet.")
        content = Content(intro="Say in English what each sentence means.", tasks=tasks)
    work.trace.add(CODE, Action.BACKUP, f"Used {len(tasks)} ready-made examples instead")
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
    return "generation" if state.get("drafts", 0) < MAX_DRAFTS else "make_backup"


def _build():
    graph = StateGraph(MakeState, context_schema=Work)
    graph.add_node("make_from_words", make_from_words)
    graph.add_node("learning", learning)
    graph.add_node("retrieval", retrieval)
    graph.add_node("generation", generation)
    graph.add_node("validate", validate)
    graph.add_node("make_backup", make_backup)
    graph.add_node("save", save)

    graph.add_conditional_edges(START, _start, ["learning", "make_from_words"])
    graph.add_edge("make_from_words", "save")
    graph.add_edge("learning", "retrieval")
    graph.add_edge("retrieval", "generation")
    graph.add_edge("generation", "validate")
    graph.add_conditional_edges("validate", _after_check, ["save", "generation", "make_backup"])
    graph.add_edge("make_backup", "save")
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
