"""Tính chỉ báo kỹ thuật & vùng hỗ trợ/kháng cự khách quan bằng Python thuần (0 phụ thuộc ngoài).

Cung cấp bối cảnh kỹ thuật thật (MA20/MA50, RSI14, ATR14%, biên 5d/20d, cờ quá nóng/quá bán)
để Agent Nhận định và Phản biện neo ngưỡng giá thay vì suy đoán hay đuổi giá.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TechSnapshot:
    name: str
    symbol: str
    price: float
    change_1d: float | None = None
    change_5d: float | None = None
    change_20d: float | None = None
    ma20: float | None = None
    ma50: float | None = None
    rsi14: float | None = None
    atr14_pct: float | None = None
    low_5d: float | None = None
    high_5d: float | None = None
    low_20d: float | None = None
    high_20d: float | None = None
    pivot_s1: float | None = None
    pivot_r1: float | None = None

    @property
    def trend_label(self) -> str:
        if self.ma20 is None:
            return "chưa rõ"
        if self.ma50 is not None:
            if self.price > self.ma20 > self.ma50:
                return "tăng (>MA20>MA50)"
            if self.price < self.ma20 < self.ma50:
                return "giảm (<MA20<MA50)"
            if self.price > self.ma20:
                return "hồi (>MA20)"
            return "yếu (<MA20)"
        return "trên MA20" if self.price >= self.ma20 else "dưới MA20"

    @property
    def rsi_state(self) -> str:
        if self.rsi14 is None:
            return ""
        if self.rsi14 >= 72:
            return "quá mua"
        if self.rsi14 <= 28:
            return "quá bán"
        if self.rsi14 >= 60:
            return "mạnh"
        if self.rsi14 <= 40:
            return "yếu"
        return "trung tính"

    @property
    def extended(self) -> bool:
        """Giá đang ở trạng thái kéo giãn quá mức (quá mua/bán hoặc chạy >1.5x ATR ngày) — cảnh báo đuổi giá."""
        if self.rsi14 is not None and (self.rsi14 >= 72 or self.rsi14 <= 28):
            return True
        if self.atr14_pct and self.change_1d is not None and abs(self.change_1d) >= 1.5 * self.atr14_pct:
            return True
        return False

    @property
    def support_zone(self) -> tuple[float, float] | None:
        """Vùng hỗ trợ gần khách quan (ưu tiên đáy 20d / đáy 5d / MA20 / S1 dưới giá hiện tại)."""
        cands = [x for x in (self.low_20d, self.low_5d, self.ma20, self.pivot_s1)
                 if x is not None and x <= self.price * 1.002]
        if not cands:
            return (self.low_20d, self.low_5d) if (self.low_20d and self.low_5d) else None
        cands.sort()
        return (cands[0], cands[-1])

    @property
    def resistance_zone(self) -> tuple[float, float] | None:
        """Vùng kháng cự gần khách quan (ưu tiên đỉnh 5d / đỉnh 20d / MA20 / R1 trên giá hiện tại)."""
        cands = [x for x in (self.high_5d, self.high_20d, self.ma20, self.pivot_r1)
                 if x is not None and x >= self.price * 0.998]
        if not cands:
            return (self.high_5d, self.high_20d) if (self.high_5d and self.high_20d) else None
        cands.sort()
        return (cands[0], cands[-1])


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    """Wilder's RSI(period). Trả về None nếu không đủ dữ liệu."""
    if len(closes) < period + 1:
        return None
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for g, l in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def compute_atr_pct(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> float | None:
    """ATR(period) biểu diễn theo % của giá đóng cửa gần nhất."""
    n = min(len(highs), len(lows), len(closes))
    if n < period + 1 or closes[-1] <= 0:
        return None
    trs: list[float] = []
    for i in range(1, n):
        h, l, prev_c = highs[i], lows[i], closes[i - 1]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    if len(trs) < period:
        return None
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return (atr / closes[-1]) * 100.0


def compute_technicals(
    name: str,
    symbol: str,
    closes: list[float],
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    current_price: float | None = None,
) -> TechSnapshot | None:
    """Tính đầy đủ bộ chỉ báo kỹ thuật từ chuỗi OHLC ngày (cũ nhất -> mới nhất)."""
    clean_c = [float(c) for c in closes if c is not None]
    if len(clean_c) < 2:
        return None
    price = float(current_price) if current_price is not None else clean_c[-1]
    if price <= 0:
        return None

    # Đồng bộ OHLC theo các chỉ số hợp lệ
    ohlc: list[tuple[float, float, float]] = []
    if highs and lows and len(highs) == len(closes) and len(lows) == len(closes):
        for h, l, c in zip(highs, lows, closes):
            if h is not None and l is not None and c is not None:
                ohlc.append((float(h), float(l), float(c)))

    c_series = [x[2] for x in ohlc] if len(ohlc) >= 2 else clean_c
    h_series = [x[0] for x in ohlc] if len(ohlc) >= 2 else c_series
    l_series = [x[1] for x in ohlc] if len(ohlc) >= 2 else c_series

    change_1d = (price / c_series[-2] - 1) * 100 if len(c_series) >= 2 and c_series[-2] else None
    change_5d = (price / c_series[-6] - 1) * 100 if len(c_series) >= 6 and c_series[-6] else None
    change_20d = (price / c_series[-21] - 1) * 100 if len(c_series) >= 21 and c_series[-21] else None

    ma20 = _sma(c_series, 20)
    ma50 = _sma(c_series, 50)
    rsi14 = compute_rsi(c_series, 14)
    atr14_pct = compute_atr_pct(h_series, l_series, c_series, 14) if len(ohlc) >= 15 else None

    low_5d = min(l_series[-5:]) if len(l_series) >= 5 else min(l_series)
    high_5d = max(h_series[-5:]) if len(h_series) >= 5 else max(h_series)
    low_20d = min(l_series[-20:]) if len(l_series) >= 20 else min(l_series)
    high_20d = max(h_series[-20:]) if len(h_series) >= 20 else max(h_series)

    # Classic Pivot S1 / R1 từ nến trước đó (hoặc nến gần nhất nếu chỉ có 1)
    ref_idx = -2 if len(ohlc) >= 2 else -1
    pivot_s1 = pivot_r1 = None
    if ohlc:
        rh, rl, rc = ohlc[ref_idx]
        pivot = (rh + rl + rc) / 3.0
        pivot_s1 = 2.0 * pivot - rh
        pivot_r1 = 2.0 * pivot - rl

    return TechSnapshot(
        name=name,
        symbol=symbol,
        price=price,
        change_1d=change_1d,
        change_5d=change_5d,
        change_20d=change_20d,
        ma20=ma20,
        ma50=ma50,
        rsi14=rsi14,
        atr14_pct=atr14_pct,
        low_5d=low_5d,
        high_5d=high_5d,
        low_20d=low_20d,
        high_20d=high_20d,
        pivot_s1=pivot_s1,
        pivot_r1=pivot_r1,
    )


def _fmt_num(val: float | None) -> str:
    if val is None:
        return "—"
    if abs(val) >= 1000:
        return f"{val:,.1f}"
    if abs(val) >= 10:
        return f"{val:.2f}"
    return f"{val:.3f}".rstrip("0").rstrip(".")


def _fmt_pct(val: float | None) -> str:
    return f"{val:+.1f}%" if val is not None else "—"


def render_technicals(techs: list[TechSnapshot]) -> list[str]:
    """Bảng kỹ thuật gọn cho Agent Phân tích, Nhận định & Phản biện neo S/R và tránh đuổi giá."""
    if not techs:
        return []
    lines = [
        "",
        "### Chỉ báo kỹ thuật & Vùng Hỗ trợ / Kháng cự thật (tính bằng code từ OHLC 3 tháng)",
        "BẮT BUỘC neo Hỗ trợ/Kháng cự quanh biên 5d–20d và MA20/50 dưới đây; không tự bịa mốc giá.",
        "| Tài sản | 5d / 20d | Xu hướng (MA20/50) | RSI14 | ATR% | Hỗ trợ 20d–5d | Kháng cự 5d–20d | Lưu ý |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for t in techs:
        rsi = f"{t.rsi14:.0f} ({t.rsi_state})" if t.rsi14 is not None else "—"
        atr = f"{t.atr14_pct:.1f}%" if t.atr14_pct is not None else "—"
        sup = f"{_fmt_num(t.low_20d)}–{_fmt_num(t.low_5d)}"
        res = f"{_fmt_num(t.high_5d)}–{_fmt_num(t.high_20d)}"
        note = "⚠️ kéo giãn (tránh đuổi giá)" if t.extended else "bình thường"
        ma_str = f"{t.trend_label} ({_fmt_num(t.ma20)})" if t.ma20 is not None else t.trend_label
        lines.append(
            f"| {t.name} | {_fmt_pct(t.change_5d)} / {_fmt_pct(t.change_20d)} | {ma_str} | "
            f"{rsi} | {atr} | {sup} | {res} | {note} |"
        )
    return lines
