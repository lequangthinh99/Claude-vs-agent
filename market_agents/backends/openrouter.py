"""Backend OpenRouter (hỗ trợ các model `:free` và bộ định tuyến tự động `openrouter/free`)."""
from __future__ import annotations

from ..config import Settings
from ..llm import AgentError
from .openai_compat import OpenAICompatBackend

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterBackend(OpenAICompatBackend):
    label = "OpenRouter"
    api_url = OPENROUTER_API_URL
    key_hint = "OPENROUTER_API_KEY sai hoặc đã bị thu hồi"

    def _extra_headers(self) -> dict[str, str]:
        return {"HTTP-Referer": "https://github.com/lequangthinh99/Claude-vs-agent"}

    def _body(self, agent, messages):
        body = super()._body(agent, messages)
        # Một số model :free (vd Nemotron/Qwen thinking) ăn sạch max_tokens vào reasoning;
        # tắt/hạ reasoning và nới trần output để luôn còn chỗ cho nội dung chính.
        body["reasoning"] = {"effort": "low", "exclude": True}
        if "max_tokens" in body and body["max_tokens"] < 3500:
            body["max_tokens"] = 3500
        return body

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenRouterBackend":
        if not settings.openrouter_api_key:
            raise AgentError("Thiếu OPENROUTER_API_KEY (tạo tại openrouter.ai/keys)")
        return cls(settings.openrouter_api_key, settings.openrouter_model, settings.openrouter_fallback_models)
