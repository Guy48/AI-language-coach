"""Cost estimates. Prices are US dollars per million tokens, checked on 2026-11-03."""

from dataclasses import dataclass

from coach.llm.base import Usage

CACHE_WRITE_MULTIPLIER = 1.25


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    # Longer prompts cost more. We leave those unpriced, since the app never sends them.
    max_input_tokens: int | None = None


PRICES = {
    "claude-fable-5-2": Price(8.00, 40.00, 0.20),
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, max_input_tokens=100_000),
}


def estimate_cost(model: str, usage: Usage, *, local: bool) -> float | None:
    """The cost in dollars, or None when we don't know the price."""
    if local:
        return 0.0
    price = PRICES.get(model)
    if price is None or usage.input_tokens > (price.max_input_tokens or usage.input_tokens):
        return None
    uncached = usage.input_tokens - usage.cache_read_tokens - usage.cache_write_tokens
    return (
        uncached * price.input
        + usage.cache_write_tokens * price.input * CACHE_WRITE_MULTIPLIER
        + usage.cache_read_tokens * price.cache_read
        + usage.output_tokens * price.output
    ) / 1_000_000
