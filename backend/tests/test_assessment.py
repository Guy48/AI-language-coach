import random
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from coach.db.models import GrammarPoint, LearnerWord, Lexeme, WordForm
from coach.rag.index import Collection, NewDocument, prepare, replace_documents
from coach.services import learners, practice, progress, vocabulary
from coach.services.assessment import LEVELS, StartingTest, create_test, score_test
from tests.fake_language import FakeEmbedder

KINDS = ["word_review", "grammar_practice", "reading"]


@pytest.fixture
def learner_id(session: Session) -> int:
    """Someone learning a language with 20 words and 4 grammar notes at each level."""
    for level in LEVELS:
        for n in range(20):
            rank = LEVELS.index(level) * 20 + n + 1
            syllables = "".join(random.Random(rank).choices(["ka", "to", "mi", "ren", "sol"], k=3))
            lemma = f"{syllables}{chr(97 + n)}{level[0].lower()}{level[1]}"
            word = Lexeme(
                language="eo", lemma=lemma, pos="noun", frequency_rank=rank, cefr_level=level
            )
            session.add(word)
            session.flush()
            session.add(WordForm(lexeme_id=word.id, form=lemma))
    notes = []
    for level in LEVELS:
        for n in range(4):
            key = f"{level}-{n}"
            session.add(GrammarPoint(language="eo", key=key, title=key, cefr_level=level))
            text = f'Common mistake: as in "wrong {key}" for "x". The right form is "right {key}".'
            notes.append(NewDocument(key, key, text, level))
    embedder = FakeEmbedder()
    replace_documents(session, embedder, Collection.GRAMMAR, "eo", prepare(embedder, notes))
    return learners.create_learner(session, "Ana", ["eo"]).id


def take(session: Session, learner_id: int, words_to: str, grammar_to: str, guesses=False):
    """Answer as someone who knows every word and rule below the given levels."""
    test = create_test(session, "eo", random.Random(1))
    real = {
        row.lemma: row.cefr_level or "" for row in session.query(Lexeme).filter_by(language="eo")
    }
    known = {w: guesses or (w in real and real[w] < words_to) for w in test.words}
    choices = {
        q.key: next(o for o in q.options if o.startswith("right")) if q.key < grammar_to else None
        for q in test.questions
    }
    return score_test(session, learner_id, "eo", known, choices)


def test_the_test_covers_every_level_and_hides_invented_words(session: Session, learner_id: int):
    test: StartingTest = create_test(session, "eo", random.Random(1))
    real = {row.lemma for row in session.query(Lexeme)}
    assert len(set(test.words) & real) == 32
    assert 1 <= len(set(test.words) - real) <= 8
    assert [q.key[:2] for q in test.questions] == [level for level in LEVELS for _ in range(4)]
    assert {q.options[0].split()[0] for q in test.questions} == {"right", "wrong"}
    assert {q.meaning for q in test.questions} == {"x"}


@pytest.mark.parametrize(
    ("words_to", "grammar_to", "expected"),
    [
        ("A1", "A1", ("A1", "A1", "A1")),
        ("A2", "A2", ("A2", "A2", "A2")),
        ("B2", "B2", ("B2", "B2", "B2")),
        ("C1", "C1", ("B2", "B2", "B2")),
        ("B2", "A1", ("A2", "A1", "B2")),
    ],
)
def test_levels(session: Session, learner_id: int, words_to, grammar_to, expected):
    estimate = take(session, learner_id, words_to, grammar_to)
    assert (estimate.level, estimate.lowest, estimate.highest) == expected
    [learning] = learners.get_learner(session, learner_id).languages
    assert learning.cefr_level == expected[0]


def test_claiming_to_know_everything_gains_nothing(session: Session, learner_id: int):
    estimate = take(session, learner_id, "C1", "A1", guesses=True)
    assert estimate.level == "A1"
    assert vocabulary.count_words(session, learner_id, "eo") == {"learning": 0, "known": 0}


def test_the_result_shapes_what_comes_next(session: Session, learner_id: int):
    take(session, learner_id, "B1", "B1")
    assert vocabulary.count_words(session, learner_id, "eo") == {"learning": 0, "known": 16}
    suggested = vocabulary.suggest_new_words(session, learner_id, "eo", 5)
    assert {word.cefr_level for word in suggested} == {"B1"}, "easier words are skipped"
    tried = progress.practised_grammar(session, learner_id, "eo")
    assert len(tried) == 16
    assert tried[0].mastery < 0.5 < tried[-1].mastery


# --- Suggestions and activity -------------------------------------------------------------------


def answer(session: Session, learner_id: int, kind: str, when: datetime, key: str = "") -> None:
    exercise = practice.save_exercise(session, learner_id, "eo", kind, {"focus": key})
    point = session.query(GrammarPoint).filter_by(key="A1-0").one()
    scores = {point.id: 0.0} if key else {}
    practice.record_attempt(
        session, learner_id, exercise.id, answer={}, score=0, grammar_scores=scores, now=when
    )


def test_suggestions(session: Session, learner_id: int):
    now = datetime.now(UTC)

    def suggest() -> str:
        return progress.recommend(session, learner_id, "eo", KINDS)[0]

    assert suggest() == "word_review"
    answer(session, learner_id, "word_review", now - timedelta(hours=3))
    answer(session, learner_id, "grammar_practice", now - timedelta(hours=9))
    assert suggest() == "reading", "not tried yet"
    answer(session, learner_id, "reading", now)
    assert suggest() == "grammar_practice", "longest ago"

    for _ in range(3):
        answer(session, learner_id, "reading", now, key="A1-0")
    assert progress.recommend(session, learner_id, "eo", KINDS) == (
        "grammar_practice",
        "“A1-0” keeps causing mistakes.",
    )
    words = [word.id for word in vocabulary.suggest_new_words(session, learner_id, "eo", 6)]
    vocabulary.start_learning(session, learner_id, words)
    assert progress.recommend(session, learner_id, "eo", KINDS)[1].startswith("6 words")


def test_activity_counts_each_day(session: Session, learner_id: int):
    now = datetime.now().astimezone()
    today: date = now.date()
    for days_ago in (0, 0, 2, 40):
        answer(session, learner_id, "reading", now - timedelta(days=days_ago))
    activity = progress.daily_activity(session, learner_id, "eo", today, days=7)
    assert list(activity.values()) == [0, 0, 0, 0, 1, 0, 2]
    assert list(activity)[-1] == today


def test_known_words_come_back_for_review(session: Session, learner_id: int):
    take(session, learner_id, "A2", "A1")
    due = [row.due for row in session.query(LearnerWord)]
    assert due and min(due) > datetime.now(UTC) + timedelta(days=20)
