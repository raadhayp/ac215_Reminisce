"""One small function per writer provider, all returning the same WrittenFamily.

Each provider module has `client(settings)` and
`call(client, model, instructions, text) -> Reply`, using that provider's official SDK and
its own structured-output feature (no LangChain, no OpenAI-compatible shim). The prompt and
the response cache are shared and live in generator.llm_writer.
"""

from dataclasses import dataclass

from generator.specs import WrittenFamily

PROVIDERS = ("openai", "anthropic", "gemini")
FALLBACK = "openai"  # used when a provider fails twice or has no credentials


@dataclass
class Reply:
    """What every provider returns: the parsed prose plus billing facts."""

    written: WrittenFamily
    input_tokens: int
    output_tokens: int  # includes reasoning/thinking tokens, which are billed as output
    model: str
    response_id: str


def module(provider: str):
    """The provider's module (imported lazily, so mock mode never imports an SDK)."""
    if provider == "openai":
        from generator.writers import openai_writer as mod
    elif provider == "anthropic":
        from generator.writers import anthropic_writer as mod
    elif provider == "gemini":
        from generator.writers import gemini_writer as mod
    else:
        raise ValueError(f"unknown writer provider {provider!r}")
    return mod
