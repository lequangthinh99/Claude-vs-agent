"""Kiểm thử backend Gemini bằng client giả dùng kiểu dữ liệu thật của google-genai."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

genai_types = pytest.importorskip("google.genai.types")
from google.genai import errors  # noqa: E402

from market_agents.backends import make_backend  # noqa: E402
from market_agents.backends.gemini import GeminiBackend  # noqa: E402
from market_agents.config import Settings  # noqa: E402
from market_agents.llm import Agent, AgentError  # noqa: E402
from market_agents.manager import ManagerAgent, Session  # noqa: E402

t = genai_types
MGR, COL, ANA, STR = (
    "**Agent Quản lý**",
    "**Agent Thu thập Thông tin Thị trường**",
    "**Agent Phân tích Tài chính**",
    "**Agent Nhận định Thị trường**",
)


def reply(*parts, finish="STOP", sources=()):
    meta = None
    if sources:
        meta = t.GroundingMetadata(grounding_chunks=[
            t.GroundingChunk(web=t.GroundingChunkWeb(uri=u, title=title)) for title, u in sources
        ])
    return t.GenerateContentResponse(candidates=[t.Candidate(
        content=t.Content(role="model", parts=list(parts)), finish_reason=finish, grounding_metadata=meta,
    )])


def call(name, instructions):
    return t.Part(function_call=t.FunctionCall(name=name, args={"instructions": instructions}))


class FakeGenai:
    def __init__(self, scripts):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=list(contents), config=config))
        for key, queue in self.scripts.items():
            if key in config.system_instruction:
                item = queue.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
        raise AssertionError("unexpected agent")


def scripts():
    return {
        MGR: [
            reply(call("assign_collector", "thu thập")),
            reply(call("assign_analyst", "phân tích")),
            reply(call("assign_strategist", "nhận định")),
            reply(t.Part(text="# BÁO CÁO GEMINI")),
        ],
        COL: [
            errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}),
            reply(t.Part(text="nghĩ...", thought=True), t.Part(text="DỮ LIỆU"),
                  sources=[("Reuters", "https://reuters.com/a")]),
        ],
        ANA: [reply(t.Part(text="PHÂN TÍCH"))],
        STR: [reply(t.Part(text="NHẬN ĐỊNH"))],
    }


def session():
    return Session(kind="evening", now=datetime(2026, 11, 2, 17, 35, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))


def test_gemini_full_pipeline():
    client = FakeGenai(scripts())
    sleeps = []
    report = ManagerAgent(GeminiBackend(client, "gemini-3.8-flash", sleep=sleeps.append)).run(session())
    assert report == "# BÁO CÁO GEMINI"
    assert sleeps == [15.0]  # đã chờ rồi thử lại sau lỗi 429

    # Manager chỉ có function calling; collector chỉ có Google Search.
    mgr_cfg = next(c.config for c in client.calls if MGR in c.config.system_instruction)
    assert mgr_cfg.tools[0].function_declarations and mgr_cfg.tools[0].google_search is None
    col_cfg = next(c.config for c in client.calls if COL in c.config.system_instruction)
    assert col_cfg.tools[0].google_search is not None

    # Analyst nhận dữ liệu thu thập kèm nguồn grounding, không lẫn phần "thought".
    ana = next(c for c in client.calls if ANA in c.config.system_instruction)
    prompt = ana.contents[0].parts[0].text
    assert "DỮ LIỆU" in prompt and "https://reuters.com/a" in prompt and "nghĩ..." not in prompt

    # Kết quả nhân viên trả về manager dưới dạng function_response.
    last_mgr = [c for c in client.calls if MGR in c.config.system_instruction][-1]
    fr = last_mgr.contents[-1].parts[0].function_response
    assert fr.name == "assign_strategist" and fr.response == {"result": "NHẬN ĐỊNH"}


def test_gemini_drops_search_when_quota_blocked():
    q = lambda: errors.ClientError(429, {"error": {"code": 429, "message": "search quota", "status": "RESOURCE_EXHAUSTED"}})
    client = FakeGenai({"X": [q(), q(), reply(t.Part(text="OK không search"))]})
    sleeps = []
    out = GeminiBackend(client, "m", sleep=sleeps.append).run(Agent(name="x", system="X", web_search=5), "hi")
    assert out.text == "OK không search"
    assert client.calls[0].config.tools[0].google_search is not None
    assert client.calls[-1].config.tools is None
    assert sleeps == [15.0]
    assert client.calls[0].config.thinking_config.thinking_level.value == "LOW"


def test_gemini_remembers_blocked_search_and_drops_unsupported_thinking():
    q = errors.ClientError(429, {"error": {"code": 429, "message": "quota"}})
    bad = errors.ClientError(400, {"error": {"code": 400, "message": "thinking_level is not supported"}})
    client = FakeGenai({"X": [q, q, reply(t.Part(text="A")), bad, reply(t.Part(text="B"))]})
    be = GeminiBackend(client, "m", sleep=lambda _: None)
    assert be.run(Agent(name="x", system="X", web_search=5), "1").text == "A"
    assert be.run(Agent(name="x", system="X", web_search=5), "2").text == "B"
    assert client.calls[3].config.tools is None          # không thử search lại
    assert client.calls[-1].config.thinking_config is None


def test_gemini_tool_order_error_is_reported_to_manager():
    s = scripts()
    s[MGR].insert(0, reply(call("assign_strategist", "sớm")))
    client = FakeGenai(s)
    ManagerAgent(GeminiBackend(client, "m", sleep=lambda _: None)).run(session())
    second = [c for c in client.calls if MGR in c.config.system_instruction][1]
    assert "error" in second.contents[-1].parts[0].function_response.response


def test_gemini_safety_block_raises():
    client = FakeGenai({"X": [reply(t.Part(text=""), finish="SAFETY")]})
    with pytest.raises(AgentError):
        GeminiBackend(client, "m").run(Agent(name="x", system="X"), "hi")


def test_gemini_non_retryable_error_raises():
    client = FakeGenai({"X": [errors.ClientError(400, {"error": {"code": 400, "message": "bad"}})]})
    with pytest.raises(AgentError):
        GeminiBackend(client, "m").run(Agent(name="x", system="X"), "hi")


def test_provider_auto_selection(monkeypatch):
    for var in ("MARKET_AGENTS_PROVIDER", "ANTHROPIC_API_KEY", "GITHUB_MODELS_TOKEN",
                "GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert Settings().provider == "gemini"
    assert isinstance(make_backend(Settings()), GeminiBackend)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    assert Settings().provider == "claude"
    monkeypatch.setenv("MARKET_AGENTS_PROVIDER", "gemini")
    assert Settings().provider == "gemini"


def test_gemini_falls_back_to_backup_model_on_503():
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "high demand"}})
    models_seen = []

    class ModelAwareGenai:
        def __init__(self):
            self.models = SimpleNamespace(generate_content=self._generate)

        def _generate(self, model, contents, config):
            models_seen.append(model)
            if model == "gemini-3.8-flash":
                raise overloaded
            return reply(t.Part(text=f"OK từ {model}"))

    sleeps = []
    be = GeminiBackend(ModelAwareGenai(), "gemini-3.8-flash",
                       fallback_models=["gemini-2.5-flash"], sleep=sleeps.append)
    out = be.run(Agent(name="x", system="X"), "hi")
    assert out.text == "OK từ gemini-2.5-flash"
    assert be.model == "gemini-2.5-flash"
    assert models_seen == ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-2.5-flash"]
    assert sleeps == [5.0]

