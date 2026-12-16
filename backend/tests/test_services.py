from datetime import UTC, datetime, timedelta

import pytest
from fsrs import Rating, Scheduler
from sqlalchemy.orm import Session

from coach.db.models import GrammarPoint, LearnerGrammar, LearnerWord, Lexeme
from coach.services import learners, practice, progress, vocabulary
from coach.services.errors import NotFoundError
from coach.services.practice import NewMistake

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def learner_id(session: Session) -> int:
    return learners.create_learner(session, "Ana", ["es"]).id


@pytest.fixture
def words(session: Session) -> list[int]:
    lexemes = [
        Lexeme(language="es", lemma=lemma, pos="noun") for lemma in ("casa", "perro", "árbol")
    ]
    session.add_all(lexemes)
    session.flush()
    return [lexeme.id for lexeme in lexemes]


@pytest.fixture
def ser_estar(session: Session) -> int:
    point = GrammarPoint(language="es", key="ser-estar", title="Ser and estar", cefr_level="A2")
    session.add(point)
    session.flush()
    return point.id


def test_new_words_are_due_now_and_adding_twice_changes_nothing(session, learner_id, words):
    vocabulary.start_learning(session, learner_id, words, NOW)
    vocabulary.review_word(session, learner_id, words[0], Rating.Easy, NOW)
    vocabulary.start_learning(session, learner_id, words, NOW + timedelta(minutes=1))

    due = vocabulary.due_words(session, learner_id, "es", now=NOW + timedelta(minutes=1))
    assert [word.lexeme.lemma for word in due] == ["perro", "árbol"]
    assert vocabulary.count_words(session, learner_id, "es") == {"learning": 2, "known": 1}


def test_intervals_grow_with_success_and_shrink_after_forgetting(session, learner_id, words):
    scheduler = Scheduler(enable_fuzzing=False)
    now, gaps = NOW, []
    for _ in range(4):
        word = vocabulary.review_word(session, learner_id, words[0], Rating.Easy, now, scheduler)
        gaps.append(word.due - now)
        now = word.due
    assert gaps == sorted(gaps)
    assert gaps[0] >= timedelta(days=1)

    word = vocabulary.review_word(session, learner_id, words[0], Rating.Again, now, scheduler)
    assert word.due - now < timedelta(days=1)
    assert (word.reviews, word.lapses) == (5, 1)


def test_the_schedule_survives_a_round_trip_through_the_database(session, learner_id, words):
    vocabulary.review_word(session, learner_id, words[0], Rating.Good, NOW)
    session.commit()
    session.expire_all()
    word = session.get(LearnerWord, (learner_id, words[0]))
    assert word is not None
    assert word.last_review == NOW
    vocabulary.review_word(session, learner_id, words[0], Rating.Good, word.due)


def test_known_words_come_back_in_a_month_but_keep_real_history(session, learner_id, words):
    vocabulary.review_word(session, learner_id, words[1], Rating.Again, NOW)
    vocabulary.mark_known(session, learner_id, words[:2], NOW)

    known = session.get(LearnerWord, (learner_id, words[0]))
    reviewed = session.get(LearnerWord, (learner_id, words[1]))
    assert known is not None and reviewed is not None
    assert known.due == NOW + timedelta(days=30)
    assert reviewed.due < NOW + timedelta(days=1)


def test_unknown_words_are_rejected(session, learner_id):
    with pytest.raises(NotFoundError, match="no word with ID 999"):
        vocabulary.start_learning(session, learner_id, [999])


def test_recording_an_attempt_updates_everything_it_affects(session, learner_id, words, ser_estar):
    exercise = practice.save_exercise(session, learner_id, "es", "active_recall", {"cue": "house"})
    practice.record_attempt(
        session,
        learner_id,
        exercise.id,
        answer={"text": "la casa es aquí"},
        score=0.5,
        mistakes=[NewMistake("grammar", "es", "está", "Use estar for location", ser_estar)],
        word_ratings={words[0]: Rating.Good},
        grammar_scores={ser_estar: 0.0},
        now=NOW,
    )
    session.commit()
    session.expire_all()

    [attempt] = progress.history(session, learner_id, "es")
    assert attempt.exercise.content == {"cue": "house"}
    assert attempt.mistakes[0].correction == "está"
    word = session.get(LearnerWord, (learner_id, words[0]))
    grammar = session.get(LearnerGrammar, (learner_id, ser_estar))
    assert word is not None and word.reviews == 1
    assert grammar is not None and grammar.mastery == pytest.approx(0.35)


def test_weaknesses_need_repeated_evidence_and_clear_up(session, learner_id, ser_estar):
    exercise = practice.save_exercise(session, learner_id, "es", "pushed_output", {})

    def answer(score: float) -> None:
        practice.record_attempt(
            session,
            learner_id,
            exercise.id,
            answer={},
            score=score,
            grammar_scores={ser_estar: score},
        )

    answer(0)
    answer(0)
    assert progress.weak_grammar(session, learner_id, "es") == []
    answer(0)
    assert [w.grammar_point.key for w in progress.weak_grammar(session, learner_id, "es")] == [
        "ser-estar"
    ]
    for _ in range(4):
        answer(1)
    assert progress.weak_grammar(session, learner_id, "es") == []


def test_a_learner_cannot_answer_someone_elses_exercise(session, learner_id):
    other = learners.create_learner(session, "Beto", ["es"])
    exercise = practice.save_exercise(session, other.id, "es", "active_recall", {})
    with pytest.raises(NotFoundError):
        practice.record_attempt(session, learner_id, exercise.id, answer={}, score=1)


def test_scores_outside_the_range_are_rejected(session, learner_id):
    exercise = practice.save_exercise(session, learner_id, "es", "active_recall", {})
    with pytest.raises(ValueError, match="between 0 and 1"):
        practice.record_attempt(session, learner_id, exercise.id, answer={}, score=5)


def test_languages_are_kept_apart(session, learner_id, words):
    learners.add_language(session, learner_id, "fr")
    learners.add_language(session, learner_id, "fr")
    learner = learners.get_learner(session, learner_id)
    assert [row.language for row in learner.languages] == ["es", "fr"]

    maison = Lexeme(language="fr", lemma="maison", pos="noun")
    session.add(maison)
    session.flush()
    vocabulary.start_learning(session, learner_id, [*words, maison.id], NOW)
    french = practice.save_exercise(session, learner_id, "fr", "active_recall", {})
    practice.record_attempt(session, learner_id, french.id, answer={}, score=1)

    [due] = vocabulary.due_words(session, learner_id, "fr", now=NOW)
    assert due.lexeme.lemma == "maison"
    assert vocabulary.count_words(session, learner_id, "es") == {"learning": 3, "known": 0}
    assert progress.history(session, learner_id, "es") == []
    assert len(progress.history(session, learner_id, "fr")) == 1
