"""Cost estimates and the cost guard.

Before any paid call the generator prints what it expects to spend. If the estimate is above
`max_cost_usd` in the config, it stops unless `--yes` was passed. Mock mode never pays.
"""

from generator.config import Prices, TextPrice

# Rough token sizes for one LLM-written family, used only for the estimate.
PROMPT_TOKENS_PER_FAMILY = 2500
OUTPUT_TOKENS_PER_UPLOAD = 450  # prose plus the model's reasoning tokens
REASONING_TOKENS_PER_FAMILY = 1500
PERSONA_TOKENS_PER_FAMILY = 400  # persona instructions and style sentences (v3+)


class CostGuardError(RuntimeError):
    """Raised when an estimate is above the limit and --yes was not given."""


def text_cost(prices: Prices | TextPrice, input_tokens: int, output_tokens: int) -> float:
    """USD for text calls, at the config's default writer price or one provider's price."""
    if isinstance(prices, Prices):
        prices = prices.writer(None)
    return (input_tokens * prices.input_per_mtok + output_tokens * prices.output_per_mtok) / 1e6


def estimate_write(
    prices: Prices,
    n_families: int,
    n_uploads: int,
    provider: str | None = None,
    personas: bool = False,
) -> float:
    """USD estimate for writing n families with one provider (one call each, before retries)."""
    prompt = PROMPT_TOKENS_PER_FAMILY + (PERSONA_TOKENS_PER_FAMILY if personas else 0)
    tokens_out = n_uploads * OUTPUT_TOKENS_PER_UPLOAD + n_families * REASONING_TOKENS_PER_FAMILY
    return text_cost(prices.writer(provider), n_families * prompt, tokens_out)


def estimate_media(prices: Prices, n_photos: int, tts_chars: int) -> float:
    """USD estimate for n photos and the given number of characters of speech."""
    return n_photos * prices.image_each + tts_chars * prices.tts_per_mchar / 1_000_000


def guard(what: str, estimate: float, max_cost_usd: float, yes: bool) -> None:
    """Print the estimate; stop if it is over the limit and the caller did not pass --yes."""
    print(f"cost estimate for {what}: ${estimate:.2f} (limit ${max_cost_usd:.2f})")
    if estimate > max_cost_usd and not yes:
        raise CostGuardError(
            f"estimated ${estimate:.2f} for {what} is above max_cost_usd "
            f"(${max_cost_usd:.2f}); re-run with --yes to spend it"
        )
