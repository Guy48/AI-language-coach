"""Compare models on the two jobs the app needs most: grading answers and writing exercises."""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import yaml
from pydantic import BaseModel, Field

from coach.llm.base import ErrorKind, LLMError, UserMessage
from coach.llm.gateway import LLMGateway
from coach.services.model_settings import ModelChoice

# Common words that tell the two languages apart well enough for a short sentence.
SPANISH = re.compile(
    r"\b(el|la|los|las|un|una|de|en|y|que|mi|su|se|por|con|para|es|son|está|muy|a|al)\b", re.I
)
ENGLISH = re.compile(r"\b(the|is|are|and|of|to|in|my|his|her|with|was|i|you|it|they)\b", re.I)


class GradingCase(BaseModel):
    english: str
    reference: str
    answer: str
    correct: bool


class GenerationCase(BaseModel):
    word: str
    meaning: str
    level: str
    forms: str


class Cases(BaseModel):
    grading: list[GradingCase]
    generation: list[GenerationCase]


# Field order matters: without hidden reasoning, a small model judges better after it has
# written the explanation than before.
class Verdict(BaseModel):
    explanation: str = Field(description="One short English sentence about the grammar and meaning")
    correct: bool = Field(description="True if the Spanish is grammatical and means the same")


# The model writes a whole sentence and code cuts the gap. Asked to leave the gap itself, a
# small model often forgets to.
class Sentence(BaseModel):
    sentence: str = Field(description="A complete Spanish sentence")
    word_used: str = Field(description="The target word exactly as it appears in the sentence")
    english: str = Field(description="The English translation of the whole sentence")


@dataclass
class ModelReport:
    model: str
    graded: list[tuple[GradingCase, Verdict | None]] = field(default_factory=list)
    generated: list[tuple[GenerationCase, Sentence | None, list[str]]] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)
    retries: int = 0
    failures: int = 0

    @property
    def right_verdicts(self) -> int:
        return sum(v is not None and v.correct == case.correct for case, v in self.graded)

    @property
    def rejected_right_answers(self) -> int:
        return sum(case.correct and v is not None and not v.correct for case, v in self.graded)

    @property
    def accepted_wrong_answers(self) -> int:
        return sum(not case.correct and v is not None and v.correct for case, v in self.graded)

    @property
    def valid_exercises(self) -> int:
        return sum(not problems for _case, _written, problems in self.generated)


def load_cases(path: Path) -> Cases:
    return Cases.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


async def evaluate(
    gateway: LLMGateway, choice: ModelChoice, cases: Cases, progress: Callable[[str], None]
) -> ModelReport:
    report = ModelReport(choice.model)

    async def ask[T: BaseModel](output_type: type[T], system: str, prompt: str) -> T | None:
        started = time.perf_counter()
        try:
            result = await gateway.generate(
                "benchmark", output_type, [UserMessage(prompt)], system=system, choice=choice
            )
        except LLMError as error:
            if error.kind not in (ErrorKind.INVALID_OUTPUT, ErrorKind.TRUNCATED):
                raise
            report.failures += 1
            return None
        finally:
            report.seconds.append(time.perf_counter() - started)
        report.retries += result.attempts - 1
        return result.value

    for case in cases.grading:
        verdict = await ask(
            Verdict,
            "You grade translations by English speakers learning Spanish. The reference is one "
            "right answer. Other wordings, regional words and optional pronouns are right too, "
            "as long as the grammar is right and the meaning is the same.",
            f"English: {case.english}\nReference: {case.reference}\nLearner: {case.answer}",
        )
        report.graded.append((case, verdict))
        progress(f"{choice.model}: graded {len(report.graded)}/{len(cases.grading)}")

    for case in cases.generation:
        written = await ask(
            Sentence,
            "You write example sentences for English speakers learning Spanish.",
            f"Write one natural Spanish sentence of 4 to 12 words at CEFR level {case.level} that "
            f"uses '{case.word}' ({case.meaning}) once.",
        )
        problems = find_problems(case, written) if written else ["no usable reply"]
        report.generated.append((case, written, problems))
        progress(f"{choice.model}: wrote {len(report.generated)}/{len(cases.generation)}")
    return report


def find_problems(case: GenerationCase, written: Sentence) -> list[str]:
    """What code can check. It can't tell whether the Spanish is natural or even right."""
    problems = []
    word = written.word_used.strip().lower()
    words = re.findall(r"\w+", written.sentence.lower())
    if not re.fullmatch(case.forms, word):
        problems.append("isn't the target word")
    if words.count(word) != 1:
        problems.append("word must appear exactly once")
    if not 4 <= len(words) <= 15:
        problems.append("wrong length")
    if len(SPANISH.findall(written.sentence)) <= len(ENGLISH.findall(written.sentence)):
        problems.append("sentence doesn't look Spanish")
    if not ENGLISH.search(written.english):
        problems.append("translation doesn't look English")
    return problems


def to_markdown(reports: list[ModelReport], note: str) -> str:
    lines = [
        "# Local model comparison",
        "",
        note,
        "",
        "| Model | Right verdicts | Rejected a right answer | Accepted a wrong answer "
        "| Sentences passing checks | Unusable replies | Median time |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        lines.append(
            f"| {r.model} | {r.right_verdicts}/{len(r.graded)} | {r.rejected_right_answers} "
            f"| {r.accepted_wrong_answers} | {r.valid_exercises}/{len(r.generated)} "
            f"| {r.failures} | {median(r.seconds):.0f} s |"
        )
    for r in reports:
        lines += ["", f"## {r.model}", "", "### Wrong verdicts", ""]
        wrong = [(c, v) for c, v in r.graded if v is None or v.correct != c.correct]
        lines += [
            f"- **{c.answer}** for “{c.english}” is {'right' if c.correct else 'wrong'}. "
            f"The model said: {v.explanation if v else 'nothing usable'}"
            for c, v in wrong
        ] or ["None."]
        lines += ["", "### Sentences", ""]
        for case, written, problems in r.generated:
            text = "no reply"
            if written:
                text = f"{written.sentence} → **{written.word_used}** ({written.english})"
            lines.append(f"- {case.word}: {text}{' ⚠ ' + '; '.join(problems) if problems else ''}")
    return "\n".join(lines) + "\n"
