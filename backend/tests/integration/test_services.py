"""What the API and the MCP server do with the database."""

from datetime import UTC, datetime, timedelta

import pytest
from fsrs import Rating
from sqlalchemy.orm import Session

from coach.services import knowledge, learners, practice, vocabulary
from coach.services.errors import NotFoundError

ANA, BETO = 1, 2
LONG_AGO = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def word_id(session: Session, word: str) -> int:
    [found] = knowledge.find_words(session, "eo", word, limit=1)
    return found.id


def test_intervals_grow_with_success_and_shrink_after_forgetting(session: Session):
    kato, now, gaps = word_id(session, "kato"), LONG_AGO, []
    for _ in range(3):
        word = vocabulary.review_word(session, ANA, kato, Rating.Easy, now)
        gaps.append(word.due - now)
        now = word.due
    assert gaps == sorted(gaps) and gaps[0] > timedelta(days=1)

    session.commit()  # the schedule has to survive being stored
    session.expire_all()
    word = vocabulary.review_word(session, ANA, kato, Rating.Again, now)
    assert word.due - now < timedelta(days=1)
    assert word.reviews == 4


def test_due_words_come_first_and_new_ones_are_the_most_common(session: Session):
    vocabulary.review_word(session, ANA, word_id(session, "domo"), Rating.Again, LONG_AGO)
    vocabulary.review_word(session, ANA, word_id(session, "kato"), Rating.Easy)
    [due] = vocabulary.due_words(session, ANA, "eo", limit=5)
    assert due.lexeme.lemma == "domo"
    assert vocabulary.count_words(session, ANA, "eo") == (2, 1)
    assert vocabulary.count_words(session, BETO, "eo") == (0, 0)
    new = vocabulary.suggest_new_words(session, ANA, "eo", limit=5)
    assert [word.lemma for word in new] == ["esti", "granda"]


def test_a_result_updates_words_grammar_and_history(session: Session):
    kato = word_id(session, "kato")
    content = {"focus": "plural", "grammar_key": "plural"}
    mistake = {"category": "grammar", "learner_text": "du kato", "correction": "du katoj"}

    def answer(score: float) -> None:
        exercise = practice.save_exercise(session, ANA, "eo", "grammar_practice", content)
        practice.record_result(
            session, ANA, exercise.id, score, [mistake], word_ratings={kato: Rating.Good}
        )

    answer(0)
    answer(0)
    assert practice.weak_grammar(session, ANA, "eo") == [], "two answers are too few"
    answer(0)
    [weak] = practice.weak_grammar(session, ANA, "eo")
    assert (weak.key, weak.attempts) == ("plural", 3)
    assert vocabulary.count_words(session, ANA, "eo")[0] == 1
    [latest, *_] = practice.history(session, ANA, "eo", limit=10)
    assert latest.mistakes == [mistake]
    for _ in range(4):
        answer(1)
    assert practice.weak_grammar(session, ANA, "eo") == []


def test_a_learner_cannot_answer_someone_elses_exercise(session: Session):
    exercise = practice.save_exercise(session, BETO, "eo", "word_review", {})
    with pytest.raises(NotFoundError):
        practice.record_result(session, ANA, exercise.id, 1)


def test_words_are_found_by_form_and_by_meaning(session: Session):
    found = {
        query: [word.lemma for word in knowledge.find_words(session, "eo", query, limit=5)]
        for query in ("katoj", "home", "be", "HOUSE ", "ous", "%")
    }
    assert found == {
        "katoj": ["kato"],
        "home": ["domo"],
        "be": ["esti"],
        "HOUSE ": ["domo"],
        "ous": [],
        "%": [],
    }


def test_a_level_can_be_changed_and_a_language_added(session: Session):
    learners.set_level(session, ANA, "eo", "B1")
    ana = learners.set_level(session, ANA, "ido", "A1")
    assert [(row.language, row.level) for row in ana.languages] == [("eo", "B1"), ("ido", "A1")]
    with pytest.raises(NotFoundError, match="Use one of: eo, ido"):
        learners.get_level(session, ANA, "fr")
