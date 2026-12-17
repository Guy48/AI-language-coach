"""The format that every exercise and its result share."""

from pydantic import BaseModel, Field

from coach.mcp_server.schemas import Recall


class Task(BaseModel):
    prompt: str
    # Help that doesn't give the answer away, such as a translation.
    hint: str = ""
    # Accepted answers, the best first. They stay on the server until the learner has answered.
    answers: list[str]
    word_id: int | None = None


class Content(BaseModel):
    """An exercise as it is saved."""

    # The name of the grammar topic, if it's about one.
    title: str = ""
    # What the learner reads first: a grammar note, a text, or what to do.
    intro: str
    tasks: list[Task]
    # The key of a grammar topic, or an everyday theme.
    focus: str = ""
    grammar_key: str | None = None
    # Why the Learning agent picked this, in words for the learner.
    reason: str = ""
    tip: str = ""
    # The papers behind the tip.
    source_ids: list[str] = []


class Draft(BaseModel):
    """An exercise as the Generation agent writes it."""

    class DraftTask(BaseModel):
        question: str = Field(description="What the learner sees, in English")
        answers: list[str]

    intro: str = Field(description="The text to read. Empty when the app already has one")
    tasks: list[DraftTask]
    tip: str = Field(
        description="One English sentence on why practising this way works, from the research given"
    )
    source_ids: list[str] = Field(description="source_id of each paper the tip relies on")


class Verdict(BaseModel):
    """The result of one task."""

    # None means that nobody could judge it.
    correct: bool | None
    # What the answer should have been.
    expected: str
    explanation: str = ""
    category: str = "grammar"
    # How well the word was remembered, in a word review.
    recall: Recall | None = None
