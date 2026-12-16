"""The starting test, and how the learner is doing."""

import random
from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from coach.api.dependencies import Context
from coach.db.models import Attempt, LearnerLanguage
from coach.exercises.catalog import CATALOG
from coach.services import assessment, knowledge, learners, progress, vocabulary
from coach.services.errors import NotFoundError, NotReadyError

router = APIRouter(tags=["progress"])


class QuestionOut(BaseModel):
    key: str
    options: list[str]
    meaning: str


class TestOut(BaseModel):
    words: list[str]
    questions: list[QuestionOut]


class TestIn(BaseModel):
    # Whether the learner knows each word.
    words: dict[str, bool] = Field(max_length=100)
    # The sentence chosen for each question, or null for "not sure".
    choices: dict[str, str | None] = Field(max_length=100)


class EstimateOut(BaseModel):
    level: str
    lowest: str
    highest: str


class WordCounts(BaseModel):
    learning: int
    known: int
    due: int


class GrammarOut(BaseModel):
    key: str
    title: str
    level: str
    mastery: float
    attempts: int


class RecentOut(BaseModel):
    exercise: str
    focus: str
    score: float
    mistakes: int
    answered_at: datetime


class DayOut(BaseModel):
    day: date
    exercises: int


class SuggestionOut(BaseModel):
    type: str
    reason: str


class ProgressOut(BaseModel):
    level: str | None
    words: WordCounts
    grammar: list[GrammarOut]
    recent: list[RecentOut]
    activity: list[DayOut]
    suggestion: SuggestionOut


@router.get("/learners/{learner_id}/languages/{language}/test")
def get_test(learner_id: int, language: str, context: Context) -> TestOut:
    """Make a starting test. Every test is different."""
    with context.sessions() as session:
        _check_ready(session, learner_id, language)
        test = assessment.create_test(session, language, random.Random())
    return TestOut(
        words=test.words,
        questions=[
            QuestionOut(key=question.key, options=list(question.options), meaning=question.meaning)
            for question in test.questions
        ],
    )


@router.post("/learners/{learner_id}/languages/{language}/test")
def score_test(learner_id: int, language: str, body: TestIn, context: Context) -> EstimateOut:
    with context.sessions.begin() as session:
        _check_ready(session, learner_id, language)
        estimate = assessment.score_test(session, learner_id, language, body.words, body.choices)
    return EstimateOut(**vars(estimate))


@router.get("/learners/{learner_id}/languages/{language}/progress")
def get_progress(learner_id: int, language: str, context: Context) -> ProgressOut:
    with context.sessions() as session:
        learning = _check_ready(session, learner_id, language)
        topics = {point.key: point.title for point in knowledge.list_grammar(session, language)}
        counts = vocabulary.count_words(session, learner_id, language)
        kind, reason = progress.recommend(session, learner_id, language, list(CATALOG))
        today = datetime.now().astimezone().date()
        activity = progress.daily_activity(session, learner_id, language, today)
        return ProgressOut(
            level=learning.cefr_level,
            words=WordCounts(**counts, due=vocabulary.count_due(session, learner_id, language)),
            grammar=[
                GrammarOut(
                    key=row.grammar_point.key,
                    title=row.grammar_point.title,
                    level=row.grammar_point.cefr_level,
                    mastery=row.mastery,
                    attempts=row.attempts,
                )
                for row in progress.practised_grammar(session, learner_id, language)
            ],
            recent=[
                _to_recent(attempt, topics)
                for attempt in progress.history(session, learner_id, language, limit=10)
            ],
            activity=[DayOut(day=day, exercises=count) for day, count in activity.items()],
            suggestion=SuggestionOut(type=kind, reason=reason),
        )


def _check_ready(session: Session, learner_id: int, language: str) -> LearnerLanguage:
    learner = learners.get_learner(session, learner_id)
    for row in learner.languages:
        if row.language == language:
            if language not in knowledge.installed_languages(session):
                raise NotReadyError("Download this language's materials first.")
            return row
    raise NotFoundError(f"{learner.name} isn't learning {language}")


def _to_recent(attempt: Attempt, topics: dict[str, str]) -> RecentOut:
    content = attempt.exercise.content
    focus = content.get("focus") or content.get("grammar_key") or ""
    return RecentOut(
        exercise=CATALOG[attempt.exercise.type].name,
        focus=topics.get(focus, focus),
        score=attempt.score,
        mistakes=len(attempt.mistakes),
        answered_at=attempt.created_at,
    )
