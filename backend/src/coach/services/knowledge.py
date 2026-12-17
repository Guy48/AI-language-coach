"""Reading words, sentences and grammar notes."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from coach.db.models import Document, Lexeme, Sentence, SentenceWord, WordForm
from coach.languages.importers import tokenize
from coach.rag.index import Collection
from coach.services.errors import NotFoundError


def installed_languages(session: Session) -> set[str]:
    return set(session.scalars(select(Lexeme.language).distinct()))


def list_grammar(session: Session, language: str) -> list[Document]:
    """Every grammar note, easiest first."""
    return list(
        session.scalars(
            select(Document)
            .where(Document.collection == Collection.GRAMMAR, Document.language == language)
            .order_by(Document.level, Document.key)
        )
    )


def get_grammar_note(session: Session, language: str, key: str) -> Document:
    for note in list_grammar(session, language):
        if note.key == key:
            return note
    raise NotFoundError(f"There is no grammar topic {key!r}. Find keys with coach_list_grammar.")


def find_words(session: Session, language: str, query: str, limit: int) -> list[Lexeme]:
    """Look up a word by any of its forms or by its English meaning, most common first."""
    query = query.strip().lower()
    is_form = Lexeme.id.in_(select(WordForm.lexeme_id).where(WordForm.form == query))
    # The separators make "house" match, but not "greenhouse".
    meanings = func.lower("; " + Lexeme.gloss + ";")
    return list(
        session.scalars(
            select(Lexeme)
            .where(
                Lexeme.language == language,
                or_(
                    is_form,
                    meanings.contains(f"; {query};", autoescape=True),
                    meanings.contains(f"; to {query};", autoescape=True),
                ),
            )
            .order_by(is_form.desc(), Lexeme.frequency_rank)
            .limit(limit)
        )
    )


def find_sentences(session: Session, lexeme_id: int, limit: int | None = None) -> list[Sentence]:
    """Example sentences for a word, easiest first."""
    return list(
        session.scalars(
            select(Sentence)
            .join(SentenceWord, SentenceWord.sentence_id == Sentence.id)
            .where(SentenceWord.lexeme_id == lexeme_id)
            .order_by(Sentence.id)  # they were stored from easiest to hardest
            .limit(limit)
        )
    )


def split_by_known(session: Session, language: str, text: str) -> tuple[list[str], list[str]]:
    """The words of a text that are among this language's common words, and the others."""
    forms = (
        select(WordForm.form)
        .join(Lexeme, Lexeme.id == WordForm.lexeme_id)
        .where(Lexeme.language == language)
    )
    joined = or_(WordForm.form.contains("'"), WordForm.form.contains("-"))
    words = tokenize(text, set(session.scalars(forms.where(joined))))
    common = set(session.scalars(forms.where(WordForm.form.in_(words))))
    known = [word for word in words if word in common]
    return known, [word for word in words if word not in common]
