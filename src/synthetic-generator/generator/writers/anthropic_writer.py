"""Anthropic writer: the Messages API with structured outputs (`messages.parse`)."""

from generator.settings import GeneratorSettings
from generator.specs import WrittenFamily
from generator.writers import Reply

MAX_TOKENS = 16000  # a whole family's prose is a few thousand tokens


def client(settings: GeneratorSettings):
    """An Anthropic client (ANTHROPIC_API_KEY)."""
    if not settings.anthropic_api_key:
        raise RuntimeError("the anthropic writer requires ANTHROPIC_API_KEY")
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=4)


def call(client, model: str, instructions: str, text: str) -> Reply:
    """One structured call; the SDK validates the reply against WrittenFamily."""
    response = client.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=instructions,
        messages=[{"role": "user", "content": text}],
        output_config={"effort": "low"},
        output_format=WrittenFamily,
    )
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise ValueError(f"anthropic stopped with {response.stop_reason!r}")
    return Reply(
        written=response.parsed_output,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        model=response.model,
        response_id=response.id,
    )
