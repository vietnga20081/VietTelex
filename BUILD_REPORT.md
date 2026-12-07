# VietTelex 2.0.0 – Báo cáo Biên dịch & Nghiệm thu Hiệu năng (`BUILD_REPORT.md`)

**Phiên bản:** `VietTelex 2.0.0`  
**Hệ điều hành biên dịch:** Windows 11 64-bit (`Windows-11-10.0.26200-SP0`)  
**Môi trường biên dịch:** Python `3.13.1`, PySide6 `6.11.1`, pynput `1.8.1`, PyInstaller `6.22.3`, pytest `8.4.0`

---

## 1. Danh mục Tạo phẩm Phân phối (`dist/`)

Lệnh `python build.py` biên dịch thành công trọn bộ 3 tạo phẩm phát hành của VietTelex 2.0.0 trong **37 giây**:

| Tạo phẩm | Đường dẫn | Kích thước | Mục đích & Trạng thái kiểm thử thực tế |
| :--- | :--- | :---: | :--- |
| **Ứng dụng chính (`one-folder`)** | `dist/VietTelex/VietTelex.exe` | **`2.48 MB`** *(tổng gói nén `45.47 MB`)* | Thực thi độc lập `--noconsole`, nhúng icon đa phân giải, nạp `sqlite3` + `PySide6`. Đã chạy `VietTelex.exe --smoke-test` đạt `ExitCode = 0`. |
| **Bộ cài đặt tự động 1 chạm** | `dist/VietTelex_Setup.exe` | **`52.28 MB`** | Tự giải nén vào `%APPDATA%\VietTelex\app\`, tạo `VietTelex.lnk` trên Desktop, bảo toàn dữ liệu v1.0 khi nâng cấp, giữ `clipboard_enabled = False` & `ai_enabled = False`, tự chạy kiểm tra cài đặt đạt `ExitCode = 0`. |
| **Gói Portable giải nén chạy ngay** | `dist/VietTelex_2.0.0_Portable.zip` | **`45.47 MB`** *(184 mục)* | Đóng gói sẵn thư mục `VietTelex/` kèm cờ `portable.flag` và `README.md`, lưu toàn bộ cấu hình, SQLite và nhật ký cục bộ tại `./data/`. |

---

## 2. Kết quả Kiểm thử Tự động Toàn hệ thống (`pytest`)

- **Lệnh kiểm thử:** `python -m pytest -v`
- **Tổng số module kiểm thử:** `15` tệp kiểm thử (`8` bộ kiểm thử hồi quy v1.0 + `7` bộ kiểm thử tính năng & tích hợp v2.0)
- **Kết quả:** **`162 / 162 PASSED` (100% đạt, `0` lỗi, thời gian chạy `10.57 giây`)**
- **Cam kết bảo toàn lõi:** `git diff --stat telex_engine.py app.py` xác nhận **`0` dòng thay đổi** trên `telex_engine.py` và `app.py`.

| Nhóm Kiểm thử | Các tệp kiểm thử | Số bài test | Kết quả |
| :--- | :--- | :---: | :---: |
| **Hồi quy Lõi v1.0** | `test_telex_engine.py`, `test_app_ime.py`, `test_keyboard_service.py`, `test_e2e_typing.py`, `test_services.py`, `test_tray_lifecycle.py`, `test_ui.py`, `test_installer.py` | **136** | **136 PASSED** |
| **Mốc 1 – Foundation 2.0** | `test_foundation_v2.py` | **5** | **5 PASSED** |
| **Mốc 2 – Smart Text Studio** | `test_smart_text.py` | **3** | **3 PASSED** |
| **Mốc 3 – Clipboard Intelligence** | `test_clipboard_service.py` | **4** | **4 PASSED** |
| **Mốc 4 – Smart App Profiles** | `test_app_profiles.py` | **3** | **3 PASSED** |
| **Mốc 5 – Writing Assistant** | `test_writing_assistant.py` | **4** | **4 PASSED** |
| **Mốc 6 – Command Palette & Analytics** | `test_command_palette_and_analytics.py` | **4** | **4 PASSED** |
| **Mốc 7 – Final Integration & Upgrade** | `test_v2_final_integration.py` | **3** | **3 PASSED** |
| **TỔNG CỘNG** | **15 tệp kiểm thử** | **162** | **162 PASSED** |

---

## 3. Đối chiếu Hiệu năng Trước & Sau Nâng cấp (v1.0 Baseline vs. v2.0.0)

| Chỉ số đo đạc thực tế | Baseline v1.0 (Audit) | VietTelex 2.0.0 (Đầy đủ Hook 2.0) | Ngưỡng Mục tiêu | Đánh giá |
| :--- | :---: | :---: | :---: | :---: |
| Độ trễ trung bình `TelexBuffer.feed(ch)` | `3.67 µs` / ký tự | **`1.62 µs` / ký tự** | `< 10 µs` / ký tự | **ĐẠT** (Không suy giảm, giữ nguyên thuật toán lõi) |
| Độ trễ `KeyboardService.handle_vk_event` *(kèm Win32 API & toàn bộ observer 2.0)* | `156.72 µs` / sự kiện | **`14.03 µs` / sự kiện** *(~0.014 ms)* | `< 300 µs` / sự kiện | **ĐẠT XUẤT SẮC** (Nhỏ hơn 20.000 lần ngưỡng timeout 300 ms của Windows) |
| Bộ nhớ RAM nền tảng dịch vụ lõi (Core RSS) | `27.23 MB` | **`24.64 MB`** *(Core) / **`55.55 MB`** (kèm Qt6 UI + SQLite WAL)* | Tối ưu Lazy-Loading | **ĐẠT** (5 trang mở rộng 2.0 chỉ khởi tạo widget khi người dùng mở trang) |
| Tiến trình mồ côi sau khi thoát (`VietTelex*`) | `0` | **`0`** | `0` | **ĐẠT** (Giải phóng sạch Hook, SQLite WAL & QLocalServer) |

---

## 4. Nghiệm thu Quyền riêng tư & An toàn Dữ liệu

1. **Zero Keylogging**: Bộ lọc `PrivacyRedactionFilter` và kiểm thử `test_analytics_aggregation_time_saved_disable_and_zero_keylog` xác nhận không có bất kỳ từ hay câu văn người dùng gõ nào xuất hiện trong tệp log hoặc SQLite.
2. **Opt-in nghiêm ngặt**: Khi cài mới hoặc nâng cấp từ v1.0 bằng `VietTelex_Setup.exe`, `clipboard_enabled` và `ai_enabled` luôn mặc định bằng `False`.
3. **Nâng cấp không mất dữ liệu**: Kiểm thử `test_upgrade_from_v1_preserves_user_data_and_enforces_privacy_defaults` xác nhận cài đặt đè giữ nguyên `theme`, phím tắt riêng và tệp `snippets.json` của người dùng.
