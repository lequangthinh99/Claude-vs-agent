"""Chọn nhà cung cấp AI theo biến môi trường MARKET_AGENTS_PROVIDER
(claude | github | groq | openrouter | gemini)."""
from __future__ import annotations

from ..config import Settings
from ..llm import Backend
from .fallback import FallbackBackend


def _make_one(provider: str, settings: Settings) -> Backend:
    if provider == "gemini":
        from .gemini import GeminiBackend

        return GeminiBackend.from_settings(settings)
    if provider == "github":
        from .github_models import GitHubModelsBackend

        return GitHubModelsBackend.from_settings(settings)
    if provider == "groq":
        from .groq import GroqBackend

        return GroqBackend.from_settings(settings)
    if provider == "openrouter":
        from .openrouter import OpenRouterBackend

        return OpenRouterBackend.from_settings(settings)
    if provider == "claude":
        from .claude import ClaudeBackend

        return ClaudeBackend.from_settings(settings)
    raise ValueError(
        f"MARKET_AGENTS_PROVIDER không hợp lệ: {provider!r} (claude | github | groq | openrouter | gemini)"
    )


def make_backend(settings: Settings) -> Backend:
    primary = _make_one(settings.provider, settings)
    # Khi không chỉ định cứng provider và có ≥ 2 API key, tự động bọc FallbackBackend tránh mất phiên.
    if not settings.explicit_provider:
        others = [p for p in settings.available_providers if p != settings.provider]
        if others:
            return FallbackBackend(primary, [(p, lambda p=p: _make_one(p, settings)) for p in others])
    return primary
