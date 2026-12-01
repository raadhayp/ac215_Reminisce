"""Gemini writer: google-genai `generate_content` with a response schema.

Vertex AI (Application Default Credentials, GCP_PROJECT, GEMINI_LOCATION) is the default,
so the call is billed to the Google Cloud project. GEMINI_API_KEY switches to the Gemini API.
Gemini Flash models are served from `global` (and `us`/`eu`), not from single regions such as
us-east1 (checked 2026-12-01: us-east1 returns 404 for gemini-3.8-flash).
"""

from generator.settings import GeneratorSettings
from generator.specs import WrittenFamily
from generator.writers import Reply


def client(settings: GeneratorSettings):
    """A google-genai client for Vertex AI, or for the Gemini API when a key is set."""
    from google import genai

    if settings.gemini_api_key:
        return genai.Client(api_key=settings.gemini_api_key)
    if not settings.gcp_project:
        raise RuntimeError("the gemini writer requires GCP_PROJECT (Vertex AI) or GEMINI_API_KEY")
    return genai.Client(
        vertexai=True, project=settings.gcp_project, location=settings.gemini_location
    )


def call(client, model: str, instructions: str, text: str) -> Reply:
    """One structured call; the JSON reply is validated against WrittenFamily here."""
    from google.genai import types

    response = client.models.generate_content(
        model=model,
        contents=text,
        config=types.GenerateContentConfig(
            system_instruction=instructions,
            response_mime_type="application/json",
            response_schema=WrittenFamily,
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        ),
    )
    usage = response.usage_metadata
    return Reply(
        written=WrittenFamily.model_validate_json(response.text),
        input_tokens=usage.prompt_token_count or 0,
        output_tokens=(usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
        model=response.model_version or model,
        response_id=response.response_id or "",
    )
