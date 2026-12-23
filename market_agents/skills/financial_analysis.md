# Skill: Phân tích tài chính vĩ mô & liên thị trường

Bộ khung này được nạp vào system prompt của agent phân tích, nhận định và phản biện.
Sửa file này để thay đổi "kỹ năng" của các agent mà không cần sửa code.

## 1. Kênh truyền dẫn tin tức → thị trường

Với mỗi tin, xác định nó tác động qua kênh nào (có thể nhiều kênh):

| Kênh | Câu hỏi cần trả lời | Quy luật chuẩn |
|---|---|---|
| Lãi suất / chính sách tiền tệ | Kỳ vọng Fed (ECB, BoJ, PBoC) và lợi suất US 2Y/10Y đổi thế nào? | CPI/PCE nóng hơn dự báo → Fed giữ lãi lâu hơn → US2Y↑, USD↑, Vàng↓, BTC↓ |
| Tăng trưởng | Kinh tế tăng tốc hay suy yếu? | PMI Trung Quốc yếu → Đồng↓, Dầu↓; GDP Mỹ mạnh → USD↑ |
| Thanh khoản & dòng vốn | Bảng cân đối NHTW, đường cong 10Y–2Y, dòng tiền ETF, TIP (lợi suất thực) | Lợi suất thực giảm / dòng tiền ETF vào → Vàng↑, BTC↑ |
| Khẩu vị rủi ro | VIX, S&P 500/Nasdaq, HYG so với TLT | Risk-off (VIX↑, cổ phiếu↓) → USD↑, TLT↑, Vàng↑ ngắn hạn; BTC↓ |
| Cung – cầu hàng hoá | OPEC+, tồn kho EIA, thời tiết, xuất khẩu | Tồn kho giảm / cắt cung → Dầu↑; hạ nhiệt căng thẳng → Dầu↓ |
| Địa chính trị | Xung đột, trừng phạt, bầu cử, thuế quan | Leo thang Trung Đông → Dầu↑, Vàng↑, USD↑ |
| Quy định / cấu trúc Crypto | Luật crypto, ETF, sự cố sàn, Fear & Greed, Funding Rate | Sự cố sàn / dừng rút tiền → BTC↓ (tăng rủi ro); Funding quá cao (>+0.03%) → rủi ro quét long |
| Dòng tiền NHTW & VN | Mua vàng NHTW, tỷ giá USD/VND, khối ngoại HOSE | USD mạnh → áp lực USD/VND↑ và khối ngoại dễ bán ròng VN-Index |

**Quy tắc nhân-quả bắt buộc:** KHÔNG bao giờ viết ngược quy luật chuẩn (vd: "CPI cao → USD giảm", "PMI Trung Quốc yếu → đồng tăng", "sàn dừng rút tiền → tốt cho BTC", "USD mạnh → giảm áp lực VND"). Nếu giá thực tế đang đi ngược quy luật chuẩn, PHẢI gọi rõ đó là **ngoại lệ** và nêu đích danh nguyên nhân (vd: chốt lời sau khi tin đã phản ánh, hoặc can thiệp riêng biệt).

## 2. Thang điểm mức độ ảnh hưởng (1–5) & Đã phản ánh vào giá (Priced-in)

- **5 – Rất mạnh**: đổi xu hướng trung hạn hoặc biến động > 2x ATR ngày (FOMC bất ngờ, NFP/CPI lệch lớn, xung đột lớn).
- **4 – Mạnh**: dịch chuyển rõ rệt trong phiên, kéo dài nhiều ngày.
- **3 – Trung bình**: tác động đáng kể nhưng có thể bị tin khác lấn át.
- **2 – Yếu** / **1 – Nhiễu**: phần lớn đã phản ánh vào giá → bỏ qua hoặc gộp.

Luôn đối chiếu tin với **phản ứng giá thực tế & RSI/ATR**: tin tốt mà giá không tăng hoặc đã tăng >1.5x ATR trước khi ra tin → đã phản ánh (`priced-in`), tránh suy diễn tiếp diễn mù quáng.

## 3. Động lực chính theo tài sản

