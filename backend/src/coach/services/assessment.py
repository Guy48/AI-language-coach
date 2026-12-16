"""A short starting test that estimates a learner's level. It works the same for every language.

Vocabulary: the learner says which words they know. Some are invented, which shows how much they
overestimate themselves. Grammar: they choose between a correct and an incorrect sentence, both
taken from the grammar notes.
"""

import random
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import Document, GrammarPoint, LearnerLanguage, Lexeme, WordForm
from coach.exercises.build import MISTAKE
from coach.rag.index import Collection
from coach.services import practice, vocabulary
from coach.services.errors import NotFoundError

# The levels we have words and notes for.
LEVELS = ("A1", "A2", "B1", "B2")
WORDS_PER_LEVEL = 8
INVENTED_WORDS = 8
QUESTIONS_PER_LEVEL = 4
# How much of a level someone must know to move past it.
ENOUGH_WORDS = 0.6
ENOUGH_GRAMMAR = 0.75
# Beyond this share of invented words "known", the answers say little about single words.
UNRELIABLE = 0.3


@dataclass(frozen=True)
class Question:
    key: str
    options: tuple[str, str]
    # What the right sentence means, when both could be right for different meanings.
    meaning: str


@dataclass(frozen=True)
class StartingTest:
    words: list[str]
    questions: list[Question]


@dataclass(frozen=True)
class Estimate:
    level: str
    # The vocabulary and grammar results, lowest first. They differ when the level is less sure.
    lowest: str
    highest: str


def create_test(session: Session, language: str, rng: random.Random) -> StartingTest:
    words = []
    for level in LEVELS:
        pool = session.scalars(
            select(Lexeme.lemma).where(
                Lexeme.language == language,
                Lexeme.frequency_rank.is_not(None),
                Lexeme.cefr_level == level,
                Lexeme.pos.in_(("noun", "verb", "adjective", "adverb")),
            )
        ).all()
        words += rng.sample(pool, min(WORDS_PER_LEVEL, len(pool)))
    words += _invent_words(session, language, rng)
    rng.shuffle(words)

    questions = []
    by_level: defaultdict[str, list[Question]] = defaultdict(list)
    for key, pair in _sentence_pairs(session, language).items():
        options = (pair.wrong, pair.right) if rng.random() < 0.5 else (pair.right, pair.wrong)
        by_level[pair.level].append(Question(key, options, pair.meaning))
    for level in LEVELS:
        pool = by_level[level]
        questions += rng.sample(pool, min(QUESTIONS_PER_LEVEL, len(pool)))
    return StartingTest(words, questions)


def score_test(
    session: Session,
    learner_id: int,
    language: str,
    known: Mapping[str, bool],
    choices: Mapping[str, str | None],
) -> Estimate:
    """Estimate the level and save what the answers show about words and grammar.

    `known` says which words the learner knows. `choices` has the sentence picked for each
    grammar topic, or None for "not sure".
    """
    learning = session.get(LearnerLanguage, (learner_id, language))
    if learning is None:
        raise NotFoundError(f"This learner isn't learning {language}")
    lexemes = {
        lexeme.lemma: lexeme
        for lexeme in session.scalars(
            select(Lexeme)
            .where(Lexeme.language == language, Lexeme.lemma.in_(known))
            .order_by(Lexeme.frequency_rank.desc())
        )
    }
    invented = [claimed for word, claimed in known.items() if word not in lexemes]
    guessing = sum(invented) / len(invented) if invented else 0.0

    claims: defaultdict[str, list[bool]] = defaultdict(list)
    for word, lexeme in lexemes.items():
        claims[lexeme.cefr_level or ""].append(known[word])
    word_level = _first_gap(
        {level: _without_guessing(sum(c) / len(c), guessing) for level, c in claims.items()},
        ENOUGH_WORDS,
    )

    pairs = _sentence_pairs(session, language)
    results = {key: choice == pairs[key].right for key, choice in choices.items() if key in pairs}
    right: defaultdict[str, list[bool]] = defaultdict(list)
    for key, correct in results.items():
        right[pairs[key].level].append(correct)
    grammar_level = _first_gap(
        {level: sum(r) / len(r) for level, r in right.items()}, ENOUGH_GRAMMAR
    )

    level = LEVELS[(word_level + grammar_level) // 2]
    learning.cefr_level = level
    if guessing <= UNRELIABLE:
        vocabulary.mark_known(
            session, learner_id, [lexeme.id for word, lexeme in lexemes.items() if known[word]]
        )
    for point in session.scalars(
        select(GrammarPoint).where(GrammarPoint.language == language, GrammarPoint.key.in_(results))
    ):
        practice.update_mastery(session, learner_id, point.id, float(results[point.key]))
    session.flush()
    low, high = sorted((word_level, grammar_level))
    return Estimate(level, LEVELS[low], LEVELS[high])


def _without_guessing(share: float, guessing: float) -> float:
    """The usual correction for yes/no vocabulary tests."""
    return 0.0 if guessing >= 1 else max(0.0, (share - guessing) / (1 - guessing))


def _first_gap(shares: Mapping[str, float], enough: float) -> int:
    """The first level that isn't mastered yet, which is the one to work on."""
    for index, level in enumerate(LEVELS):
        if shares.get(level, 0) < enough:
            return index
    return len(LEVELS) - 1


@dataclass(frozen=True)
class _Pair:
    wrong: str
    right: str
    meaning: str
    level: str


def _sentence_pairs(session: Session, language: str) -> dict[str, _Pair]:
    """The wrong and the right sentence from each grammar note that has them."""
    notes = session.scalars(
        select(Document).where(
            Document.collection == Collection.GRAMMAR, Document.language == language
        )
    )
    pairs = {}
    for note in notes:
        if match := MISTAKE.search(note.text):
            pairs[note.key] = _Pair(
                match["wrong"], match["right"], match["meaning"] or "", note.cefr_level or ""
            )
    return pairs


def _invent_words(session: Session, language: str, rng: random.Random) -> list[str]:
    """Words that look right but don't exist, made from letter patterns of real ones."""
    lemmas = session.scalars(
        select(Lexeme.lemma).where(Lexeme.language == language, Lexeme.pos != "interjection")
    ).all()
    following: defaultdict[str, list[str]] = defaultdict(list)
    for lemma in lemmas:
        letters = f"^^{lemma}$"
        for i in range(2, len(letters)):
            following[letters[i - 2 : i]].append(letters[i])

    invented: set[str] = set()
    for _ in range(5000):
        if len(invented) == INVENTED_WORDS:
            break
        word = "^^"
        while not word.endswith("$") and len(word) < 14:
            word += rng.choice(following[word[-2:]])
        word = word.strip("^$")
        exists = session.scalar(select(WordForm.form).where(WordForm.form == word).limit(1))
        if 5 <= len(word) <= 9 and not exists:
            invented.add(word)
    return sorted(invented)
