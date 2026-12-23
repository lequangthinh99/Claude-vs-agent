"""Backend GitHub Models (miễn phí ngay trên GitHub Actions với quyền `models: read`)."""
from __future__ import annotations

from ..config import Settings
from ..llm import AgentError
from .openai_compat import OpenAICompatBackend

GITHUB_MODELS_API_URL = "https://models.github.ai/inference/chat/completions"


class GitHubModelsBackend(OpenAICompatBackend):
    label = "GitHub Models"
    api_url = GITHUB_MODELS_API_URL
    key_hint = "GITHUB_MODELS_TOKEN thiếu quyền `models: read` hoặc đã hết hạn"

    def _extra_headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    @classmethod
    def from_settings(cls, settings: Settings) -> "GitHubModelsBackend":
        if not settings.github_models_token:
            raise AgentError("Thiếu GITHUB_MODELS_TOKEN (cần token có quyền `models: read`)")
        return cls(settings.github_models_token, settings.github_model, settings.github_fallback_models)
