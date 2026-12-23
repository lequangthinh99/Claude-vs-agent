"""Kiểm thử backend kiểu OpenAI (Groq) với HTTP giả."""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from market_agents.backends import make_backend
from market_agents.backends.groq import GroqBackend
from market_agents.config import Settings
from market_agents.llm import Agent, AgentError
from market_agents.manager import ManagerAgent, Session

MGR, COL, ANA, STR = (
    "**Agent Quản lý**",
    "**Agent Thu thập Thông tin Thị trường**",
    "**Agent Phân tích Tài chính**",
    "**Agent Nhận định Thị trường**",
)


def text(t, finish="stop"):
    return 200, {"model": "qwen/qwen3.8-27b", "choices": [
        {"message": {"role": "assistant", "content": t}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 3}}


def call(id_, name, args):
    return 200, {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]},
        "finish_reason": "tool_calls"}]}


class FakeHTTP:
    def __init__(self, scripts):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append(json.loads(json.dumps(body)))
        system = body["messages"][0]["content"]
        for key, queue in self.scripts.items():
            if key in system:
                return queue.pop(0)
        raise AssertionError("unexpected agent")


def session():
    return Session(kind="morning", now=datetime(2026, 11, 2, 6, 5, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
                   market_data="GIÁ VÀNG 4100")


def scripts():
    return {
        MGR: [
            call("c1", "assign_collector", {"instructions": "thu thập"}),
            call("c2", "assign_analyst", {"instructions": "phân tích"}),
            call("c3", "assign_strategist", {"instructions": "nhận định"}),
            text("# BÁO CÁO GROQ"),
        ],
        COL: [(429, {"error": {"code": 429, "message": "rate limited"}}), text("DỮ LIỆU")],
        ANA: [text("PHÂN TÍCH")],
        STR: [text("NHẬN ĐỊNH")],
    }


def test_pipeline():
    http, sleeps = FakeHTTP(scripts()), []
    be = GroqBackend("k", "qwen/qwen3.8-27b", post=http, sleep=sleeps.append)
    assert ManagerAgent(be).run(session()) == "# BÁO CÁO GROQ"
    assert sleeps == [10.0]

    first = http.calls[0]
    assert first["model"] == "qwen/qwen3.8-27b"
    assert "models" not in first
    assert [t["function"]["name"] for t in first["tools"]] == [
        "assign_collector", "assign_analyst", "assign_strategist"]
    col = next(c for c in http.calls if COL in c["messages"][0]["content"])
    assert "tools" not in col and "GIÁ VÀNG 4100" in col["messages"][1]["content"]

    last_mgr = [c for c in http.calls if MGR in c["messages"][0]["content"]][-1]
    assert last_mgr["messages"][-1] == {"role": "tool", "tool_call_id": "c3", "content": "NHẬN ĐỊNH"}
    assert last_mgr["messages"][-2]["tool_calls"][0]["id"] == "c3"


def test_errors():
    http = FakeHTTP({"X": [(401, {"error": {"code": 401, "message": "No auth"}})]})
    with pytest.raises(AgentError, match="GROQ_API_KEY"):
        GroqBackend("k", "m", post=http).run(Agent(name="x", system="X"), "hi")

    http = FakeHTTP({"X": [(200, {"error": {"code": 502, "message": "upstream"}}), text("OK")]})
    out = GroqBackend("k", "m", post=http, sleep=lambda _: None).run(Agent(name="x", system="X"), "hi")
    assert out.text == "OK"




def test_groq_backend_uses_groq_endpoint(monkeypatch):
    from market_agents.backends.groq import GROQ_API_URL, GroqBackend

    seen = []

    def post(url, headers, body, timeout):
        seen.append((url, body))
        return text("OK")

    be = GroqBackend("k", "some-model", post=post)
    assert be.run(Agent(name="x", system="X"), "hi").text == "OK"
    assert seen[0][0] == GROQ_API_URL and "models" not in seen[0][1]

    for var in ("MARKET_AGENTS_PROVIDER", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "g")
    monkeypatch.setenv("GROQ_MODEL", "m1")
    assert Settings().provider == "groq"
    assert isinstance(make_backend(Settings()), GroqBackend)


def test_groq_client_side_fallback():
    from market_agents.backends.groq import GroqBackend

    models = []

    def post(url, headers, body, timeout):
        assert "models" not in body  # Groq không nhận tham số này
        models.append(body["model"])
        if body["model"] == "big":
            return 413, {"error": {"message": "Request too large"}}
        return text("OK từ " + body["model"])

    be = GroqBackend("k", "big", ["small"], post=post, sleep=lambda _: None)
    assert be.run(Agent(name="x", system="X"), "hi").text == "OK từ small"
    assert models == ["big", "small"]


def lean_scripts(summary="## 📌 Tóm tắt nhanh\n- ý chính"):
    return {
        MGR: [text(summary)],
        COL: [text("DỮ LIỆU")],
        ANA: [text("PHÂN TÍCH")],
        STR: [text("NHẬN ĐỊNH")],
    }


def test_lean_mode_keeps_manager_context_small_and_assembles_report():
    long = "X" * 5000
    s = lean_scripts("## 📌 Tóm tắt nhanh\n- ý chính\n_Báo cáo do hệ thống AI tạo, chỉ mang tính tham khảo, không phải khuyến nghị đầu tư._")
    s[COL] = [text("DỮ LIỆU " + long)]
    s[ANA] = [text("PHÂN TÍCH " + long)]
    s[STR] = [text("NHẬN ĐỊNH " + long)]
    http = FakeHTTP(s)
    be = GroqBackend("k", "m", post=http, sleep=lambda _: None)
    sess = session()
    sess.previous_report = "P" * 9000
    report = ManagerAgent(be, lean=True).run(sess)
    assert report.count("không phải khuyến nghị đầu tư") == 1

    assert report.startswith("# Bản tin sáng 07:00") and "- ý chính" in report
    assert report.count("X" * 5000) == 3            # bản đầy đủ được ghép vào báo cáo
    mgr_calls = [c for c in http.calls if MGR in c["messages"][0]["content"]]
    assert len(mgr_calls) == 1                      # chế độ gọn chỉ gọi Quản lý đúng 1 lượt (không tốn 4 lượt tools)
    assert "tools" not in mgr_calls[0]
    assert len(json.dumps(mgr_calls[0], ensure_ascii=False)) < 12000
    assert mgr_calls[0]["max_tokens"] == 1500
    ana = next(c for c in http.calls if ANA in c["messages"][0]["content"])
    assert ana["max_tokens"] == 1600 and "P" * 1600 not in ana["messages"][1]["content"]


def test_wait_uses_retry_hint():
    sleeps = []
    http = FakeHTTP({"X": [(429, {"error": {"code": "rate_limit_exceeded",
                                            "message": "Please try again in 7.5s. Need more"}}), text("OK")]})
    GroqBackend("k", "m", post=http, sleep=sleeps.append).run(Agent(name="x", system="X"), "hi")
    assert sleeps == [8.5]


def test_lean_default_for_groq(monkeypatch):
    monkeypatch.delenv("MARKET_AGENTS_LEAN", raising=False)
    monkeypatch.setenv("MARKET_AGENTS_PROVIDER", "groq")
    assert Settings().lean is True
    monkeypatch.setenv("MARKET_AGENTS_PROVIDER", "claude")
    assert Settings().lean is False
    monkeypatch.setenv("MARKET_AGENTS_LEAN", "1")
    assert Settings().lean is True


def test_flow_section_is_its_own_report_section():
    from market_agents.manager import split_section

    analyst = "### 🧭 Bối cảnh chính\n- a\n### 💸 Dòng tiền đang đổ vào đâu\n**Thế giới**\n- **Đang vào:** GLD\n### 🌡️ Tâm lý\n- b"
    flows, rest = split_section(analyst, "### 💸")
    assert flows == "**Thế giới**\n- **Đang vào:** GLD"
    assert "💸" not in rest and "🧭" in rest and "🌡️" in rest

    # Fallback khi model đổi emoji nhưng vẫn giữ tiêu đề "Dòng tiền"
    alt_analyst = "### 🧭 Bối cảnh chính\n- a\n### 💰 Dòng tiền thị trường\n- **Đang vào:** SPY"
    flows_alt, _ = split_section(alt_analyst, "### 💸")
    assert flows_alt == "- **Đang vào:** SPY"

    s = lean_scripts()
    s[ANA] = [text(analyst)]
    http = FakeHTTP(s)
    report = ManagerAgent(GroqBackend("k", "m", post=http, sleep=lambda _: None), lean=True).run(session())
    assert report.index("## 🎯 Nhận định") < report.index("## 💸 Dòng tiền") < report.index("## 🔍 Phân tích")


def lean_data():
    from market_agents.datafeeds import CalendarEvent, MarketData, NewsItem, Quote

    now = session().now
    return MarketData(
        now=now,
        quotes=[Quote("Vàng (XAU, futures)", "GC=F", 4100.0, 2.5, now)],
        news=[NewsItem("CNBC", "Fed holds", "https://cnbc.com/fed", now, "", ref="T1")],
        events=[CalendarEvent(now.replace(hour=20, minute=30), "USD", "CPI m/m", "High", "0.3%", "0.6%")],
        calendar_ok=True,
    )


def test_lean_report_tables_links_and_calendar_come_from_code():
    s = lean_scripts()
    s[COL] = [text("### 📰 Tin chính\n**Vĩ mô & NHTW**\n- **Fed giữ lãi suất:** không đổi [T1]\n- **Tin lạ:** x [T9]")]
    s[STR] = [text("| Tài sản | Điểm |\n|---|---|\n| Vàng | +3 |\n- **Lý do:** vàng突破 4.100 [T1]")]
    http = FakeHTTP(s)
    sess = session()
    sess.data, sess.scorecard = lean_data(), "| Vàng | +3 | +2.00% | ✅ đúng chiều |"
    report = ManagerAgent(GroqBackend("k", "m", post=http, sleep=lambda _: None), lean=True).run(sess)

    assert "- **Fed giữ lãi suất:** không đổi ([CNBC](https://cnbc.com/fed))" in report
    assert "[T1]" not in report and "[T9]" not in report and "突破" not in report
    assert "## 💵 Bảng giá\n\n_Giá lúc 06:05 02/11" in report and "- **Vàng (XAU, futures):** 4,100.00 (+2.50%)" in report
    assert "## 📅 Lịch sự kiện\n\n- **20:30 02/11** 🔴 Mỹ: CPI m/m — dự báo 0.3% · kỳ trước 0.6%" in report
    assert report.count("📰 Tin chính") == 1
    order = [report.index(h) for h in ("## 🎯", "## 🧮", "## 📰", "## 💵", "## 📅")]
    assert order == sorted(order)
    # Quản lý ở chế độ gọn nhận trực tiếp bảng giá thực tế để không bịa giá cũ.
    mgr_prompt = next(c for c in http.calls if MGR in c["messages"][0]["content"])["messages"][1]["content"]
    assert "<bang_gia_thuc_te>" in mgr_prompt and "4,100.00" in mgr_prompt
    # Thu thập chỉ chọn tin; Phân tích và Nhận định vẫn nhận đủ bảng giá + lịch do code dựng.
    col = next(c for c in http.calls if COL in c["messages"][0]["content"])
    assert "Nhiệm vụ DUY NHẤT" in col["messages"][0]["content"]
    for marker in (ANA, STR):
        prompt = next(c for c in http.calls if marker in c["messages"][0]["content"])["messages"][1]["content"]
        assert "| Vàng (XAU, futures) | 4,100.00 |" in prompt and "CPI m/m" in prompt and "Fed giữ lãi suất" in prompt

    sess.data.events = []          # không có sự kiện -> bỏ hẳn mục, không để model tự nghĩ ra
    report = ManagerAgent(GroqBackend("k", "m", post=FakeHTTP(lean_scripts()), sleep=lambda _: None), lean=True).run(sess)
    assert "📅" not in report


def test_truncated_worker_is_retried_then_trimmed():
    from market_agents.manager import drop_cut_tail

    def cut(content):
        return 200, {"choices": [{"message": {"content": content}, "finish_reason": "length"}], "usage": {}}

    s = lean_scripts()
    s[STR] = [cut("### 💵 USD\n- **Lý do:** a\n- **Kịch"), text("### 💵 USD\n- **Lý do:** gọn")]
    http = FakeHTTP(s)
    report = ManagerAgent(GroqBackend("k", "m", post=http, sleep=lambda _: None), lean=True).run(session())
    assert "- **Lý do:** gọn" in report and "**Kịch" not in report
    retry = [c for c in http.calls if STR in c["messages"][0]["content"]][1]
    assert "bị cắt giữa chừng" in retry["messages"][1]["content"]

    s = lean_scripts()
    s[STR] = [cut("### 💵 USD\n- **Lý do:** a\n### 🥇 Vàng\n- **Kịch"), cut("### 💵 USD\n- **Lý")]
    report = ManagerAgent(GroqBackend("k", "m", post=FakeHTTP(s), sleep=lambda _: None), lean=True).run(session())
    assert "- **Lý do:** a" in report and "**Kịch" not in report and "🥇 Vàng" not in report
    assert drop_cut_tail("một dòng") == "một dòng"


def test_lean_clean_news_fixes_broken_headings_and_zero_width_refs():
    s = lean_scripts()
    s[COL] = [text(
        "**### 💱 USD & ngoại hối**\n"
        "- **DXY lên 0.5%:** tự chế, không có mã\n"
        "**📊 **Vĩ mô & NHTW**\n"
        "- **Fed giữ lãi suất:** không đổi [\u200bT1]\n"
        "- **Lặp lại:** cùng tin [T1]\n"
        "### 🪙 Crypto\n"
        "- **Mã lạ:** x [T9]"
    )]
    http = FakeHTTP(s)
    sess = session()
    sess.data = lean_data()
    report = ManagerAgent(GroqBackend("k", "m", post=http, sleep=lambda _: None), lean=True).run(sess)
    assert len([c for c in http.calls if COL in c["messages"][0]["content"]]) == 1
    news = report[report.index("## 📰 Tin chính"):report.index("## 💵")]
    assert news.strip().split("\n")[2:] == [
        "**📊 Vĩ mô & NHTW**",
        "- **Fed giữ lãi suất:** không đổi ([CNBC](https://cnbc.com/fed))",
    ]


def test_lean_critic_and_summary_price_hallucination_guard():
    CRI = "**Agent Kiểm duyệt & Phản biện**"
    s = lean_scripts()
    # Quản lý lần đầu bịa giá vàng 1.945 (khi giá thật là 4.100) -> tự yêu cầu viết lại
    s[MGR] = [
        text("## 📌 Tóm tắt nhanh\n- **Vàng:** hỗ trợ 1.945 USD/oz."),
        text("## 📌 Tóm tắt nhanh\n- **Vàng:** tăng +2.5% quanh 4.100 USD/oz."),
    ]
    s[STR] = [text("### 🎯 Bảng sức mạnh\n| Tài sản | Điểm |\n|---|---|\n| Vàng | +3 |\n### 🥇 Vàng — Điểm +3 · Xu hướng: Tăng\n- **Hỗ trợ / Kháng cự:** 1,900 / 2,000")]
    s[CRI] = [text("### 🎯 Bảng sức mạnh\n| Tài sản | Điểm |\n|---|---|\n| Vàng | +1 |\n### 🥇 Vàng — Điểm +1 · Xu hướng: Tăng nhẹ\n- **Hỗ trợ / Kháng cự:** 4,000 / 4,200")]
    http = FakeHTTP(s)
    sess = session()
    sess.data = lean_data()
    sess.feedback = "Tài sản đang dự báo kém: Vàng (2/10)"
    report = ManagerAgent(GroqBackend("k", "m", post=http, sleep=lambda _: None), lean=True, enable_critic=True).run(sess)

    # Critic đã nhận cảnh báo lỗi S/R lệch >25% và bản sửa của Critic được dùng trong báo cáo
    cri_prompt = next(c for c in http.calls if CRI in c["messages"][0]["content"])["messages"][1]["content"]
    assert "LỖI BẮT BUỘC SỬA" in cri_prompt and "1,900" in cri_prompt and "<hieu_suat_gan_day>" in cri_prompt
    assert "4,000 / 4,200" in report and "1,900 / 2,000" not in report
    # Tóm tắt nhanh đã được sửa lại từ 1.945 -> 4.100
    assert "4.100 USD/oz" in report and "1.945" not in report


def test_fallback_backend_switches_provider_on_failure():
    from market_agents.backends.fallback import FallbackBackend
    from market_agents.llm import AgentResult

    class BrokenBackend:
        model = "broken-model"

        def run(self, agent, prompt):
            raise AgentError("quota exhausted")

    class GoodBackend:
        model = "backup-gemini"

        def run(self, agent, prompt):
            return AgentResult(text="OK từ backup")

    fb = FallbackBackend(BrokenBackend(), [("gemini", GoodBackend)])
    out = fb.run(Agent(name="x", system="X"), "hi")
    assert out.text == "OK từ backup" and fb.model == "backup-gemini"


def test_yield_change_is_shown_in_points():
    from market_agents.datafeeds import MarketData, Quote, render_price_list

    data = MarketData(now=session().now, quotes=[Quote("Lợi suất US 10Y (%)", "^TNX", 4.983, 2.45, None)])
    assert "- **Lợi suất US 10Y (%):** 4.983 (+0.12 điểm %)" in render_price_list(data)


def test_github_models_and_openrouter_backends(monkeypatch):
    from market_agents.backends.github_models import GITHUB_MODELS_API_URL, GitHubModelsBackend
    from market_agents.backends.openrouter import OPENROUTER_API_URL, OpenRouterBackend

    seen = []

    def post(url, headers, body, timeout):
        seen.append((url, headers, body))
        return text("OK")

    gh = GitHubModelsBackend("gh_tok", "openai/gpt-4.1", ["openai/gpt-4.1-mini"], post=post)
    assert gh.run(Agent(name="x", system="X"), "hi").text == "OK"
    assert seen[0][0] == GITHUB_MODELS_API_URL and "X-GitHub-Api-Version" in seen[0][1]

    orr = OpenRouterBackend("or_tok", "openrouter/free", post=post)
    assert orr.run(Agent(name="x", system="X"), "hi").text == "OK"
    assert seen[1][0] == OPENROUTER_API_URL and "HTTP-Referer" in seen[1][1]

    for var in ("MARKET_AGENTS_PROVIDER", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                "GITHUB_MODELS_TOKEN", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GITHUB_MODELS_TOKEN", "tok")
    s_gh = Settings()
    assert s_gh.provider == "github" and s_gh.lean is True
    assert isinstance(make_backend(s_gh), GitHubModelsBackend)

    monkeypatch.delenv("GITHUB_MODELS_TOKEN", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_k")
    s_or = Settings()
    assert s_or.provider == "openrouter" and s_or.lean is True
    assert isinstance(make_backend(s_or), OpenRouterBackend)

