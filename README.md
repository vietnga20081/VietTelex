# VietTelex – Bộ gõ Tiếng Việt Telex cho Windows 10/11

**VietTelex** là ứng dụng Desktop hỗ trợ nhập liệu tiếng Việt kiểu gõ **Telex** trên Windows 10/11, được thiết kế theo phong cách **Windows 11 Fluent Design** kết hợp SaaS Desktop hiện đại, chạy nền gọn nhẹ dưới System Tray và có thể đóng gói thành tệp thực thi `.exe` độc lập.

> **Lưu ý phạm vi kỹ thuật**: VietTelex hoạt động ở cấp độ ứng dụng người dùng (*user-mode Win32 Low-Level Keyboard Hook* kết hợp `SendInput` Unicode), không cài đặt driver bàn phím tầng nhân hệ điều hành và không yêu cầu quyền Administrator mặc định. Một số trò chơi toàn màn hình dùng DirectInput hoặc cửa sổ chạy dưới quyền Administrator cao hơn có thể chặn phím giả lập từ tiến trình người dùng thường (UIPI) — nếu cần gõ trong cửa sổ Administrator, hãy chạy VietTelex với quyền tương đương.

---

## Tính năng Chính

- **Bộ gõ Telex chuẩn xác (`telex_engine.py`)**:
  - Đầy đủ dấu mũ & móc (`aa → â`, `aw → ă`, `ee → ê`, `oo → ô`, `ow → ơ`, `uw → ư`, `uo + w → ươ`), phụ âm `dd → đ / Đ`.
  - Đầy đủ 5 dấu thanh (`s` sắc, `f` huyền, `r` hỏi, `x` ngã, `j` nặng) và xóa dấu (`z`).
  - Tự động định vị lại dấu thanh chuẩn chính tả khi gõ thêm nguyên âm hoặc phụ âm cuối (`toas + n → toán`).
  - Gõ lặp phím để hoàn tác biến đổi (`ass → as`, `aaa → aa`, `ddd → dd`) và không biến đổi `w` đầu từ (`win`, `web`), giúp gõ tiếng Anh xen kẽ tự nhiên.
  - Đồng bộ tuyệt đối bộ đệm khi nhấn `Backspace`, chuyển từ, đổi cửa sổ hoặc dùng tổ hợp phím hệ thống (`Ctrl+C`, `Ctrl+V`, `Alt+Tab`, `Win+...`).
- **Giao diện Desktop Hiện đại (`PySide6`)**:
  - **Tổng quan (Dashboard)**: Công tắc bật/tắt lớn có hiệu ứng chuyển động mượt, chỉ báo màu trực quan, 4 thẻ thông tin thời gian thực, bảng tra cứu nhanh quy tắc Telex.
  - **Cài đặt (Settings)**: Khởi động cùng Windows (`HKCU\...\Run`), thu nhỏ xuống System Tray khi khởi chạy/đóng cửa sổ, thu tổ hợp phím nóng trực tiếp kèm kiểm tra xung đột, đổi giao diện `Light Mode` / `Dark Mode` / `System Default`, cấu hình thông báo.
  - **Nhật ký & Chẩn đoán (Diagnostics)**: Theo dõi trạng thái Listener & Engine, thời gian chạy ứng dụng, bộ đếm lỗi (`Hook`, `Cấu hình`, `Unicode`), khởi động lại Listener an toàn, mở thư mục log, sao chép báo cáo chẩn đoán và xóa log cũ. **Cam kết bảo mật**: tuyệt đối không ghi nội dung phím người dùng nhập vào nhật ký.
- **Chạy nền System Tray & Đơn Tiến trình**:
  - Đóng cửa sổ bằng nút `X` tự động thu nhỏ xuống System Tray (không hiện cửa sổ CMD).
  - Menu chuột phải đủ 5 thao tác nhanh; nhấp đúp mở ngay Dashboard.
  - Khóa đơn tiến trình (`SingleInstanceGuard`): mở lại ứng dụng sẽ đánh thức cửa sổ đang chạy thay vì tạo nhiều tiến trình hook trùng lặp.

---

## Cài đặt & Sử dụng từ Mã nguồn

### 1. Yêu cầu môi trường
- Windows 10 hoặc Windows 11 (64-bit)
- Python 3.11+ (khuyến nghị **Python 3.13**)

```powershell
pip install -r requirements.txt
```

### 2. Chạy ứng dụng

```powershell
# Mở giao diện chuẩn
python main.py

# Khởi chạy ẩn trực tiếp xuống System Tray
python main.py --minimized

# Chạy ở chế độ Portable (lưu cấu hình & log ngay tại ./data/)
python main.py --portable
```

