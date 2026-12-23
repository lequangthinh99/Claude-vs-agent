"""Kiểm thử bộ chỉ báo kỹ thuật thuần Python (quant.py)."""
from __future__ import annotations

from market_agents import quant


def test_compute_rsi_and_atr():
    rising = [100.0 + i for i in range(30)]
    assert quant.compute_rsi(rising, 14) == 100.0

    falling = [130.0 - i for i in range(30)]
    assert quant.compute_rsi(falling, 14) == 0.0

    # Chuỗi quá ngắn -> None
    assert quant.compute_rsi([100.0, 101.0], 14) is None

    highs = [c + 2.0 for c in rising]
    lows = [c - 2.0 for c in rising]
    atr_pct = quant.compute_atr_pct(highs, lows, rising, 14)
    assert atr_pct is not None and 2.5 < atr_pct < 3.5


def test_compute_technicals_extended_and_render():
    # 55 phiên đi ngang quanh 100 rồi phiên cuối nhảy vọt +15% -> quá mua & kéo giãn
    closes = [100.0 + (i % 3) * 0.2 for i in range(54)] + [115.0]
    highs = [c + 0.5 for c in closes]
    lows = [c - 0.5 for c in closes]
    snap = quant.compute_technicals("Vàng", "GC=F", closes=closes, highs=highs, lows=lows)
    assert snap is not None
    assert snap.ma20 is not None and snap.ma50 is not None
    assert snap.rsi14 is not None and snap.rsi14 > 72
    assert snap.extended is True
    assert snap.low_20d is not None and snap.high_20d == 115.5

    rendered = "\n".join(quant.render_technicals([snap]))
    assert "Chỉ báo kỹ thuật" in rendered
    assert "Vàng" in rendered and "⚠️ kéo giãn" in rendered
