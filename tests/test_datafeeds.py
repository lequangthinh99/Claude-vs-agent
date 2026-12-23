"""Kiểm thử nguồn dữ liệu miễn phí (không gọi mạng)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from market_agents import datafeeds

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 2, 6, 35, tzinfo=VN)

YAHOO = {"chart": {"result": [{
    "meta": {"regularMarketPrice": 4100.0, "previousClose": 4000.0, "regularMarketTime": 1793570000},
    "indicators": {"quote": [{"close": [3990.0, 4000.0, None, 4100.0]}]},
}]}}

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Fed holds rates</title><link>https://a.com/1</link>
<pubDate>Sun, 01 Nov 2026 22:00:00 GMT</pubDate><description>&lt;p&gt;Powell says &amp;amp; more&lt;/p&gt;</description></item>
<item><title>Old news</title><link>https://a.com/0</link><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>BTC jumps</title><link href="https://b.com/x"/><updated>2026-11-01T23:30:00Z</updated>
<summary>Bitcoin rose 5%</summary></entry></feed>"""


def test_parse_yahoo():
    q = datafeeds.parse_yahoo_chart("Vàng", "GC=F", YAHOO)
    assert q.price == 4100.0 and round(q.change_pct, 2) == 2.5
    # Khi range=3mo không có previousClose, phải lấy closes[-2] chứ không lấy chartPreviousClose (3 tháng trước).
    three_mo = {"chart": {"result": [{
        "meta": {"regularMarketPrice": 106.44, "chartPreviousClose": 100.0},
        "indicators": {"quote": [{"close": [100.0, 106.0, 106.44]}]},
    }]}}
    q2 = datafeeds.parse_yahoo_chart("DXY", "DX-Y.NYB", three_mo)
    assert round(q2.change_pct, 2) == round((106.44 / 106.0 - 1) * 100, 2)


def test_parse_feeds_and_filter(monkeypatch):
    since = datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(datafeeds, "_get", lambda url: RSS)
    items = datafeeds.fetch_feed("A", "u", since)
    assert [i.title for i in items] == ["Fed holds rates"]
    assert items[0].summary == "Powell says & more"
    atom = datafeeds.parse_feed("B", ATOM)
    assert atom[0].link == "https://b.com/x" and atom[0].published.hour == 23


def test_collect_renders_and_tolerates_failures(monkeypatch):
    def fake_get(url):
        if "yahoo" in url:
            if "GC%3DF" in url or "GC=F" in url:
                return json.dumps(YAHOO).encode()
            raise OSError("blocked")
        if "coindesk" in url:
            return ATOM
        raise OSError("blocked")

    monkeypatch.setattr(datafeeds, "_get", fake_get)
    data = datafeeds.collect_data(NOW)
    text = datafeeds.render_data(data)
    assert "| Vàng (XAU, futures) | 4,100.00 | +2.50% |" in text
    # Agent chỉ thấy mã trích dẫn; link thật do code chèn lại sau.
    assert "[T1]" in text and "BTC jumps" in text and "https://b.com/x" not in text
    assert "Không lấy được lịch" in text and not data.calendar_ok
    assert datafeeds.resolve_refs("- **BTC:** tăng 5% [T1]", data) == "- **BTC:** tăng 5% ([CoinDesk](https://b.com/x))"


def test_parse_flow_and_render():
    payload = {"chart": {"result": [{"indicators": {"quote": [{
        "close": [100, 101, None, 102, 103, 104, 105, 110],
        "volume": [1000, 1000, None, 1000, 1000, 1000, 1000, 2000],
    }]}}]}}
    f = datafeeds.parse_flow("Vàng (GLD)", "GLD", "world", payload)
    assert round(f.change_1d, 2) == 4.76 and round(f.change_5d, 2) == round((110 / 101 - 1) * 100, 2)
    assert f.volume_ratio == 2.0
    weak = datafeeds.FlowStat("TLT", "TLT", "world", -0.5, -2.0, 0.8)
    lines = "\n".join(datafeeds.render_flows([weak, f]))
    assert lines.index("Vàng (GLD)") < lines.index("TLT")        # xếp theo % 5 ngày
    assert "| Vàng (GLD) | +4.8% | +8.9% | 2.0x |" in lines
    assert "Việt Nam: không lấy được dữ liệu" in lines


def test_calendar_keeps_only_upcoming_important_events_in_vn_time():
    payload = [
        {"title": "CPI m/m", "country": "USD", "date": "2026-11-02T08:30:00-05:00", "impact": "High",
         "forecast": "0.3%", "previous": "0.6%"},
        {"title": "Low thing", "country": "USD", "date": "2026-11-02T09:00:00-05:00", "impact": "Low"},
        {"title": "Retail", "country": "AUD", "date": "2026-11-02T09:00:00-05:00", "impact": "High"},
        {"title": "Medium EU", "country": "EUR", "date": "2026-11-02T09:00:00-05:00", "impact": "Medium"},
        {"title": "Past", "country": "USD", "date": "2026-11-01T08:30:00-05:00", "impact": "High"},
        {"title": "Far", "country": "USD", "date": "2026-11-05T08:30:00-05:00", "impact": "High"},
        {"title": "Bad date", "country": "USD", "date": "", "impact": "High"},
    ]
    events = datafeeds.parse_calendar(payload, NOW)
    assert [e.title for e in events] == ["CPI m/m"]
    data = datafeeds.MarketData(now=NOW, events=events, calendar_ok=True)
    # 08:30 giờ New York (UTC-5) = 20:30 giờ Việt Nam
    assert datafeeds.render_calendar(data) == ["- **20:30 02/11** 🔴 Mỹ: CPI m/m — dự báo 0.3% · kỳ trước 0.6%"]
    assert datafeeds.render_calendar(datafeeds.MarketData(now=NOW)) == []


