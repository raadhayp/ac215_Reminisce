"""Generator settings from environment variables (the same .env as the other services).

Model IDs are configuration, never code. The generator does not need a database, so it does
not use reminisce_common.config.Settings (which requires the POSTGRES_* variables).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class GeneratorSettings(BaseSettings):
    """Environment for the synthetic-generator."""

    model_config = SettingsConfigDict(extra="ignore")

    mock_models: bool = True
    openai_api_key: str = ""
    # The writer model: GENERATOR_MODEL if set, else EXTRACTION_MODEL.
    generator_model: str = ""
    extraction_model: str = ""
    image_gen_model: str = ""
    tts_model: str = ""
    embedding_model: str

    def writer_model(self) -> str:
        """The model ID the LLM writer uses."""
        model = self.generator_model or self.extraction_model
        if not model:
            raise RuntimeError("set GENERATOR_MODEL or EXTRACTION_MODEL for the LLM writer")
        return model


def openai_client(settings: GeneratorSettings):
    """An OpenAI client; only created for paid calls in real mode."""
    if not settings.openai_api_key:
        raise RuntimeError("MOCK_MODELS=false requires OPENAI_API_KEY")
    from openai import OpenAI

    # Extra retries: media calls run concurrently and may hit rate limits (429), which the
    # client retries with exponential backoff.
    return OpenAI(api_key=settings.openai_api_key, max_retries=6)
