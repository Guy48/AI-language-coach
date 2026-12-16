"""The exercises on offer. Adding one mostly means adding an entry here."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExerciseType:
    key: str
    name: str
    summary: str
    # Keys of the techniques it is built on, most important first.
    techniques: tuple[str, ...]
    # What the Generation agent is asked to write. Empty when code makes the exercise.
    brief: str = ""

    @property
    def uses_agents(self) -> bool:
        return bool(self.brief)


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
    brief=(
        "intro: explain the rule in at most 80 plain English words, with one example that is "
        "not used in the tasks.\n"
        "tasks: 4 short English sentences to translate, easiest first. Every translation must "
        "need the rule. In `answers`, give each correct translation a learner might write, the "
        "most natural first."
    ),
)

CATALOG = {exercise.key: exercise for exercise in (WORD_REVIEW, GRAMMAR_PRACTICE)}
