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
    anthropic_api_key: str = ""
    # Gemini runs on Vertex AI with Application Default Credentials (GCP_PROJECT +
    # GEMINI_LOCATION) unless GEMINI_API_KEY is set, in which case the Gemini API is used.
    gemini_api_key: str = ""
    gcp_project: str = ""
    gemini_location: str = "global"
    # One writer model per provider. The OpenAI writer falls back to GENERATOR_MODEL (the
    # v2 variable), then EXTRACTION_MODEL, so older configs keep working.
    generator_model: str = ""
    generator_model_openai: str = ""
    generator_model_anthropic: str = ""
    generator_model_gemini: str = ""
    extraction_model: str = ""
    # Families written at the same time in real mode (each is one API call plus retries).
    generator_concurrency: int = 8
    image_gen_model: str = ""
    tts_model: str = ""
    embedding_model: str

    def writer_model(self, provider: str = "openai") -> str:
        """The model ID the given provider's writer uses."""
        model = {
            "openai": self.generator_model_openai or self.generator_model or self.extraction_model,
            "anthropic": self.generator_model_anthropic,
            "gemini": self.generator_model_gemini,
        }[provider]
        if not model:
            raise RuntimeError(f"set GENERATOR_MODEL_{provider.upper()} for the {provider} writer")
        return model

    def has_credentials(self, provider: str) -> bool:
        """True when the provider has a model ID and a way to authenticate."""
        creds = {
            "openai": bool(self.openai_api_key),
            "anthropic": bool(self.anthropic_api_key),
            "gemini": bool(self.gemini_api_key or self.gcp_project),
        }[provider]
        try:
            return creds and bool(self.writer_model(provider))
        except RuntimeError:
            return False


def openai_client(settings: GeneratorSettings):
    """An OpenAI client; only created for paid calls in real mode."""
    if not settings.openai_api_key:
        raise RuntimeError("MOCK_MODELS=false requires OPENAI_API_KEY")
    from openai import OpenAI

    # Extra retries: media calls run concurrently and may hit rate limits (429), which the
    # client retries with exponential backoff.
    return OpenAI(api_key=settings.openai_api_key, max_retries=6)
