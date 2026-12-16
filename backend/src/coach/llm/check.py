"""One small structured request that proves a model works with this app."""

import time
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from coach.llm.base import UserMessage
from coach.llm.gateway import LLMGateway
from coach.services.model_settings import ModelChoice


class WordCard(BaseModel):
    spanish: str = Field(description="The Spanish noun, without an article")
    gender: Literal["masculine", "feminine"]
    example: str = Field(description="A short Spanish sentence that uses the noun")


@dataclass(frozen=True)
class CheckResult:
    card: WordCard
    served_model: str
    attempts: int
    latency_ms: int


async def check_model(gateway: LLMGateway, choice: ModelChoice) -> CheckResult:
    """Raises `LLMError` with the reason when the model can't be used."""
    started = time.perf_counter()
    result = await gateway.generate(
        "check",
        WordCard,
        [UserMessage('Make a word card for the English word "house".')],
        system="You help English speakers learn Spanish.",
        choice=choice,
    )
    return CheckResult(
        card=result.value,
        served_model=result.completion.model,
        attempts=result.attempts,
        latency_ms=round((time.perf_counter() - started) * 1000),
    )
