"""Kiểm thử lớp kiểm định tự động bằng code (validator.py)."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from market_agents import quant, validator
from market_agents.datafeeds import CalendarEvent, MarketData, Quote

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 12, 23, 18, 0, tzinfo=VN)


def sample_data() -> MarketData:
    quotes = [
        Quote("DXY (chỉ số USD)", "DX-Y.NYB", 106.2, 0.1, NOW),
        Quote("Vàng (XAU, futures)", "GC=F", 3622.2, 0.4, NOW),
        Quote("Bitcoin (BTC/USD)", "BTC-USD", 47191.0, 5.2, NOW),
        Quote("Dầu Brent", "BZ=F", 88.3, -2.0, NOW),
        Quote("Đồng (copper)", "HG=F", 5.45, 1.0, NOW),
        Quote("Bạc (futures)", "SI=F", 41.5, 1.2, NOW),
    ]
    btc_tech = quant.TechSnapshot(
        name="Bitcoin (BTC/USD)", symbol="BTC-USD", price=47191.0,
        change_1d=5.2, rsi14=76.0, atr14_pct=2.5,
    )
    events = [CalendarEvent(NOW + timedelta(hours=3), "USD", "Core PCE m/m", "High", "0.2%", "0.3%")]
    return MarketData(now=NOW, quotes=quotes, technicals=[btc_tech], events=events, calendar_ok=True)


def test_validator_catches_hallucinated_sr_direction_mismatch_and_overextension():
    bad_strategist = """### 🎯 Bảng sức mạnh
| Tài sản | Điểm (−5..+5) | Ngắn hạn | Trung hạn |
|---|---|---|---|
| USD | +2 | ↑ | ↑ |
| Vàng | +2 | ↑ | ↑ |
| Bitcoin | +4 | ↑ mạnh | ↑ |
| Dầu | -2 | ↓ | ↓ |
| Đồng | +2 | ↑ | ↑ |

### 💵 USD — Điểm +2 · Xu hướng: Giảm mạnh
- **Hỗ trợ / Kháng cự:** 105.8 / 106.8
- **Kịch bản chính (60%):** a
- **Kịch bản ngược (50%):** b

### 🥇 Vàng — Điểm +2 · Xu hướng: Tăng
- **Hỗ trợ / Kháng cự:** 1,945 / 1,980 USD/oz
- **Kịch bản chính (60%):** a
- **Kịch bản ngược (40%):** b

### ₿ Bitcoin — Điểm +4 · Xu hướng: Tăng mạnh
- **Hỗ trợ / Kháng cự:** 45,500 / 48,500 USD
"""
    rep = validator.validate_strategist_output(bad_strategist, sample_data())
    assert not rep.ok
    joined_err = "\n".join(rep.errors)
    joined_warn = "\n".join(rep.warnings)
    assert "thiếu điểm cho: Bạc" in joined_err
    assert "điểm dương (+2) nhưng tiêu đề ghi xu hướng giảm" in joined_err
    assert "1,945" in joined_err  # phát hiện ảo giác giá vàng 1.945 vs 3.622
    assert "110%" in joined_warn  # tổng xác suất kịch bản != 100%
    assert "kéo giãn quá mức" in joined_warn  # cảnh báo đuổi giá BTC khi RSI=76
    assert "Core PCE" in joined_warn  # sắp công bố dữ liệu đỏ Mỹ nhưng mọi tài sản đều |điểm| >= 2


def test_validate_summary_prices_detects_old_gold_and_btc():
    data = sample_data()
    bad_summary = (
        "## 📌 Tóm tắt nhanh\n"
        "- **Vàng:** Điểm -2, giảm, hỗ trợ 1.945 USD/oz, kháng cự 1.975 USD/oz.\n"
        "- **BTC:** Điểm +1, tăng nhẹ, hỗ trợ 24 500 USD.\n"
    )
    errs = validator.validate_summary_prices(bad_summary, data)
    assert len(errs) >= 1 and any("Vàng" in e for e in errs)

    good_summary = (
        "## 📌 Tóm tắt nhanh\n"
        "- **USD (DXY):** tăng lên 106.436 (+0.2%).\n"
        "- **Vàng:** tăng +0.4% quanh 3.622 USD/oz, hỗ trợ 3.580.\n"
        "- **BTC:** dao động quanh 47.191 USD.\n"
    )
    assert validator.validate_summary_prices(good_summary, data) == []
