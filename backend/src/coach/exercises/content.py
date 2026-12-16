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
    # What it is about: the key of a grammar topic, or an everyday theme.
    focus: str = ""
    grammar_key: str | None = None
    # Why the Learning agent picked this, in words for the learner.
    reason: str = ""
    tip: str = ""
    # The papers behind the tip.
    source_ids: list[str] = []


class Fix(BaseModel):
    """One mistake in a longer text."""

    learner_text: str = Field(description="The wrong words, copied exactly")
    correction: str = Field(description="What those words should be")
    explanation: str = Field(description="One short English sentence that explains the rule")
    category: str = Field(description="grammar, vocabulary or spelling")


class Verdict(BaseModel):
    """The result of one task. For a longer text or a conversation, the result of all of it."""

    # None means it couldn't be checked, because the answer needs a model and none was available.
    correct: bool | None
    # What the answer should have been.
    expected: str
    explanation: str = ""
    category: str = "grammar"
    recall: Recall | None = None
    # Only for longer texts and conversations.
    fixes: list[Fix] = []
    # The numbers of the conversation goals that were reached.
    goals_reached: list[int] = []


class Draft(BaseModel):
    """What the Generation agent writes."""

    class DraftTask(BaseModel):
        question: str = Field(description="What the learner sees, in English")
        answers: list[str]

    intro: str
    tasks: list[DraftTask]
    tip: str = Field(
        description="One English sentence on why practising this way works, from the research given"
    )
    source_ids: list[str] = Field(description="source_id of each paper the tip relies on")
