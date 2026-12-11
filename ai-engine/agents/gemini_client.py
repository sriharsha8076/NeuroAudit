"""Gemini structured-output LLM client for NeuroAudit investigations."""

from __future__ import annotations

from typing import Protocol

from google import genai
from google.genai import types

from agents.models import DiagnosisOutput
from config import Settings, get_settings


class LLMClient(Protocol):
    """Protocol implemented by Gemini and mocked test LLM clients."""

    def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput: ...


class GeminiLLMClient:
    """Google Gemini API client enforcing structured JSON output via Pydantic schema."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        api_key = self.settings.gemini_api_key.get_secret_value().strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            raise RuntimeError("GEMINI_API_KEY is not configured")
        self.client = genai.Client(api_key=api_key)
        self.model = self.settings.gemini_model

    def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput:
        response = self.client.models.generate_content(
            model=self.model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=DiagnosisOutput,
                temperature=0.1,
            ),
        )
        if response.parsed is not None:
            return DiagnosisOutput.model_validate(response.parsed)
        if not response.text:
            raise RuntimeError("Gemini returned an empty response")
        return DiagnosisOutput.model_validate_json(response.text)


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    """FastAPI dependency returning a configured GeminiLLMClient."""
    return GeminiLLMClient(settings=settings or get_settings())
