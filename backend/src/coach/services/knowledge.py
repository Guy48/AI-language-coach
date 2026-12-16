"""Looking things up in the knowledge base."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from coach.db.models import (
    Document,
    GrammarPoint,
    InstalledLanguage,
    Lexeme,
    Sentence,
    SentenceWord,
    Source,
    Technique,
    WordForm,
)
from coach.languages.importers import tokenize
from coach.rag.index import Collection
from coach.rag.search import Passage
from coach.services.errors import NotFoundError


def installed_languages(session: Session) -> set[str]:
    return set(session.scalars(select(InstalledLanguage.language)))


def list_techniques(session: Session) -> list[Technique]:
    return list(
        session.scalars(
            select(Technique).order_by(Technique.number).options(selectinload(Technique.sources))
        )
    )


def sources_for(session: Session, passages: list[Passage]) -> dict[int, list[Source]]:
    """The papers to cite for each passage, by document ID."""
    techniques = {technique.key: technique.sources for technique in list_techniques(session)}
    cited = {}
    for document in (passage.document for passage in passages):
        if document.collection == Collection.TECHNIQUES:
            cited[document.id] = techniques[document.key]
        elif document.collection == Collection.RESEARCH:
            cited[document.id] = [session.get_one(Source, document.key)]
    return cited


def get_sources(session: Session, ids: list[str]) -> list[Source]:
    return list(session.scalars(select(Source).where(Source.id.in_(ids)).order_by(Source.year)))


def get_grammar_note(session: Session, language: str, key: str) -> Document:
    note = session.scalar(
        select(Document).where(
            Document.collection == Collection.GRAMMAR,
            Document.language == language,
            Document.key == key,
        )
    )
    if note is None:
        raise NotFoundError(f"There is no {language} grammar note called {key}")
    return note


def list_grammar(session: Session, language: str) -> list[GrammarPoint]:
    return list(
        session.scalars(
            select(GrammarPoint)
            .where(GrammarPoint.language == language)
            .order_by(GrammarPoint.cefr_level, GrammarPoint.key)
        )
    )


def find_words(session: Session, language: str, query: str, limit: int = 10) -> list[Lexeme]:
    """Look up a word by any of its forms or by its English meaning, most common first."""
    query = query.strip().lower()
    has_form = select(WordForm.lexeme_id).where(WordForm.form == query)
    # Wrapping both sides in separators matches "house" but not "greenhouse".
    meaning = func.lower("; " + Lexeme.gloss + ";")
    is_form = Lexeme.id.in_(has_form)
    return list(
        session.scalars(
            select(Lexeme)
            .where(
                Lexeme.language == language,
                Lexeme.frequency_rank.is_not(None),
                or_(
                    is_form,
                    meaning.contains(f"; {query};", autoescape=True),
                    meaning.contains(f"; to {query};", autoescape=True),
                ),
            )
            .order_by(is_form.desc(), Lexeme.frequency_rank)
            .limit(limit)
        )
    )


def words_for(session: Session, passages: list[Passage]) -> list[Lexeme]:
    """The words behind vocabulary search results, in the same order."""
    words = []
    for document in (passage.document for passage in passages):
        lemma, _, pos = document.key.rpartition("-")
        words.append(
            session.scalar(
                select(Lexeme).where(
                    Lexeme.language == document.language, Lexeme.lemma == lemma, Lexeme.pos == pos
                )
            )
        )
    return [word for word in words if word]


def find_sentences(session: Session, lexeme_id: int, limit: int = 5) -> list[Sentence]:
    """Example sentences for a word, easiest first."""
    return list(
        session.scalars(
            select(Sentence)
            .join(SentenceWord, SentenceWord.sentence_id == Sentence.id)
            .where(SentenceWord.lexeme_id == lexeme_id)
            .order_by(Sentence.id)  # stored from easiest to hardest
            .limit(limit)
        )
    )


def known_share(session: Session, language: str, text: str) -> float:
    """How much of a text is made of this language's common words, from 0 to 1."""
    tokens = tokenize(text)
    if not tokens:
        return 0
    known = set(
        session.scalars(
            select(WordForm.form)
            .join(Lexeme, Lexeme.id == WordForm.lexeme_id)
            .where(Lexeme.language == language, WordForm.form.in_(set(tokens)))
        )
    )
    return sum(token in known for token in tokens) / len(tokens)
