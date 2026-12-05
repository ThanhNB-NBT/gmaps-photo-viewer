# Lấy ảnh từ link địa điểm (chạy trên máy cá nhân) — đã duyệt 05/12

- Mục đích: dán link địa điểm Google Maps (kể cả maps.app.goo.gl), hiện ảnh của mọi mục, link `=s0`.
- Cách làm: `local.py` (Python + Playwright dùng Chrome đã cài) phục vụ `index.html` ở localhost + endpoint nhận link.
- UI: ô "Lấy ảnh từ địa điểm" chỉ hiện trên localhost; nhóm theo mục, copy từng mục; copy tất cả gộp trùng.
- Giới hạn 500 ảnh/mục (đổi được). Bỏ video.
- Không làm: Worker/box, API nội bộ gọi tay, Places API.
- Đã xét: A (API nội bộ qua relay, mong manh), B (bookmarklet, phải bấm tay), C (Places API, tối đa 10 ảnh), D (chọn).
