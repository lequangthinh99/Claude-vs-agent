"""Chấm lại nhận định kỳ trước bằng giá thực tế (không dùng AI) & tạo phản hồi tự học.

Mỗi phiên lưu ảnh chụp `reports/data/<ngày>-<phiên>.json` gồm giá và điểm sức mạnh (−5..+5).
Phiên sau chấm cả ngắn hạn (1 phiên) lẫn xu hướng (3–5 ngày) với ngưỡng đi ngang theo biến động
riêng của từng tài sản, đồng thời trích xuất `<hieu_suat_gan_day>` đưa ngược vào Agent Nhận định.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .datafeeds import MarketData

log = logging.getLogger(__name__)

# (tên hiển thị, mã giá dùng để chấm, từ khoá nhận diện dòng trong bảng sức mạnh)
ASSETS: list[tuple[str, str, tuple[str, ...]]] = [
    ("USD (DXY)", "DX-Y.NYB", ("usd", "dxy")),
    ("Vàng", "GC=F", ("vàng", "xau")),
    ("Bitcoin", "BTC-USD", ("bitcoin", "btc")),
    ("Dầu Brent", "BZ=F", ("dầu", "brent", "wti", "oil")),
    ("Đồng", "HG=F", ("đồng", "copper")),
    ("Bạc", "SI=F", ("bạc",)),
]
FLAT_PCT = 0.15  # ngưỡng mặc định cho judge() độc lập
# Ngưỡng đi ngang chuẩn hóa theo độ biến động đặc trưng từng tài sản (% / phiên)
FLAT_PCT_BY_ASSET: dict[str, float] = {
    "DX-Y.NYB": 0.15,
    "GC=F": 0.35,
    "HG=F": 0.45,
    "SI=F": 0.50,
    "BZ=F": 0.65,
    "BTC-USD": 1.00,
}
HISTORY = 30  # số phiên gần nhất dùng để tính tỷ lệ đúng
_MINUS = str.maketrans({"−": "-", "‑": "-", "–": "-", "—": "-", "＋": "+"})
_SCORE_BLOCK_RE = re.compile(r"<!--\s*SCORES\s*:\s*(\{.*?\})\s*-->", re.S)


def extract_scores(text: str) -> dict[str, int]:
    """Đọc điểm từng tài sản từ khối JSON `<!-- SCORES: {...} -->` (nếu có) hoặc bảng sức mạnh Markdown."""
    scores: dict[str, int] = {}
    valid_symbols = {sym for _, sym, _ in ASSETS}

    # 1. Ưu tiên khối JSON có cấu trúc nếu agent cung cấp
    m_block = _SCORE_BLOCK_RE.search(text)
    if m_block:
        try:
            parsed = json.loads(m_block.group(1))
            if isinstance(parsed, dict):
                for key, val in parsed.items():
                    sym = key if key in valid_symbols else _match_symbol(str(key))
                    if sym and isinstance(val, (int, float)) and -5 <= int(val) <= 5:
                        scores[sym] = int(val)
        except ValueError:
            pass

    # 2. Đọc từ bảng Markdown (bổ sung mọi mã còn thiếu)
    for line in text.splitlines():
        if not line.strip().startswith("|") or any(mark in line for mark in "✅❌➖"):
            continue  # bỏ qua dòng không phải bảng và bảng đối chiếu kỳ trước (điểm cũ)
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        match = re.fullmatch(r"\**([+-]?\d)\**", cells[1].translate(_MINUS).replace(" ", ""))
        if not match:
            continue
        sym = _match_symbol(cells[0])
        if sym and sym not in scores:
            val = int(match.group(1))
            if -5 <= val <= 5:
                scores[sym] = val
    return scores


def _match_symbol(label: str) -> str | None:
    name = label.lower()
    for _, symbol, keys in ASSETS:
        if any(k in name for k in keys):
            return symbol
    return None


def _dir(settings: Settings) -> Path:
    return settings.reports_dir / "data"


def save_snapshot(settings: Settings, stem: str, data: MarketData, report: str) -> Path | None:
    scores = extract_scores(report)
    prices = {symbol: p for _, symbol, _ in ASSETS if (p := data.price(symbol)) is not None}
    if not prices:
        return None
    _dir(settings).mkdir(parents=True, exist_ok=True)
    path = _dir(settings) / f"{stem}.json"
    path.write_text(json.dumps({"time": data.now.isoformat(), "prices": prices, "scores": scores},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def _order(path: Path) -> tuple[str, int]:
    day, _, kind = path.stem.rpartition("-")
    return (day, {"morning": 0, "evening": 1}.get(kind, 2))


def load_snapshots(settings: Settings, exclude_stem: str) -> list[dict]:
    """Các ảnh chụp trước phiên hiện tại, cũ nhất trước."""
    if not _dir(settings).exists():
        return []
    out = []
    for path in sorted((p for p in _dir(settings).glob("*.json") if p.stem != exclude_stem), key=_order):
        try:
            snap = json.loads(path.read_text(encoding="utf-8"))
            snap["stem"] = path.stem
            out.append(snap)
        except (ValueError, OSError):
            log.warning("Bỏ qua ảnh chụp hỏng: %s", path)
    return out


@dataclass
class Verdict:
    name: str
    score: int
    change_pct: float
    result: str  # "đúng" | "sai" | "đi ngang" | "trung tính"
    symbol: str = ""


def judge(score: int, change_pct: float, flat_pct: float = FLAT_PCT) -> str:
    if score == 0:
        return "trung tính"
    if abs(change_pct) < flat_pct:
        return "đi ngang"
    return "đúng" if (score > 0) == (change_pct > 0) else "sai"


def evaluate(snapshot: dict, prices_now: dict[str, float]) -> list[Verdict]:
    verdicts = []
    for name, symbol, _ in ASSETS:
        score = snapshot.get("scores", {}).get(symbol)
        then = snapshot.get("prices", {}).get(symbol)
        now = prices_now.get(symbol)
        if score is None or not then or not now:
            continue
        change = (now / then - 1) * 100
        flat = FLAT_PCT_BY_ASSET.get(symbol, FLAT_PCT)
        verdicts.append(Verdict(name, score, change, judge(score, change, flat), symbol=symbol))
    return verdicts


def _horizon_stats(snaps: list[dict], prices_now: dict[str, float], horizon: int) -> tuple[int, int]:
    """Tính (số đúng, tổng số có hướng) ở khung `horizon` phiên."""
    all_points = [*snaps, {"prices": prices_now, "scores": {}}]
    hits = counted = 0
    for i in range(len(snaps)):
        if i + horizon >= len(all_points):
            break
        for v in evaluate(snaps[i], all_points[i + horizon].get("prices", {})):
            if v.result == "đúng":
                hits += 1
                counted += 1
            elif v.result == "sai":
                counted += 1
    return hits, counted


def scorecard(settings: Settings, data: MarketData, exclude_stem: str) -> str:
    """Mục "Đối chiếu nhận định kỳ trước" (Markdown, không có tiêu đề). Rỗng nếu chưa có gì để chấm."""
    snaps = load_snapshots(settings, exclude_stem)[-HISTORY:]
    if not snaps:
        return ""
    prices_now = {symbol: p for _, symbol, _ in ASSETS if (p := data.price(symbol)) is not None}
    latest = evaluate(snaps[-1], prices_now)
    if not latest:
        return ""
    # Lịch sử 1 phiên: mỗi ảnh chụp chấm bằng ảnh kế tiếp; ảnh mới nhất chấm bằng giá hiện tại.
    history = [v for a, b in zip(snaps, snaps[1:]) for v in evaluate(a, b.get("prices", {}))] + latest
    hits = sum(v.result == "đúng" for v in history)
    counted = sum(v.result in ("đúng", "sai") for v in history)
    lines = []
    marks = {"đúng": "✅ đúng chiều", "sai": "❌ sai chiều", "đi ngang": "➖ đi ngang", "trung tính": "➖ trung tính"}
    for v in latest:
        lines.append(f"- **{v.name}:** điểm {v.score:+d} → giá {v.change_pct:+.2f}% {marks[v.result]}")
    if counted:
        lines.append(f"- **Tỷ lệ đúng chiều ({len(snaps)} phiên gần nhất):** {hits}/{counted} ({hits / counted:.0%})")

    # Đa khung (3 ngày / 5 ngày) & tín hiệu mạnh khi đủ lịch sử
    multi: list[str] = []
    for h, label in ((6, "3 ngày"), (10, "5 ngày")):
        hh, cc = _horizon_stats(snaps, prices_now, h)
        if cc >= 6:
            multi.append(f"{label}: {hh}/{cc} ({hh / cc:.0%})")
    if multi:
        lines.append(f"- **Xu hướng trung hạn:** {' · '.join(multi)}")

    strong = [v for v in history if abs(v.score) >= 3 and v.result in ("đúng", "sai")]
    if len(strong) >= 6:
        sh = sum(v.result == "đúng" for v in strong)
        lines.append(f"- **Tín hiệu mạnh (|điểm| ≥ 3):** {sh}/{len(strong)} ({sh / len(strong):.0%})")

    day, _, kind = snaps[-1]["stem"].rpartition("-")
    label = f"{'sáng' if kind == 'morning' else 'chiều'} {day[8:10]}/{day[5:7]}"
    lines.append(
        f"- **Cách chấm:** so chiều điểm bản tin {label} với biến động giá tới nay; ngưỡng đi ngang theo biến động "
        "từng tài sản (DXY 0.15%, Vàng 0.35%, Đồng 0.45%, Bạc 0.50%, Dầu 0.65%, BTC 1.00%)."
    )
    return "\n".join(lines)


def performance_feedback(settings: Settings, data: MarketData | None, exclude_stem: str, window: int = 16) -> str:
    """Tạo bản phản hồi ngắn (~120 từ) bơm cho Agent Nhận định & Phản biện để tự hiệu chuẩn bias."""
    snaps = load_snapshots(settings, exclude_stem)[-window:]
    if len(snaps) < 3:
        return ""
    prices_now = {symbol: p for _, symbol, _ in ASSETS if data and (p := data.price(symbol)) is not None}
    all_points = [*snaps, *([{"prices": prices_now, "scores": {}}] if prices_now else [])]

    per_asset: dict[str, list[str]] = {name: [] for name, _, _ in ASSETS}
    zeros = total_scores = 0
    chase_same = chase_total = 0

    for idx, snap in enumerate(snaps):
        for sc in snap.get("scores", {}).values():
            total_scores += 1
            if sc == 0:
                zeros += 1
        if idx + 1 < len(all_points):
            for v in evaluate(snap, all_points[idx + 1].get("prices", {})):
                if v.result in ("đúng", "sai"):
                    per_asset[v.name].append(v.result)
        if idx > 0:
            prev_prices = snaps[idx - 1].get("prices", {})
            cur_prices = snap.get("prices", {})
            for _, sym, _ in ASSETS:
                sc = snap.get("scores", {}).get(sym)
                p0, p1 = prev_prices.get(sym), cur_prices.get(sym)
                if sc and p0 and p1:
                    past_ret = (p1 / p0 - 1) * 100
                    if abs(past_ret) >= FLAT_PCT_BY_ASSET.get(sym, FLAT_PCT):
                        chase_total += 1
                        if (sc > 0) == (past_ret > 0):
                            chase_same += 1

    lines = [f"Hiệu suất {len(snaps)} phiên gần nhất (dùng để tự hiệu chuẩn, KHÔNG chép nguyên văn vào báo cáo):"]
    weak_assets: list[str] = []
    for name, results in per_asset.items():
        if len(results) >= 3:
            acc = sum(r == "đúng" for r in results) / len(results)
            if acc < 0.45:
                weak_assets.append(f"{name} ({sum(r == 'đúng' for r in results)}/{len(results)}, {acc:.0%})")
    if weak_assets:
        lines.append(f"- Tài sản đang dự báo kém: {', '.join(weak_assets)} → hạ điểm tự tin, ưu tiên điểm 0 khi tín hiệu hỗn hợp.")

    if chase_total >= 6 and (chase_same / chase_total) >= 0.60:
        lines.append(
            f"- Cảnh báo đuổi giá: {chase_same}/{chase_total} ({chase_same / chase_total:.0%}) điểm số gần đây chỉ lặp lại "
            "chiều phiên vừa qua. Hãy kiểm tra RSI/ATR và mức độ priced-in trước khi chấm cùng chiều."
        )

    if total_scores >= 12 and (zeros / total_scores) < 0.10:
        lines.append(
            f"- Tỷ lệ cho điểm 0 quá thấp ({zeros}/{total_scores}, {zeros / total_scores:.0%}). "
            "Điểm 0 là lựa chọn chuẩn khi thị trường đi ngang hoặc sắp công bố dữ liệu đỏ."
        )

    h6, c6 = _horizon_stats(snaps, prices_now, 6) if prices_now else (0, 0)
    if c6 >= 6:
        lines.append(f"- Độ chính xác khung 3 ngày gần đây: {h6}/{c6} ({h6 / c6:.0%}) — hãy ưu tiên xu hướng 1–5 ngày thay vì nhiễu vài giờ.")

    return "\n".join(lines) if len(lines) > 1 else ""
