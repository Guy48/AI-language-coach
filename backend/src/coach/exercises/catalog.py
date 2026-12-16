"""The exercises on offer. Adding one mostly means adding an entry here."""

from dataclasses import dataclass
from enum import StrEnum


class Style(StrEnum):
    """How the learner answers, which decides how it is shown and graded."""

    # Several short answers.
    QUESTIONS = "questions"
    # One longer text, written twice.
    WRITING = "writing"
    # A chat with a partner.
    CONVERSATION = "conversation"


@dataclass(frozen=True)
class ExerciseType:
    key: str
    name: str
    summary: str
    # Keys of the techniques it is built on, most important first.
    techniques: tuple[str, ...]
    style: Style = Style.QUESTIONS
    # What the Generation agent is asked to write. Empty when code makes the exercise.
    brief: str = ""
    # Teaches a grammar note. The others are about an everyday theme.
    teaches_grammar: bool = False
    # The introduction is a text to read in the language being learned.
    has_reading: bool = False
    task_count: tuple[int, int] = (3, 6)
    task_label: str = ""
    attempts: int = 1

    @property
    def uses_agents(self) -> bool:
        return bool(self.brief)

    @property
    def needs_model(self) -> bool:
        """Without a model there is nobody to talk to, or to read what you wrote."""
        return self.style is not Style.QUESTIONS

    @property
    def answers_in_language(self) -> bool:
        """Whether the example answers are in the language being learned, not in English."""
        return self.teaches_grammar or self.style is Style.WRITING


WORD_REVIEW = ExerciseType(
    key="word_review",
    name="Word review",
    summary="Type the missing words in real sentences.",
    techniques=(
        "spaced-repetition",
        "active-recall",
        "repeated-exposure-in-different-contexts",
    ),
)

GRAMMAR_PRACTICE = ExerciseType(
    key="grammar_practice",
    name="Grammar practice",
    summary="Read a short rule, then translate sentences that use it.",
    techniques=("explicit-instruction", "active-language-production", "corrective-feedback"),
    teaches_grammar=True,
    task_label="Translate: ",
    brief=(
        "intro: explain the rule in at most 80 plain English words, with one example that is "
        "not used in the tasks.\n"
        "tasks: 4 short English sentences to translate, easiest first. Every translation must "
        "need the rule. In `answers`, give each correct translation a learner might write, the "
        "most natural first."
    ),
)

READING = ExerciseType(
    key="reading",
    name="Read and understand",
    summary="Read a short text with words you're learning, then answer questions.",
    techniques=(
        "comprehensible-input",
        "repeated-exposure-in-different-contexts",
        "spaced-repetition",
    ),
    has_reading=True,
    brief=(
        "intro: a text of 60 to 100 words about the theme, in the language being learned. Use "
        "common words that suit the level, and as many of the given words as fit naturally. "
        "No title and no translation.\n"
        "tasks: 4 questions in English about the text, each answerable in a few words. In "
        "`answers`, give 1 to 3 short correct answers in English."
    ),
)

CONVERSATION = ExerciseType(
    key="conversation",
    name="Conversation",
    summary="Play out an everyday situation in a short chat.",
    techniques=("interactive-communication", "active-language-production", "corrective-feedback"),
    style=Style.CONVERSATION,
    task_count=(2, 4),
    brief=(
        "intro: in English, set the scene in at most 50 words: where the learner is, who they "
        "are talking to and what they want. Don't reveal any facts they have to find out.\n"
        "tasks: 3 goals in English that can only be reached by asking the other person, such as "
        "'Find out when the shop closes'. In `answers`, give the fact the other person knows, "
        "in English."
    ),
)

WRITING = ExerciseType(
    key="writing",
    name="Write and improve",
    summary="Write a short text, get feedback, then write it again.",
    techniques=("task-repetition", "active-language-production", "corrective-feedback"),
    style=Style.WRITING,
    task_count=(1, 1),
    attempts=2,
    brief=(
        "intro: in English, say in one or two sentences what to write about, and name two "
        "things to include.\n"
        "tasks: exactly 1. Its question is 'Write 3 to 6 sentences.' In `answers`, give one "
        "good example text in the language being learned, at the learner's level."
    ),
)

CATALOG = {
    exercise.key: exercise
    for exercise in (WORD_REVIEW, GRAMMAR_PRACTICE, READING, CONVERSATION, WRITING)
}
