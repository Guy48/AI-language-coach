"""The exercises on offer. Adding one mostly means adding an entry here."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExerciseType:
    key: str
    name: str
    summary: str
    # Why it works, in one sentence, and the paper that says so.
    evidence: str
    source_id: str
    # Keys of the learning techniques it is built on, most important first.
    techniques: tuple[str, ...]
    # What the Generation agent is asked to write, with {language} for the language's name. Empty
    # when code makes the exercise.
    brief: str = ""
    # It teaches a grammar note. The others are about an everyday theme.
    teaches_grammar: bool = False
    task_label: str = ""


WORD_REVIEW = ExerciseType(
    key="word_review",
    name="Word review",
    summary="Type the missing words in real sentences.",
    evidence=(
        "Spacing out your reviews has a medium-to-large effect on learning, across 48 experiments."
    ),
    source_id="kim-webb-2022",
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
    evidence="Learning a rule directly works well, according to 28 studies with 3,754 learners.",
    source_id="li-sun-2024",
    techniques=("explicit-instruction", "active-language-production", "corrective-feedback"),
    teaches_grammar=True,
    task_label="Translate: ",
    brief=(
        "intro: leave it empty. The learner reads the grammar note itself.\n"
        "tasks: 4 short English sentences to translate, easiest first. Each question is only the "
        "sentence. Every translation must need the rule in the note, but don't use the note's own "
        "examples. In `answers`, give each correct {language} translation a learner might write, "
        "the most natural first."
    ),
)

READING = ExerciseType(
    key="reading",
    name="Read and understand",
    summary="Read a short text with words you're learning, then answer questions.",
    evidence=(
        "Reading a lot improves vocabulary, understanding and motivation, a 2025 review found."
    ),
    source_id="sangers-2025",
    techniques=(
        "comprehensible-input",
        "repeated-exposure-in-different-contexts",
        "spaced-repetition",
    ),
    brief=(
        "intro: a text in {language}, of 60 to 100 words, about the theme. Use common words that "
        "suit the level, and as many of the given words as fit naturally. No title and no "
        "translation.\n"
        "tasks: 4 questions in English about the text, each answerable in a few words. In "
        "`answers`, give 1 to 3 short correct answers in English."
    ),
)

CATALOG = {exercise.key: exercise for exercise in (WORD_REVIEW, GRAMMAR_PRACTICE, READING)}
