"""Word reviews, which code makes and grades by itself."""

from datetime import UTC, datetime

import pytest
from fsrs import Rating
from sqlalchemy import delete
from sqlalchemy.orm import Session

from coach.db.models import Lexeme, Sentence, SentenceWord, WordForm
from coach.exercises.content import Task
from coach.exercises.grading import grade
from coach.exercises.ready_made import other_forms, word_review
from coach.services import knowledge, vocabulary
from coach.services.errors import NotReadyError

ANA = 1
LONG_AGO = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def add_sentence(session: Session, word: str, text: str) -> int:
    """Returns the ID of the word."""
    [lexeme] = knowledge.find_words(session, "eo", word, limit=1)
    sentence = Sentence(text=text, translation="Translated.", tatoeba_id=9)
    session.add(sentence)
    session.flush()
    session.add(SentenceWord(lexeme_id=lexeme.id, sentence_id=sentence.id))
    session.flush()
    return lexeme.id


def test_each_word_is_left_out_of_a_real_sentence(session: Session):
    tasks = word_review(session, ANA, "eo", words=5).tasks
    assert [(task.prompt, task.answers) for task in tasks] == [
        ("Kato ____ granda.", ["estas"]),
        ("____ estas granda.", ["Kato"]),
        ("Kato estas ____.", ["granda"]),
    ]
    assert tasks[0].hint == "A cat is big.\nNew word: esti = to be"


def test_a_word_comes_back_in_another_sentence(session: Session):
    kato = add_sentence(session, "kato", "Mi havas katoj.")
    vocabulary.review_word(session, ANA, kato, Rating.Again, LONG_AGO)
    [due, *_] = word_review(session, ANA, "eo", words=5).tasks
    assert (due.prompt, due.answers) == ("Mi havas ____.", ["katoj"])
    assert due.hint == "Translated.\nMeaning: cat", "the word itself could be the answer"


@pytest.mark.parametrize("text", ["Domo estas domo.", "Jen 2domo.", "Jen sinjoro Domo."])
def test_a_sentence_needs_the_word_itself_exactly_once(session: Session, text: str):
    domo = add_sentence(session, "domo", text)
    assert domo not in [task.word_id for task in word_review(session, ANA, "eo", words=5).tasks]
    add_sentence(session, "domo", "Mi havas domon kaj domo.")
    [task] = [
        task for task in word_review(session, ANA, "eo", words=5).tasks if task.word_id == domo
    ]
    assert task.prompt == "Mi havas domon kaj ____."


def test_words_without_a_sentence_dont_block_the_ones_after_them(session: Session):
    def add_word(lemma: str, rank: int) -> None:
        word = Lexeme(
            language="eo", lemma=lemma, pos="noun", gloss=lemma, frequency_rank=rank, level="A1"
        )
        session.add(word)
        session.flush()
        session.add(WordForm(lexeme_id=word.id, form=lemma))
        session.flush()

    for number in range(20):
        add_word("senfrazo" + "o" * number, rank=10 + number)
    for rank, lemma in enumerate(("hundo", "birdo"), start=50):
        add_word(lemma, rank)
        add_sentence(session, lemma, f"Jen {lemma}.")
    answers = [task.answers for task in word_review(session, ANA, "eo", words=5).tasks]
    assert answers == [["estas"], ["Kato"], ["granda"], ["hundo"], ["birdo"]]
    assert len(word_review(session, ANA, "eo", words=4).tasks) == 4


def test_without_sentences_there_is_nothing_to_review(session: Session):
    session.execute(delete(SentenceWord))
    with pytest.raises(NotReadyError, match="no words to review yet"):
        word_review(session, ANA, "eo", words=5)


@pytest.mark.parametrize(
    ("lemma", "pos", "expected", "answer", "correct"),
    [
        # A conjugated verb and a German plural change their meaning with an accent
        ("hablar", "verb", "habló", "hablo", False),
        ("hablar", "verb", "hablo", "habló", False),
        ("Tochter", "noun", "Töchter", "Tochter", False),
        # French has two right spellings of some forms
        ("plaire", "verb", "plait", "plaît", True),
        ("plaire", "verb", "plaît", "plait", True),
        # The dictionary lists these as forms too, but they are the same word without its accent
        ("día", "noun", "día", "dia", True),
        ("oír", "verb", "oír", "oir", True),
        ("también", "adverb", "También", "tambien", True),
        ("solo", "adverb", "sólo", "solo", True),
    ],
)
def test_an_accent_only_matters_when_it_makes_another_form(
    session: Session, lemma: str, pos: str, expected: str, answer: str, correct: bool
):
    word = Lexeme(language="es", lemma=lemma, pos=pos, gloss="", frequency_rank=1, level="A1")
    session.add(word)
    session.flush()
    forms = {lemma.lower(), expected.lower(), answer.lower()}
    session.add_all(WordForm(lexeme_id=word.id, form=form) for form in forms)
    session.flush()

    task = Task(prompt="", answers=[expected], word_id=word.id)
    verdict = grade(task, answer, other_forms(session, word.id, expected))
    assert verdict and verdict.correct is correct