### 3. Phím tắt mặc định
- **`Ctrl + Shift + V`**: Bật / Tắt nhanh bộ gõ tiếng Việt (có thể tùy chỉnh trong trang *Cài đặt*).
- **`Ctrl + Shift + Q`**: Thoát hoàn toàn ứng dụng và giải phóng Keyboard Hook.

---

## Đóng gói Ứng dụng & Bộ cài đặt Tự động (`VietTelex_Setup.exe`)

Dự án cung cấp sẵn script `build.py` sử dụng **PyInstaller** để tạo đồng thời bản ứng dụng và **file cài đặt một chạm** cho người dùng cuối:

```powershell
# Đóng gói đầy đủ cả ứng dụng (dist/VietTelex/) và bộ cài đặt 1 file (dist/VietTelex_Setup.exe):
python build.py

# Chỉ đóng gói thư mục ứng dụng (bỏ qua tạo bộ cài Setup):
python build.py --app-only

# Tạo thêm cờ Portable cho thư mục dist/VietTelex/:
python build.py --portable
```

### Quy trình hoạt động của `VietTelex_Setup.exe`
Khi người dùng tải duy nhất file **`dist/VietTelex_Setup.exe`** về và chạy:
1. Tự động giải nén toàn bộ ứng dụng vào `%APPDATA%\VietTelex\app\` (không yêu cầu quyền Administrator).
2. Tự động tạo biểu tượng lối tắt **`VietTelex`** (`VietTelex.lnk`) ngay ngoài màn hình **Desktop**.
3. Tự động bật sẵn chế độ **Khởi động cùng Windows** (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`).
4. Tự động mở giao diện **VietTelex** (đã tối ưu thu gọn `660x460` căn giữa màn hình) để sẵn sàng sử dụng ngay.

### Vị trí lưu trữ Cấu hình & Nhật ký
- **Chế độ chuẩn**: `%APPDATA%\VietTelex\config\settings.json` và `%APPDATA%\VietTelex\logs\viettelex.log`.
- **Chế độ Portable** (khi có file `portable.flag` cạnh `VietTelex.exe` hoặc tham số `--portable` và thư mục có quyền ghi): `<Thư_mục_VietTelex>\data\config\` và `<Thư_mục_VietTelex>\data\logs\`.

---

## Kiểm thử Tự động

Chạy toàn bộ 6 bộ kiểm thử tự động (`TelexEngine`, `KeyboardService`, `End-to-End Typing`, `Services`, `Tray & Lifecycle`, `Desktop UI`):

```powershell
python -m pytest -v
```

---

## Kiến trúc Thư mục

```text
VietKEY/
├── main.py                      # Điểm khởi chạy ứng dụng Desktop VietTelex
├── telex_engine.py              # Thuật toán lõi TelexBuffer chuyển đổi sang Unicode
├── app.py                       # Phiên bản CLI ban đầu (giữ nguyên để đối chiếu tương thích)
├── build.py                     # Script đóng gói PyInstaller (one-folder / one-file / portable)
├── viettelex_app/
│   ├── __init__.py
│   ├── controller.py            # AppController điều phối trạng thái qua Qt Signal/Slot
│   └── lifecycle.py             # SingleInstanceGuard & trình tự Khởi động / Thoát sạch
├── core/
│   ├── __init__.py
│   ├── engine_loader.py         # Nạp an toàn TelexBuffer cho cả Python & EXE
│   └── keyboard_service.py      # Win32 Selective Hook + chống tái nhập + SendInput nguyên tử
├── services/
│   ├── config_service.py        # Lưu cấu hình JSON nguyên tử, tự phục hồi khi file hỏng
│   ├── logging_service.py       # Nhật ký xoay vòng kèm PrivacyRedactionFilter
│   └── startup_service.py       # Khởi động cùng Windows cấp độ User (HKCU Run)
├── ui/
│   ├── main_window.py           # Cửa sổ Fluent Design, Header kéo thả, Side Navigation
│   ├── dashboard.py             # Trang Tổng quan
│   ├── settings.py              # Trang Cài đặt & thu tổ hợp phím tắt
│   ├── diagnostics.py           # Trang Nhật ký & Chẩn đoán hệ thống
│   ├── tray.py                  # SystemTrayService (menu 5 mục, double-click, thông báo)
│   ├── widgets.py               # FluentToggleSwitch, StatusDot, HotkeyCaptureEdit
│   ├── icon_factory.py          # Vẽ biểu tượng vector HiDPI
│   └── styles/                  # ThemeManager + light.qss & dark.qss
├── assets/icons/                # viettelex.ico, viettelex.png, viettelex.svg
├── tests/                       # Bộ kiểm thử tự động pytest toàn diện
├── requirements.txt
└── README.md
```
# VietTelex
