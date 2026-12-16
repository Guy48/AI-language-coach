"""What the tools return. Field descriptions are part of what a model reads."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from coach.db.models import Attempt, Lexeme, Source
from coach.rag.index import Collection

type Level = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


class WeakSpot(BaseModel):
    key: str
    title: str
    level: str
    mastery: float = Field(description="0 to 1. Below 0.6 after several tries counts as weak")


class Profile(BaseModel):
    name: str
    language: str
    level: str | None = Field(description="Estimated CEFR level, or null before the assessment")
    words_learning: int
    words_known: int
    words_due: int = Field(description="Words to review now")
    weak_grammar: list[WeakSpot]


class Word(BaseModel):
    word_id: int = Field(description="Use this to refer to the word in other tools")
    word: str
    type: str
    meaning: str
    level: str | None

    @classmethod
    def of(cls, lexeme: Lexeme) -> "Word":
        return cls(
            word_id=lexeme.id,
            word=lexeme.lemma,
            type=lexeme.pos,
            meaning=lexeme.gloss,
            level=lexeme.cefr_level,
        )


class PracticeWords(BaseModel):
    due: list[Word] = Field(description="Already being learned and due now, most overdue first")
    new: list[Word] = Field(description="Not met yet. Fills the list when few words are due")


class ExampleSentence(BaseModel):
    text: str
    translation: str
    source: str


class GrammarTopic(BaseModel):
    key: str
    title: str
    level: str


class GrammarNote(GrammarTopic):
    text: str


class Citation(BaseModel):
    source_id: str = Field(description="Cite papers by this ID. Never write links yourself")
    paper: str

    @classmethod
    def of(cls, source: Source) -> "Citation":
        return cls(source_id=source.id, paper=f"{source.authors} ({source.year}). {source.title}")


class Passage(BaseModel):
    collection: Collection
    key: str
    title: str
    level: str | None = Field(description="CEFR level. Only grammar notes have one")
    text: str
    sources: list[Citation]


class Mistake(BaseModel):
    category: str = Field(max_length=50, description="Such as grammar, vocabulary or spelling")
    learner_text: str
    correction: str
    explanation: str = ""
    grammar_key: str | None = Field(None, description="The grammar topic it belongs to, if any")


class PastAnswer(BaseModel):
    exercise: str
    focus: str = Field(description="The grammar topic or theme it was about")
    score: float
    feedback: str
    answered_at: datetime
    mistakes: list[Mistake]

    @classmethod
    def of(cls, attempt: Attempt, grammar_keys: dict[int, str]) -> "PastAnswer":
        return cls(
            exercise=attempt.exercise.type,
            focus=attempt.exercise.content.get("focus", ""),
            score=attempt.score,
            feedback=attempt.feedback,
            answered_at=attempt.created_at,
            mistakes=[
                Mistake(
                    category=mistake.category,
                    learner_text=mistake.learner_text,
                    correction=mistake.correction,
                    explanation=mistake.explanation,
                    grammar_key=grammar_keys.get(mistake.grammar_point_id or 0),
                )
                for mistake in attempt.mistakes
            ],
        )


type Recall = Literal["again", "hard", "good", "easy"]


class WordResult(BaseModel):
    word_id: int
    recall: Recall = Field(description="again means forgotten; the others mean remembered")


class GrammarResult(BaseModel):
    grammar_key: str
    score: float = Field(ge=0, le=1)


class Recorded(BaseModel):
    saved: Literal[True] = True


class Reviewed(BaseModel):
    word: str
    next_review: datetime
