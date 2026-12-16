"""The MCP server.

Each server belongs to one learner, chosen by the app when it starts. No tool takes a learner
ID, so a model can't read or change anyone else's data. Agents also get a server with only the
tools their job needs.
"""

import functools
from collections.abc import Callable
from collections.abc import Collection as AnyCollection
from typing import Annotated, Any

from fsrs import Rating
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceNotFoundError, ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session

from coach import __version__
from coach.context import AppContext
from coach.db.models import Lexeme
from coach.mcp_server.schemas import (
    Citation,
    ExampleSentence,
    GrammarNote,
    GrammarResult,
    GrammarTopic,
    Level,
    Mistake,
    Passage,
    PastAnswer,
    PracticeWords,
    Profile,
    Recall,
    Recorded,
    Reviewed,
    WeakSpot,
    Word,
    WordResult,
)
from coach.rag.index import KNOWLEDGE, Collection
from coach.rag.search import search
from coach.services import knowledge, learners, practice, progress, vocabulary
from coach.services.errors import NotFoundError, NotReadyError
from coach.services.model_settings import AgentRole

READ_TOOLS = frozenset(
    {
        "coach_get_profile",
        "coach_get_practice_words",
        "coach_get_history",
        "coach_search_vocabulary",
        "coach_find_sentences",
        "coach_search_knowledge",
        "coach_list_grammar",
        "coach_get_grammar_point",
    }
)
WRITE_TOOLS = frozenset({"coach_review_word", "coach_record_result"})

