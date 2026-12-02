"""OpenAI writer: the Responses API with Structured Outputs (`responses.parse`)."""

from generator.settings import GeneratorSettings, openai_client
from generator.specs import WrittenFamily
from generator.writers import Reply


def client(settings: GeneratorSettings):
    """An OpenAI client (OPENAI_API_KEY)."""
    return openai_client(settings)


def call(client, model: str, instructions: str, text: str) -> Reply:
    """One structured call; the SDK validates the reply against WrittenFamily."""
    response = client.responses.parse(
        model=model,
        reasoning={"effort": "low"},
        instructions=instructions,
        input=[{"role": "user", "content": text}],
        text_format=WrittenFamily,
    )
    if response.output_parsed is None:
        raise ValueError("openai returned no parsed output")
    return Reply(
        written=response.output_parsed,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        model=response.model,
        response_id=response.id,
    )