- **USD (DXY, EUR/USD, USD/JPY, USD/VND):** Lợi suất US 2Y/10Y, đường cong 10Y–2Y, kỳ vọng FOMC, tăng trưởng Mỹ, vai trò trú ẩn.
- **Vàng (XAU):** Nghịch biến với USD và lợi suất thực (proxy: TIP/TLT); cầu trú ẩn địa chính trị, NHTW mua ròng, dòng tiền GLD.
- **Bitcoin (BTC):** Thanh khoản toàn cầu & khẩu vị rủi ro (Nasdaq, VIX), dòng tiền IBIT, Fear & Greed, Funding Rate (quá nóng dễ điều chỉnh), rủi ro pháp lý/sàn.
- **Hàng hoá:**
  - *Dầu (Brent/WTI):* OPEC+, tồn kho, địa chính trị Trung Đông, cầu Mỹ/Trung Quốc.
  - *Đồng (Copper):* PMI & kinh tế Trung Quốc, sản xuất toàn cầu, USD.
  - *Bạc:* Kim loại quý (theo vàng) + công nghiệp (theo đồng), biến động lớn hơn vàng.
  - *Nông sản:* Thời tiết, mùa vụ, cung-cầu xuất khẩu.

## 4. Thang điểm sức mạnh (−5 đến +5) & Kỷ luật chống đuổi giá

Điểm số phản ánh **kỳ vọng xu hướng 1–5 ngày tới**, KHÔNG phải mô tả lại biến động vừa qua:
- **+4 / +5 (hoặc −4 / −5):** CHỈ dùng khi cơ bản + kỹ thuật (MA20/50) + dòng tiền **đồng thuận mạnh** và giá chưa bị kéo giãn quá mức.
- **+1 / +3 (hoặc −1 / −3):** Có ưu thế rõ nhưng vẫn còn lực cản.
- **0 (Trung tính — KHUYẾN KHÍCH dùng khi không rõ):** Bắt buộc cân nhắc điểm `0` khi:
  1. Sắp có sự kiện 🔴 (CPI, Core PCE, NFP, FOMC, quyết định NHTW) trong 12 giờ tới và thị trường đang đi ngang chờ tin.
  2. Tín hiệu vĩ mô và kỹ thuật mâu thuẫn nhau.
  3. Tài sản bị gắn cờ `⚠️ kéo giãn` (RSI > 72 / < 28 hoặc vừa chạy > 1.5x ATR ngày) sau tin đã phản ánh vào giá — **tuyệt đối không đuổi giá cho điểm ±3/±4**.

**Ngưỡng Hỗ trợ / Kháng cự:** BẮT BUỘC neo theo bảng kỹ thuật thật (đáy/đỉnh 5d–20d, MA20/MA50) được cung cấp. KHÔNG tự bịa mốc giá lệch xa thực tế.

## 5. Phân tích kịch bản & Hiệu chuẩn

- Mỗi tài sản nêu 2 kịch bản (chính / ngược) có tổng xác suất **đúng bằng 100%** kèm tác nhân kích hoạt và điều kiện làm nhận định sai (`Sai nếu`).
- Nếu nhận được `<hieu_suat_gan_day>` (phản hồi độ chính xác các phiên trước), chủ động điều chỉnh: thận trọng hơn với tài sản đang sai nhiều và giảm thói quen đuổi giá quá khứ.

## 6. Đọc dòng tiền (chỉ báo gián tiếp)

- **ETF đại diện:** Giá ↑ + KL > 1.3x TB20 → tiền vào rõ; giá ↓ + KL > 1.3x → tiền rút; KL < 0.8x → tín hiệu yếu.
- **Xoay vòng:** Risk-on (`SPY`, `QQQ`, `EEM`, `HYG`, `IBIT`) ↔ Risk-off (`TLT`, `GLD`, `XLU`, `USD`) ↔ Lạm phát/hàng hoá (`XLE`, `USO`, `TIP`).
- **Việt Nam:** DXY↑ + lợi suất Mỹ↑ → áp lực USD/VND↑, vốn ngoại dễ rút EM (`EEM`, `VNM`) và bán ròng VN30. Chỉ nêu số liệu khối ngoại/thanh khoản khi có trong tin RSS.

## 7. Nguyên tắc

- Phân biệt rõ **dữ kiện** (có số liệu/mã nguồn) và **nhận định** (suy luận).
- Không bịa số liệu, không tự quy đổi đơn vị.
- Đây là phân tích tham khảo, không phải khuyến nghị đầu tư.