def test_vn_index_and_gold_conversion():
    q = datafeeds.parse_entrade("VN-Index", "VNINDEX", {"t": [1794189600, 1794276000], "c": [1714.32, 1743.07]})
    assert q.price == 1743.07 and round(q.change_pct, 2) == 1.68
    assert datafeeds.parse_entrade("VN-Index", "VNINDEX", {"c": []}) is None
    data = datafeeds.MarketData(now=NOW, quotes=[
        q, datafeeds.Quote("Vàng", "GC=F", 4000.0, None, None), datafeeds.Quote("USD/VND", "VND=X", 25000.0, None, None)])
    assert round(datafeeds.gold_vnd_per_luong(data), 1) == 120.6
    table = "\n".join(datafeeds.render_prices(data))
    assert "| VN-Index | 1,743.07 | +1.68% | phiên 10/11 |" in table and "| 120.6 |" in table


def test_news_dedupe_and_refs():
    t = datetime(2026, 11, 1, 22, 0, tzinfo=timezone.utc)
    news = datafeeds.dedupe_news([
        datafeeds.NewsItem("A", "Fed holds rates!", "https://a.com/1", t, ""),
        datafeeds.NewsItem("B", "fed holds rates", "https://b.com/1", t.replace(hour=23), ""),
        datafeeds.NewsItem("C", "Oil falls", "", t.replace(hour=21), ""),
    ])
    assert [(i.ref, i.source) for i in news] == [("T1", "B"), ("T2", "C")]
    data = datafeeds.MarketData(now=NOW, news=news)
    assert datafeeds.resolve_refs("a [T1], b ([T2]) c [T1, T2] d [T99] e", data) == (
        "a ([B](https://b.com/1)), b (C) c ([B](https://b.com/1), C) d e")
    assert datafeeds.resolve_refs("giữ nguyên [T1]", None) == "giữ nguyên"
    # Ký tự ẩn zero-width & dạng "(theo tin T1)"
    assert datafeeds.resolve_refs("Tin [\u200bT1] và (theo tin T1)", data) == (
        "Tin ([B](https://b.com/1)) và ([B](https://b.com/1))")


def test_near_duplicate_news_and_weekend_calendar_and_crypto(monkeypatch):
    t = datetime(2026, 11, 1, 22, 0, tzinfo=timezone.utc)
    # Hai tiêu đề rất giống nhau về cùng 1 sự kiện -> Jaccard gộp còn 1
    news = datafeeds.dedupe_news([
        datafeeds.NewsItem("A", "Oil prices plunge sharply after Middle East tensions ease", "https://a.com/1", t, ""),
        datafeeds.NewsItem("B", "Oil prices plunge sharply as Middle East tensions ease today", "https://b.com/1", t.replace(hour=21), ""),
        datafeeds.NewsItem("C", "Bitcoin surges above key resistance on ETF inflows", "https://c.com/1", t.replace(hour=20), ""),
    ])
    assert len(news) == 2

    # Cuối tuần (Chủ Nhật) fetch_calendar phải gọi cả thisweek lẫn nextweek
    sunday = datetime(2026, 11, 8, 12, 0, tzinfo=VN)
    called_urls = []

    def fake_cal(url):
        called_urls.append(url)
        if "nextweek" in url:
            return json.dumps([{"title": "NFP", "country": "USD", "date": "2026-11-09T08:30:00-05:00",
                                "impact": "High", "forecast": "180K", "previous": "150K"}]).encode()
        return b"[]"

    monkeypatch.setattr(datafeeds, "_get", fake_cal)
    events = datafeeds.fetch_calendar(sunday)
    assert len(called_urls) == 2 and events and events[0].title == "NFP"

    # Crypto Fear & Greed + Funding Rate
    assert datafeeds.parse_crypto_fng({"data": [{"value": "28", "value_classification": "Fear"}, {"value": "35"}]}) == (28, "Fear", 35)
    assert round(datafeeds.parse_btc_funding("binance", {"lastFundingRate": "0.00015"}), 4) == 0.015
    assert round(datafeeds.parse_btc_funding("okx", {"data": [{"fundingRate": "-0.0002"}]}), 4) == -0.02
    sent_lines = "\n".join(datafeeds.render_crypto_sentiment(datafeeds.CryptoSentiment(28, "Fear", 35, 0.035)))
    assert "28/100" in sent_lines and "đòn bẩy long nóng" in sent_lines

