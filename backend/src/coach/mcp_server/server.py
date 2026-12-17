"""The MCP server: the agents' only way to reach data. Outside apps can use it too.

Each server belongs to one learner, chosen by the app. No tool takes a learner ID, so a model
can't ask for someone else's data.
"""

import functools
from collections.abc import Callable
from collections.abc import Collection as AnyCollection
from enum import StrEnum
from typing import Annotated, Any

from fsrs import Rating
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from coach.context import AppContext
from coach.mcp_server.schemas import (
    Citation,
    CollectionName,
    ExampleSentence,
    GrammarNote,
    GrammarTopic,
    Level,
    Mistake,
    Passage,
    PastExercise,
    PracticeWords,
    Profile,
    Recorded,
    WeakSpot,
    Word,
    WordResult,
)
from coach.rag.index import Collection
from coach.rag.search import search
from coach.services import knowledge, learners, practice, vocabulary
from coach.services.errors import NotFoundError, NotReadyError


class AgentRole(StrEnum):
    LEARNING = "learning"
    RETRIEVAL = "retrieval"
    GENERATION = "generation"
    EVALUATION = "evaluation"


# What each agent may use. A tool that isn't listed doesn't exist on that agent's server.
AGENT_TOOLS = {
    AgentRole.LEARNING: {
        "coach_get_profile",
        "coach_get_practice_words",
        "coach_get_history",
        "coach_list_grammar",
    },
    AgentRole.RETRIEVAL: {
        "coach_search_knowledge",
        "coach_get_grammar_point",
        "coach_find_sentences",
    },
    AgentRole.GENERATION: set(),
    AgentRole.EVALUATION: {"coach_get_grammar_point", "coach_record_result"},
}
# What outside apps may use: everything that doesn't change any data.
READ_TOOLS = {
    "coach_get_profile",
    "coach_get_practice_words",
    "coach_get_history",
    "coach_list_grammar",
    "coach_search_vocabulary",
    "coach_find_sentences",
    "coach_search_knowledge",
    "coach_get_grammar_point",
}

RATINGS = {
    "again": Rating.Again,
    "hard": Rating.Hard,
    "good": Rating.Good,
    "easy": Rating.Easy,
}

INSTRUCTIONS = """\
Language Coach holds one person's language learning: their words, grammar, past answers, and a
knowledge base of grammar notes and research on how people learn languages.

They are learning: {languages}. Tools take these codes.

Use coach_search_vocabulary for single words, and coach_search_knowledge for grammar, learning
techniques and research. Look up several things at once when you can."""

Language = Annotated[str, Field(description='Code of a language being learned, like "es"')]
Limit = Annotated[int, Field(ge=1, le=20)]


