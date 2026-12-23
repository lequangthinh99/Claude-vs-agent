"""Kiểm định tự động đầu ra của Agent bằng code (0 token, chạy tức thì).

Phát hiện trước khi xuất bản / gửi Critic:
- Ảo giác giá hoặc ngưỡng Hỗ trợ/Kháng cự lệch xa giá thật trong MarketData (vd Vàng 1.945 vs 3.610).
- Mâu thuẫn giữa điểm sức mạnh (+ / -) và nhãn xu hướng (Tăng / Giảm).
- Thiếu tài sản trong Bảng sức mạnh.
- Tổng xác suất kịch bản khác 100%.
- Thiên kiến đuổi giá khi tài sản đang kéo giãn quá mức (RSI > 72 / < 28 hoặc > 1.5x ATR).
- Ký tự CJK / ký tự ẩn Unicode / mã trích dẫn [T..] không hợp lệ.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .datafeeds import MarketData
from .tracking import ASSETS, extract_scores

# Các từ khóa tiêu đề mục chi tiết của từng tài sản để soi ngưỡng giá & nhãn xu hướng.
_SECTION_ASSETS: list[tuple[str, str, tuple[str, ...]]] = [
    ("USD (DXY)", "DX-Y.NYB", ("usd", "dxy")),
    ("Vàng", "GC=F", ("vàng", "xau")),
    ("Bitcoin", "BTC-USD", ("bitcoin", "btc")),
    ("Dầu Brent", "BZ=F", ("dầu", "brent", "oil")),
    ("Đồng", "HG=F", ("đồng", "copper")),
    ("Bạc", "SI=F", ("bạc",)),
]

_PRICE_TOLERANCE = 0.25  # Hỗ trợ/Kháng cự lệch > 25% so với giá thật -> khả năng cao là ảo giác giá cũ
_NUM_RE = re.compile(r"(?<![A-Za-zÀ-ỹ\d])(\d{1,3}(?:[., \u00a0\u202f]\d{3})+|\d+(?:[.,]\d+)?)(?!\s*%)")
_PROB_RE = re.compile(r"Kịch bản\s+(?:chính|ngược|phụ|tích cực|tiêu cực)[^()\n]{0,20}\((\d{1,3})\s*%\)", re.I)
_HEADING_SCORE_RE = re.compile(r"Điểm\s*([+-−–]?\d)", re.I)
_UP_WORDS = ("tăng", "↑", "tích cực", "mạnh lên")
_DOWN_WORDS = ("giảm", "↓", "tiêu cực", "suy yếu")
_MINUS = str.maketrans({"−": "-", "‑": "-", "–": "-", "—": "-", "＋": "+"})


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        lines: list[str] = []
        for e in self.errors:
            lines.append(f"- [LỖI BẮT BUỘC SỬA] {e}")
        for w in self.warnings:
            lines.append(f"- [CẢNH BÁO CẦN XEM XÉT] {w}")
        return "\n".join(lines)


def _parse_number(raw: str, ref_price: float) -> float | None:
    """Giải mã số kiểu Việt/Anh (vd 3.620, 3,620, 46.800, 24 500, 5.45) theo quy mô của ref_price."""
    s = re.sub(r"[\u00a0\u202f]", " ", raw.strip())
    if not s:
        return None
    # Dạng có nhóm 3 chữ số cách bởi khoảng trắng (vd 24 500)
    if re.fullmatch(r"\d{1,3}(?: \d{3})+", s):
        return float(s.replace(" ", ""))
    # Dạng có nhóm 3 chữ số cách bởi chấm hoặc phẩy (vd Vàng 3.620, BTC 46,800).
    # Với tài sản < 500 (như DXY 106.436, dầu 88.140), dấu chấm/phẩy trước 3 chữ số là phần thập phân.
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        return float(s.replace(".", "")) if ref_price >= 500 else float(s)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", s):
        return float(s.replace(",", "")) if ref_price >= 500 else float(s.replace(",", "."))
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            return float(s.replace(".", "").replace(",", "."))
        return float(s.replace(",", ""))
    if "," in s:
        # 5,45 -> 5.45
        return float(s.replace(",", "."))
    try:
        return float(s)
    except ValueError:
        return None


def _split_asset_blocks(text: str) -> list[tuple[str, str]]:
    """Tách các mục `### ...` thành cặp (dòng tiêu đề, thân mục)."""
    blocks: list[tuple[str, str]] = []
    cur_head: str | None = None
    cur_lines: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith("### "):
            if cur_head is not None:
                blocks.append((cur_head, "\n".join(cur_lines)))
            cur_head = line.strip()
            cur_lines = []
        elif cur_head is not None:
            cur_lines.append(line)
    if cur_head is not None:
        blocks.append((cur_head, "\n".join(cur_lines)))
    return blocks


def _match_asset(heading: str) -> tuple[str, str] | None:
    low = heading.lower()
    if "bảng sức mạnh" in low or "tương quan" in low or "hàng hoá" in low or "hàng hóa" in low:
        return None
    for name, sym, keys in _SECTION_ASSETS:
        if any(k in low for k in keys):
            return name, sym
    return None


def _check_sr_levels(name: str, symbol: str, body: str, ref_price: float, errors: list[str]) -> None:
    """Kiểm tra các mốc giá trên dòng Hỗ trợ / Kháng cự xem có lệch > 25% so với giá thật không."""
    if ref_price <= 0:
        return
    for line in body.splitlines():
        low = line.lower()
        if "hỗ trợ" not in low and "kháng cự" not in low:
            continue
        # Bỏ phần nhãn đầu dòng
        content = line.split(":", 1)[1] if ":" in line else line
        # Chỉ kiểm tra các số có quy mô giống giá (bỏ năm như 2026 hay điểm nhỏ 1-5 khi giá > 100)
        for m in _NUM_RE.finditer(content):
            val = _parse_number(m.group(1), ref_price)
            if val is None or val <= 0:
                continue
            # Bỏ qua số rất nhỏ (vd "5 ngày", "20 phiên") khi giá tài sản lớn (>= 500)
            if ref_price >= 500 and val < 100:
                continue
            if ref_price >= 30 and val <= 20:
                continue
            rel = abs(val - ref_price) / ref_price
            if rel > _PRICE_TOLERANCE:
                errors.append(
                    f"{name} ({symbol}): mốc hỗ trợ/kháng cự {m.group(1)} lệch {rel:.0%} so với giá thật "
                    f"{ref_price:,.2f} — nghi ngờ ảo giác giá cũ."
                )
                break


def validate_strategist_output(text: str, data: MarketData | None) -> ValidationReport:
    """Kiểm định đầu ra của Agent Nhận định trước khi gửi Critic hoặc ghép báo cáo."""
    report = ValidationReport()
    scores = extract_scores(text)

    # 1. Đủ 6 tài sản trong Bảng sức mạnh
    if data:
        expected = [name for name, sym, _ in ASSETS if data.price(sym) is not None]
        missing = [name for name, sym, _ in ASSETS if data.price(sym) is not None and sym not in scores]
        if expected and missing:
            report.errors.append(f"Bảng sức mạnh thiếu điểm cho: {', '.join(missing)}.")

    # 2. Kiểm tra từng mục tài sản: dấu điểm ↔ xu hướng, tổng xác suất kịch bản, S/R lệch giá
    for head, body in _split_asset_blocks(text):
        matched = _match_asset(head)
        if not matched:
            continue
        name, sym = matched

        # 2a. Nhất quán điểm ↔ xu hướng trong dòng tiêu đề
        m_sc = _HEADING_SCORE_RE.search(head)
        if m_sc:
            sc = int(m_sc.group(1).translate(_MINUS))
            after = head[m_sc.end():].lower()
            if sc > 0 and any(w in after for w in _DOWN_WORDS) and not any(w in after for w in _UP_WORDS):
                report.errors.append(f"{name}: điểm dương ({sc:+d}) nhưng tiêu đề ghi xu hướng giảm.")
            elif sc < 0 and any(w in after for w in _UP_WORDS) and not any(w in after for w in _DOWN_WORDS):
                report.errors.append(f"{name}: điểm âm ({sc:+d}) nhưng tiêu đề ghi xu hướng tăng.")
            if sym in scores and scores[sym] != sc:
                report.errors.append(f"{name}: điểm trong bảng ({scores[sym]:+d}) khác điểm tiêu đề mục ({sc:+d}).")

        # 2b. Tổng xác suất kịch bản = 100%
        probs = [int(x) for x in _PROB_RE.findall(body)]
        if len(probs) >= 2 and sum(probs) != 100:
            report.warnings.append(f"{name}: tổng xác suất các kịch bản = {sum(probs)}% (phải bằng 100%).")

        # 2c. Mốc Hỗ trợ / Kháng cự so với giá thật
        if data and (ref := data.price(sym)) is not None:
            _check_sr_levels(name, sym, body, ref, report.errors)

    # 3. Kiểm tra dòng Hàng hoá (Dầu, Đồng, Bạc) về S/R lệch giá
    if data:
        for line in text.splitlines():
            low = line.lower()
            if not low.strip().startswith(("-", "*")):
                continue
            for name, sym, keys in _SECTION_ASSETS[3:]:  # Dầu, Đồng, Bạc
                if any(f"**{k}" in low for k in keys) and (ref := data.price(sym)) is not None:
                    _check_sr_levels(name, sym, line, ref, report.errors)

    # 4. Cảnh báo đuổi giá khi tài sản đang kéo giãn quá mức (RSI cực đoan hoặc >1.5x ATR)
    if data and data.technicals:
        for tech in data.technicals:
            sc = scores.get(tech.symbol)
            if sc is None or abs(sc) < 3 or not tech.extended:
                continue
            if tech.change_1d is not None and (sc > 0) == (tech.change_1d > 0):
                report.warnings.append(
                    f"{tech.name}: đang kéo giãn quá mức (1d {tech.change_1d:+.1f}%, "
                    f"RSI {tech.rsi14:.0f}) nhưng vẫn chấm mạnh {sc:+d} cùng chiều vừa chạy — kiểm tra lại nguy cơ đuổi giá."
                    if tech.rsi14 is not None else
                    f"{tech.name}: đang kéo giãn quá mức (1d {tech.change_1d:+.1f}%) nhưng vẫn chấm mạnh {sc:+d}."
                )

    # 5. Cảnh báo điểm 0 quá ít trước sự kiện High-impact Mỹ trong 12h tới
    if data and data.events:
        soon_high_us = [
            e for e in data.events
            if e.country == "USD" and e.impact == "High" and 0 <= (e.time - data.now).total_seconds() <= 12 * 3600
        ]
        if soon_high_us and scores and all(abs(s) >= 2 for s in scores.values()):
            titles = ", ".join(e.title for e in soon_high_us[:2])
            report.warnings.append(
                f"Sắp công bố sự kiện 🔴 Mỹ trong 12h tới ({titles}) nhưng mọi tài sản đều chấm |điểm| ≥ 2 — "
                "cân nhắc hạ về 0 hoặc ±1 cho tài sản đang đi ngang chờ tin."
            )

    return report


def validate_summary_prices(summary_text: str, data: MarketData | None) -> list[str]:
    """Phát hiện ảo giác giá lịch sử (vd Vàng ~1.900 khi thật ~3.600, BTC ~24.000 khi thật ~45.000) trong Tóm tắt."""
    if not data:
        return []
    errors: list[str] = []
    checks = [
        ("Vàng", "GC=F", ("vàng", "xau")),
        ("Bitcoin", "BTC-USD", ("btc", "bitcoin")),
        ("Dầu Brent", "BZ=F", ("brent", "dầu")),
        ("USD (DXY)", "DX-Y.NYB", ("dxy",)),
    ]
    for line in summary_text.splitlines():
        low = line.lower()
        for name, sym, keys in checks:
            ref = data.price(sym)
            if ref is None or not any(k in low for k in keys):
                continue
            for m in _NUM_RE.finditer(line):
                val = _parse_number(m.group(1), ref)
                if val is None or val <= 0:
                    continue
                # Chỉ kiểm tra số có quy mô lớn đủ để là mốc giá (bỏ qua % nhỏ, số điểm 1..5, số ngày)
                if ref >= 1000 and val < 500:
                    continue
                if 50 <= ref < 1000 and val < 25:
                    continue
                rel = abs(val - ref) / ref
                if rel > _PRICE_TOLERANCE:
                    errors.append(
                        f"Tóm tắt nêu mức giá {name} = {m.group(1)} lệch {rel:.0%} so với giá thật {ref:,.2f}."
                    )
                    break
    return errors
