"""The one format that every exercise and its result share."""

from pydantic import BaseModel, Field

from coach.mcp_server.schemas import Recall


class Task(BaseModel):
    """One thing to answer."""

    prompt: str
    # Help that doesn't give the answer away, such as a translation.
    hint: str = ""
    # Accepted answers, the best first. Kept on the server until the learner has answered.
    answers: list[str]
    word_id: int | None = None


class Content(BaseModel):
    intro: str = ""
    tasks: list[Task]
    grammar_key: str | None = None
    # Why the Learning agent picked this, in words for the learner.
    reason: str = ""
    tip: str = ""
    # The papers behind the tip.
    source_ids: list[str] = []


class Verdict(BaseModel):
    """The result of one task."""

    # None means it couldn't be checked, because the answer needs a model and none was available.
    correct: bool | None
    # What the answer should have been.
    expected: str
    explanation: str = ""
    category: str = "grammar"
    recall: Recall | None = None


class Draft(BaseModel):
    """What the Generation agent writes."""

    class DraftTask(BaseModel):
        english: str = Field(description="The English sentence to translate")
        answers: list[str] = Field(description="1 to 3 correct translations, most natural first")

    intro: str
    tasks: list[DraftTask]
    tip: str = Field(
        description="One English sentence on why practising this way works, from the research given"
    )
    source_ids: list[str] = Field(description="source_id of each paper the tip relies on")