def create_server(
    context: AppContext, learner_id: int, allowed: AnyCollection[str] = frozenset(READ_TOOLS)
) -> MCPServer:
    """Build a server for one learner, with only the allowed tools."""
    with context.sessions() as session:
        codes = [row.language for row in learners.get_learner(session, learner_id).languages]
    languages = ", ".join(f"{context.packs[code].name} ({code})" for code in codes)
    server = MCPServer(
        "language_coach",
        instructions=INSTRUCTIONS.format(languages=languages),
        log_level="WARNING",
    )

    def tool(function: Callable[..., Any]) -> Callable[..., Any]:
        """Add a tool, if it's allowed. Expected errors reach the model as advice."""
        name = function.__name__  # pyright: ignore[reportAttributeAccessIssue]

        @functools.wraps(function)
        def safe(*args: Any, **kwargs: Any) -> Any:
            try:
                return function(*args, **kwargs)
            except (NotFoundError, NotReadyError) as error:
                raise ToolError(str(error)) from error

        if name in allowed:
            annotations = ToolAnnotations(read_only_hint=name in READ_TOOLS)
            server.add_tool(safe, annotations=annotations)
        return function

    # --- The learner -----------------------------------------------------------------

    @tool
    def coach_get_profile(language: Language) -> Profile:
        """Get the learner's level, word counts and weak grammar in one language."""
        with context.sessions() as session:
            level = learners.get_level(session, learner_id, language)
            words_learning, words_due = vocabulary.count_words(session, learner_id, language)
            notes = {note.key: note for note in knowledge.list_grammar(session, language)}
            return Profile(
                name=learners.get_learner(session, learner_id).name,
                level=level,
                words_learning=words_learning,
                words_due=words_due,
                weak_grammar=[
                    WeakSpot(
                        key=row.key,
                        title=notes[row.key].title,
                        level=notes[row.key].level or "",
                        mastery=round(row.mastery, 2),
                    )
                    for row in practice.weak_grammar(session, learner_id, language)
                    if row.key in notes
                ],
            )

    @tool
    def coach_get_practice_words(language: Language, limit: Limit = 10) -> PracticeWords:
        """Get the words to practise now: those due for review, then new ones to fill the list."""
        with context.sessions() as session:
            due = vocabulary.due_words(session, learner_id, language, limit)
            new = vocabulary.suggest_new_words(session, learner_id, language, limit - len(due))
            return PracticeWords(
                due=[Word.of(row.lexeme) for row in due], new=[Word.of(row) for row in new]
            )

    @tool
    def coach_get_history(language: Language, limit: Limit = 10) -> list[PastExercise]:
        """Get the learner's latest exercises with scores and mistakes, newest first."""
        with context.sessions() as session:
            learners.get_level(session, learner_id, language)
            return [
                PastExercise(
                    exercise=row.type,
                    focus=row.content["focus"],
                    score=row.score,
                    answered_at=row.answered_at,
                    mistakes=[Mistake(**mistake) for mistake in row.mistakes],
                )
                for row in practice.history(session, learner_id, language, limit)
            ]

    @tool
    def coach_record_result(
        exercise_id: int,
        score: Annotated[float, Field(ge=0, le=1)],
        mistakes: list[Mistake],
        words: list[WordResult],
    ) -> Recorded:
        """Save the result of an exercise, and update the words and grammar it practised."""
        with context.sessions.begin() as session:
            practice.record_result(
                session,
                learner_id,
                exercise_id,
                score,
                mistakes=[mistake.model_dump() for mistake in mistakes],
                word_ratings={word.word_id: RATINGS[word.recall] for word in words},
            )
            return Recorded()

    # --- Words -----------------------------------------------------------------------

    @tool
    def coach_search_vocabulary(
        language: Language,
        query: Annotated[
            str, Field(min_length=1, description="A word in any form, or its English meaning")
        ],
        limit: Limit = 5,
    ) -> list[Word]:
        """Look up a single word."""
        with context.sessions() as session:
            found = knowledge.find_words(session, language, query, limit)
            return [Word.of(lexeme) for lexeme in found]

    @tool
    def coach_find_sentences(word_id: int, limit: Limit = 5) -> list[ExampleSentence]:
        """Get real sentences that use a word, easiest first, with translations."""
        with context.sessions() as session:
            return [
                ExampleSentence(
                    text=sentence.text,
                    translation=sentence.translation,
                    source=f"https://tatoeba.org/sentences/show/{sentence.tatoeba_id}",
                )
                for sentence in knowledge.find_sentences(session, word_id, limit)
            ]

    # --- Knowledge ------------------------------------------------------------------

    @tool
    def coach_search_knowledge(
        query: Annotated[str, Field(min_length=1, max_length=500)],
        language: Annotated[
            str, Field(description="Also search this language's grammar notes")
        ] = "",
        collection: Annotated[
            CollectionName | None, Field(description="Search only this part. Leave out for all")
        ] = None,
        limit: Limit = 5,
    ) -> list[Passage]:
        """Search learning techniques, research papers and grammar notes. Not for single words."""
        with context.sessions() as session:
            found = search(
                session,
                context.embedder,
                query,
                language=language,
                collections=[Collection(collection)] if collection else list(Collection),
                limit=limit,
            )
            return [
                Passage(
                    collection=document.collection,  # pyright: ignore[reportArgumentType]
                    key=document.key,
                    title=document.title,
                    level=document.level,
                    text=document.text,
                    sources=[Citation.of(s) for s in context.research.sources_of(document)],
                )
                for document in found
            ]

    @tool
    def coach_list_grammar(language: Language, level: Level | None = None) -> list[GrammarTopic]:
        """List the grammar topics that have a note, easiest first."""
        with context.sessions() as session:
            return [
                GrammarTopic(key=note.key, title=note.title, level=note.level or "")
                for note in knowledge.list_grammar(session, language)
                if level in (None, note.level)
            ]

    @tool
    def coach_get_grammar_point(
        language: Language, key: Annotated[str, Field(description="From coach_list_grammar")]
    ) -> GrammarNote:
        """Read the full note on one grammar topic: the rule, examples and common mistakes."""
        with context.sessions() as session:
            note = knowledge.get_grammar_note(session, language, key)
            return GrammarNote(
                key=note.key, title=note.title, level=note.level or "", text=note.text
            )

    # --- For the person using an outside app ----------------------------------------------

    @server.resource("coach://grammar/{language}/{key}", mime_type="text/markdown")
    def grammar_note(language: str, key: str) -> str:
        """One grammar note."""
        with context.sessions() as session:
            note = knowledge.get_grammar_note(session, language, key)
            return f"# {note.title}\n\n{note.text}"

    @server.prompt()
    def practice_session(language: str) -> str:
        """Review your due words in a short conversation."""
        return (
            f"Run a short practice session with me in the language {language!r}.\n"
            "1. Get my profile and 5 words to practise.\n"
            "2. For each word, show me an example sentence with the word left out and its "
            "translation. Wait for my answer before moving on.\n"
            "3. Tell me if I'm right. If not, explain briefly."
        )

    return server
