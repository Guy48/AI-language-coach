"""What the tools take and return. Models read the field descriptions."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from coach.db.models import Lexeme
from coach.rag.techniques import Source

Level = Literal["A1", "A2", "B1", "B2"]
Recall = Literal["again", "hard", "good", "easy"]
CollectionName = Literal["techniques", "research", "grammar"]


class WeakSpot(BaseModel):
    key: str
    title: str
    level: str
    mastery: float = Field(description="0 to 1")


class Profile(BaseModel):
    name: str
    level: str = Field(description="CEFR level")
    words_learning: int
    words_due: int = Field(description="Words to review now")
    weak_grammar: list[WeakSpot] = Field(description="Weakest first")


class Word(BaseModel):
    word_id: int = Field(description="Use this to refer to the word in other tools")
    word: str
    type: str
    meaning: str
    level: str

    @classmethod
    def of(cls, lexeme: Lexeme) -> "Word":
        return cls(
            word_id=lexeme.id,
            word=lexeme.lemma,
            type=lexeme.pos,
            meaning=lexeme.gloss,
            level=lexeme.level,
        )


class PracticeWords(BaseModel):
    due: list[Word] = Field(description="Being learned and due now, most overdue first")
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
    collection: CollectionName
    key: str
    title: str
    level: str | None = Field(description="CEFR level. Only grammar notes have one")
    text: str
    sources: list[Citation]


class Mistake(BaseModel):
    category: str = Field(description="Such as grammar, vocabulary or spelling")
    learner_text: str
    correction: str
    explanation: str = ""


class PastExercise(BaseModel):
    exercise: str
    focus: str = Field(description="The grammar topic or theme it was about")
    score: float | None = Field(description="0 to 1, or null if it was left unfinished")
    answered_at: datetime | None
    mistakes: list[Mistake]


class WordResult(BaseModel):
    word_id: int
    recall: Recall = Field(description="again means forgotten; the others mean remembered")


class Recorded(BaseModel):
    saved: Literal[True] = True
