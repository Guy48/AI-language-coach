"""How well the Evaluation agent grades, measured on answers with a known result."""

from dataclasses import dataclass
from itertools import batched
from pathlib import Path

import yaml
from pydantic import BaseModel, TypeAdapter

from coach.agents.grade import grade_exercise
from coach.context import AppContext
from coach.exercises.catalog import GRAMMAR_PRACTICE
from coach.exercises.content import Content, Task, Verdict
from coach.services import learners, practice

ANSWERS_PER_EXERCISE = 6
WORDS = {True: "right", False: "wrong", None: "unsure"}


class Case(BaseModel):
    english: str
    # One right answer, not the only one.
    reference: str
    answer: str
    correct: bool


@dataclass(frozen=True)
class Graded:
    case: Case
    verdict: Verdict

    @property
    def agrees(self) -> bool:
        return self.verdict.correct == self.case.correct


def load_cases(path: Path) -> list[Case]:
    return TypeAdapter(list[Case]).validate_python(yaml.safe_load(path.read_text("utf-8")))


async def evaluate(context: AppContext, cases: list[Case], language: str) -> list[Graded]:
    """Send the answers through the same graph that grades real ones."""
    with context.sessions.begin() as session:
        learner_id = learners.create_learner(session, "Test", [language], "A2").id
    graded = []
    for batch in batched(cases, ANSWERS_PER_EXERCISE):
        tasks = [
            Task(prompt=f"Translate: {case.english}", answers=[case.reference]) for case in batch
        ]
        content = Content(intro="Everyday sentences.", tasks=tasks).model_dump()
        with context.sessions.begin() as session:
            exercise_id = practice.save_exercise(
                session, learner_id, language, GRAMMAR_PRACTICE.key, content
            ).id
        answers = [case.answer for case in batch]
        verdicts = await grade_exercise(context, learner_id, exercise_id, answers)
        graded += map(Graded, batch, verdicts)
    return graded


def to_markdown(graded: list[Graded], model: str) -> str:
    lines = [
        "# Grading by the Evaluation agent",
        "",
        f"**{sum(g.agrees for g in graded)} of {len(graded)} graded correctly** by {model}.",
        "",
        "| Task | Answer | Really | Graded as | The agent's explanation |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {g.case.english} | {g.case.answer} | {WORDS[g.case.correct]} "
        f"| {WORDS[g.verdict.correct]}{'' if g.agrees else ' ✗'} | {g.verdict.explanation} |"
        for g in graded
    ]
    return "\n".join(lines) + "\n"