# What each agent may use. A tool that isn't listed doesn't exist on that agent's server.
AGENT_TOOLS = {
    AgentRole.LEARNING: frozenset(
        {
            "coach_get_profile",
            "coach_get_practice_words",
            "coach_get_history",
            "coach_list_grammar",
        }
    ),
    AgentRole.RETRIEVAL: frozenset({"coach_search_knowledge", "coach_get_grammar_point"}),
    AgentRole.GENERATION: frozenset({"coach_find_sentences"}),
    AgentRole.EVALUATION: frozenset({"coach_get_grammar_point", "coach_record_result"}),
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

coach_get_profile has their level and weak grammar. Use coach_search_vocabulary for single words,
and coach_search_knowledge for grammar, learning techniques and research. Look up several things
at once when you can."""

type Language = Annotated[str, Field(description='Code of a language being learned, like "es"')]
type Limit = Annotated[int, Field(ge=1, le=20)]


def create_server(
    context: AppContext, learner_id: int, allowed: AnyCollection[str] = READ_TOOLS
) -> MCPServer:
    """Build a server for one learner with only the allowed tools."""
    with context.sessions() as session:
        learning = [row.language for row in learners.get_learner(session, learner_id).languages]
    server = MCPServer(
        "language_coach_mcp",
        title="Language Coach",
        version=__version__,
        instructions=INSTRUCTIONS.format(languages=", ".join(map(context.describe, learning))),
        log_level="WARNING",
    )

    def tool(title: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Add a tool if it's allowed. Expected failures reach the model as advice."""

        def register(function: Callable[..., Any]) -> Callable[..., Any]:
            name = getattr(function, "__name__", "")

            @functools.wraps(function)
            def safe(*args: Any, **kwargs: Any) -> Any:
                try:
                    return function(*args, **kwargs)
                except (NotFoundError, NotReadyError) as error:
                    raise ToolError(str(error)) from error

            if name in allowed:
                annotations = ToolAnnotations(
                    read_only_hint=name in READ_TOOLS,
                    destructive_hint=False,  # the writing tools only add to the history
                    idempotent_hint=name in READ_TOOLS,
                    open_world_hint=False,
                )
                server.add_tool(safe, name=name, title=title, annotations=annotations)
            return function

        return register

    def check_language(session: Session, language: str) -> None:
        learner = learners.get_learner(session, learner_id)
        codes = [row.language for row in learner.languages]
        if language not in codes:
            raise NotFoundError(
                f"{learner.name} isn't learning {language!r}. Use one of: {', '.join(codes)}"
            )

    def get_word(session: Session, word_id: int) -> Lexeme:
        word = session.get(Lexeme, word_id)
        if word is None:
            raise NotFoundError(
                f"There is no word with ID {word_id}. Find IDs with coach_search_vocabulary."
            )
        check_language(session, word.language)
        return word

    # --- The learner -----------------------------------------------------------------

    @tool("Learner profile")
    def coach_get_profile(language: Language) -> Profile:
        """Get the learner's level, word counts and weak grammar in one language."""
        with context.sessions() as session:
            check_language(session, language)
            learner = learners.get_learner(session, learner_id)
            counts = vocabulary.count_words(session, learner_id, language)
            return Profile(
                name=learner.name,
                language=language,
                level=next(r.cefr_level for r in learner.languages if r.language == language),
                words_learning=counts["learning"],
                words_known=counts["known"],
                words_due=vocabulary.count_due(session, learner_id, language),
                weak_grammar=[
                    WeakSpot(
                        key=row.grammar_point.key,
                        title=row.grammar_point.title,
                        level=row.grammar_point.cefr_level,
                        mastery=round(row.mastery, 2),
                    )
                    for row in progress.weak_grammar(session, learner_id, language)
                ],
            )

    @tool("Words to practise")
    def coach_get_practice_words(language: Language, limit: Limit = 10) -> PracticeWords:
        """Get the words to practise now: those due for review, then new ones to fill the list."""
        with context.sessions() as session:
            check_language(session, language)
            due = vocabulary.due_words(session, learner_id, language, limit)
            new = vocabulary.suggest_new_words(session, learner_id, language, limit - len(due))
            return PracticeWords(
                due=[Word.of(row.lexeme) for row in due], new=[Word.of(row) for row in new]
            )

    @tool("Past answers")
    def coach_get_history(language: Language, limit: Limit = 10) -> list[PastAnswer]:
        """Get the learner's latest answers with scores and mistakes, newest first."""
        with context.sessions() as session:
            check_language(session, language)
            keys = {point.id: point.key for point in knowledge.list_grammar(session, language)}
            attempts = progress.history(session, learner_id, language, limit)
            return [PastAnswer.of(attempt, keys) for attempt in attempts]

    # --- Words -----------------------------------------------------------------------

    @tool("Look up words")
    def coach_search_vocabulary(
        language: Language,
        query: Annotated[
            str,
            Field(
                min_length=1,
                max_length=100,
                description="A word in any form, or its English meaning",
            ),
        ],
        limit: Limit = 5,
    ) -> list[Word]:
        """Look up single words. Falls back to words with a similar meaning."""
        with context.sessions() as session:
            check_language(session, language)
            found = knowledge.find_words(session, language, query, limit)
            if not found:
                similar = search(
                    session,
                    context.embedder,
                    query,
                    languages=[language],
                    collections=[Collection.VOCABULARY],
                    limit=limit,
                )
                found = knowledge.words_for(session, similar)
            return [Word.of(lexeme) for lexeme in found]

    @tool("Example sentences")
    def coach_find_sentences(word_id: int, limit: Limit = 5) -> list[ExampleSentence]:
        """Get real sentences that use a word, easiest first, with translations."""
        with context.sessions() as session:
            get_word(session, word_id)
            return [
                ExampleSentence(
                    text=sentence.text,
                    translation=sentence.translation,
                    source=f"https://tatoeba.org/sentences/show/{sentence.tatoeba_id}",
                )
                for sentence in knowledge.find_sentences(session, word_id, limit)
            ]

    # --- Knowledge ------------------------------------------------------------------

    @tool("Search grammar and research")
    def coach_search_knowledge(
        query: Annotated[str, Field(min_length=1, max_length=500)],
        language: Annotated[
            str | None, Field(description="Also search this language's grammar notes")
        ] = None,
        collection: Annotated[
            Collection | None, Field(description="Search only this part. Leave out for all")
        ] = None,
        limit: Limit = 5,
    ) -> list[Passage]:
        """Search learning techniques, research papers and grammar notes. Not for single words."""
        with context.sessions() as session:
            if language:
                check_language(session, language)
            found = search(
                session,
                context.embedder,
                query,
                languages=[language] if language else [],
                collections=[collection] if collection else KNOWLEDGE,
                limit=limit,
            )
            sources = knowledge.sources_for(session, found)
            return [
                Passage(
                    collection=Collection(passage.document.collection),
                    key=passage.document.key,
                    title=passage.document.title,
                    level=passage.document.cefr_level,
                    text=passage.document.text,
                    sources=[Citation.of(s) for s in sources.get(passage.document.id, [])],
                )
                for passage in found
            ]

    @tool("List grammar topics")
    def coach_list_grammar(
        language: Language, level: Annotated[Level | None, Field(description="CEFR level")] = None
    ) -> list[GrammarTopic]:
        """List the grammar topics that have a note, easiest first."""
        with context.sessions() as session:
            check_language(session, language)
            return [
                GrammarTopic(key=point.key, title=point.title, level=point.cefr_level)
                for point in knowledge.list_grammar(session, language)
                if level in (None, point.cefr_level)
            ]

    @tool("Read a grammar note")
    def coach_get_grammar_point(
        language: Language, key: Annotated[str, Field(description="From coach_list_grammar")]
    ) -> GrammarNote:
        """Read the full note on one grammar topic: the rule, examples and common mistakes."""
        with context.sessions() as session:
            check_language(session, language)
            note = knowledge.get_grammar_note(session, language, key)
            return GrammarNote(
                key=note.key, title=note.title, level=note.cefr_level or "", text=note.text
            )

    # --- Saving progress --------------------------------------------------------------

    @tool("Review a word")
    def coach_review_word(word_id: int, recall: Recall) -> Reviewed:
        """Save how well the learner just remembered a word, and schedule its next review."""
        with context.sessions.begin() as session:
            word = get_word(session, word_id)
            row = vocabulary.review_word(session, learner_id, word_id, RATINGS[recall])
            return Reviewed(word=word.lemma, next_review=row.due)

    @tool("Record an exercise result")
    def coach_record_result(
        exercise_id: int,
        answer: Annotated[str, Field(description="What the learner wrote")],
        score: Annotated[float, Field(ge=0, le=1)],
        feedback: str = "",
        mistakes: list[Mistake] | None = None,
        words: list[WordResult] | None = None,
        grammar: list[GrammarResult] | None = None,
    ) -> Recorded:
        """Save the result of an exercise and update the words and grammar it practised."""
        with context.sessions.begin() as session:
            exercise = practice.get_exercise(session, learner_id, exercise_id)
            ids = {p.key: p.id for p in knowledge.list_grammar(session, exercise.language)}

            def grammar_id(key: str) -> int:
                if key not in ids:
                    raise NotFoundError(
                        f"There is no grammar topic {key!r}. Find keys with coach_list_grammar."
                    )
                return ids[key]

            practice.record_attempt(
                session,
                learner_id,
                exercise_id,
                answer={"text": answer},
                score=score,
                feedback=feedback,
                mistakes=[
                    practice.NewMistake(
                        **mistake.model_dump(exclude={"grammar_key"}),
                        grammar_point_id=grammar_id(mistake.grammar_key)
                        if mistake.grammar_key
                        else None,
                    )
                    for mistake in mistakes or []
                ],
                word_ratings={
                    get_word(session, item.word_id).id: RATINGS[item.recall] for item in words or []
                },
                grammar_scores={grammar_id(item.grammar_key): item.score for item in grammar or []},
            )
            return Recorded()

    # --- Resources and prompts: for the person using an outside app ---------------------

    @server.resource("coach://profile", mime_type="application/json")
    def profile() -> dict[str, Any]:
        """Who is learning, and which languages."""
        with context.sessions() as session:
            learner = learners.get_learner(session, learner_id)
            return {
                "name": learner.name,
                "languages": [
                    {"language": row.language, "level": row.cefr_level} for row in learner.languages
                ],
            }

    @server.resource("coach://techniques", mime_type="application/json")
    def techniques() -> list[dict[str, Any]]:
        """The ten learning techniques, why they work, and the research behind them."""
        with context.sessions() as session:
            return [
                {
                    "key": technique.key,
                    "name": technique.name,
                    "what": technique.what,
                    "why": technique.why,
                    "sources": [
                        {"paper": Citation.of(source).paper, "url": source.url}
                        for source in technique.sources
                    ],
                }
                for technique in knowledge.list_techniques(session)
            ]

    @server.resource("coach://grammar/{language}/{key}", mime_type="text/markdown")
    def grammar_note(language: str, key: str) -> str:
        """One grammar note."""
        with context.sessions() as session:
            try:
                note = knowledge.get_grammar_note(session, language, key)
            except NotFoundError as error:
                raise ResourceNotFoundError(str(error)) from error
            return f"# {note.title}\n\n{note.text}"

    @server.prompt(title="Practice session")
    def practice_session(language: str) -> str:
        """Review your due words in a short conversation."""
        lines = [
            f"Run a short {context.describe(language)} practice session with me.",
            "1. Get my profile and 5 words to practise.",
            "2. For each word, show me an example sentence with the word left out and its "
            "translation. Wait for my answer before moving on.",
            "3. Tell me if I'm right. If not, explain briefly.",
        ]
        if "coach_review_word" in allowed:
            lines.append("4. After each answer, save how well I remembered the word.")
        return "\n".join(lines)

    @server.prompt(title="Explain a technique")
    def explain_technique(technique: str) -> str:
        """Learn why a learning technique works, with its research."""
        return (
            f"Search the Language Coach knowledge base for “{technique}”. Explain in plain words "
            "what it is, why it works and how I can use it this week. Name the papers you used."
        )

    return server
