# VietTelex 2.0 – Nền tảng Nhập liệu Tiếng Việt Thông minh & Năng suất cho Windows 10/11

**VietTelex 2.0.0** (*Smart Vietnamese Input & Productivity Platform for Windows*) là ứng dụng Desktop nhập liệu tiếng Việt kiểu gõ **Telex** kết hợp bộ công cụ năng suất cá nhân theo phong cách **Windows 11 Fluent Design**. Ứng dụng giữ trọn 100% tốc độ phản hồi tức thì của lõi `TelexBuffer`, chạy nền gọn nhẹ dưới System Tray, không yêu cầu quyền Administrator và cam kết **bảo mật tuyệt đối trên thiết bị cục bộ (100% Offline-First, Zero Keylogging)**.

> **Lưu ý phạm vi kỹ thuật**: VietTelex hoạt động ở cấp độ ứng dụng người dùng (*user-mode Win32 Low-Level Keyboard Hook* kết hợp `SendInput` Unicode nguyên tử), không cài đặt driver bàn phím tầng nhân hệ điều hành. Nếu cần gõ tiếng Việt bên trong cửa sổ chạy quyền Administrator cao hơn (UIPI), hãy khởi chạy VietTelex với quyền tương đương.

---

## Hệ sinh thái Tính năng VietTelex 2.0

### 1. Lõi Bộ gõ Tiếng Việt Telex Chuẩn xác (`telex_engine.py`)
- Đầy đủ dấu mũ & móc (`aa → â`, `aw → ă`, `ee → ê`, `oo → ô`, `ow → ơ`, `uw → ư`, `uo + w → ươ`), phụ âm `dd → đ / Đ`.
- Đầy đủ 5 dấu thanh (`s` sắc, `f` huyền, `r` hỏi, `x` ngã, `j` nặng) và xóa dấu (`z`).
- Tự động định vị lại dấu thanh chuẩn chính tả khi gõ thêm nguyên âm hoặc phụ âm cuối (`toas + n → toán`).
- Gõ lặp phím để hoàn tác biến đổi (`ass → as`, `aaa → aa`, `ddd → dd`) và bảo toàn từ tiếng Anh đầu `w` (`win`, `web`).
- Đồng bộ tuyệt đối bộ đệm khi nhấn `Backspace`, chuyển cửa sổ (`HWND`) hoặc dùng phím tắt hệ thống (`Ctrl+C/V/X/Z`, `Alt+Tab`, `Win+...`).

### 2. Smart Text Studio – Gõ tắt & Mẫu văn bản động
- Khai triển nhanh từ khóa tắt (ví dụ: `;date`, `;time`, `;datetime`, `;email`, `;addr`, `;sig`) theo phím kích hoạt (`Space`, `Tab`, `Enter`) hoặc khớp tức thì.
- Hỗ trợ biến động thông minh: `{{date}}`, `{{time}}`, `{{datetime}}`, `{{clipboard}}` và biến cá nhân hóa tùy chỉnh (`{{my_name}}`, `{{my_email}}`, `{{company}}`, ...).
- Hỗ trợ văn bản nhiều dòng (tự động chèn xuống dòng mềm `Shift+Enter` an toàn trong khung chat), đồng bộ chính xác số ký tự Unicode hiển thị kể cả khi đang bật bộ gõ Telex, hoàn tác gõ tắt nhanh và nhập/xuất tệp `.json`.

### 3. Clipboard Intelligence – Quản lý Clipboard Thông minh (Opt-in)
- **Mặc định Tắt (Opt-in)** để tôn trọng quyền riêng tư; chỉ lưu lịch sử khi người dùng chủ động bật.
- Tự động phân loại thông minh: `Văn bản`, `Liên kết (URL)`, `Email`, `Số điện thoại`, `Đoạn mã (Code)`.
- Hỗ trợ tìm kiếm tức thì, ghim (`Pin`) mục quan trọng, tạm dừng ghi (`Pause`), tự động dọn mục quá hạn (`TTL ngày`) và dán lại trực tiếp vào cửa sổ đang làm việc qua phím nóng `Ctrl+Shift+C`.
- Tự động bỏ qua dữ liệu nhạy cảm từ các trình quản lý mật khẩu (`1Password`, `Bitwarden`, `KeePass`, ...) và cờ clipboard bảo mật của Windows.

### 4. Smart App Profiles & Game / Focus Mode
- Tự động nhận diện tiến trình cửa sổ đang hoạt động (`O(1)` theo sự kiện đổi `HWND`) để chuyển chế độ **Tiếng Việt / Tiếng Anh**, bật/tắt **Gõ tắt** hoặc kích hoạt **Chế độ Trò chơi (Game Mode)** riêng cho từng ứng dụng (`.exe`), tự khôi phục trạng thái chung khi rời ứng dụng.
- **Game / Focus Mode (`Ctrl+Shift+G`)**: Vô hiệu hóa tạm thời biến đổi Telex, lọc cụm phím di chuyển `WASD` và tắt thông báo nổi để không làm gián đoạn trải nghiệm chơi game hoặc thuyết trình.

### 5. Vietnamese Writing Assistant – Trợ lý Biên tập Tiếng Việt Offline
- Chuẩn hóa mã **Unicode dựng sẵn (NFC)**, dọn khoảng trắng thừa & chuẩn hóa dấu câu tiếng Việt.
- Chuyển đổi kiểu chữ linh hoạt: `IN HOA`, `chữ thường`, `Viết Hoa Đầu Câu`, `Viết Hoa Đầu Từ`, và **Bỏ dấu Tiếng Việt** (`Tiếng Việt → Tieng Viet`).
- Kiểm tra chính tả, quy tắc đặt dấu thanh tiếng Việt và khôi phục từ gõ nhầm phím Telex bằng tiếng Anh **100% Offline**, kèm khung xem trước **Trước / Sau** và hộp kiểm chọn áp dụng từng gợi ý (không bao giờ tự sửa văn bản ngoài ý muốn).
- Tích hợp cổng kết nối `AIProviderAdapter` tùy chọn (mặc định Tắt, chỉ hoạt động khi người dùng cấu hình và xác nhận gửi từng lần).

### 6. Command Palette (`Ctrl+Shift+Space`) & Typing Intelligence
- **Command Palette (`Ctrl+Shift+Space`)**: Hộp thoại tìm kiếm lệnh nổi điều khiển hoàn toàn bằng bàn phím (`↑/↓`, `Enter`, `Esc`), ghi nhớ lệnh dùng gần đây để chuyển trang, bật/tắt bộ gõ, bật Game Mode, mở nhanh công cụ biên tập hoặc xóa dữ liệu.
- **Typing Intelligence (Thống kê Năng suất)**: Thống kê số từ đã gõ, số lần bung gõ tắt, thời gian tiết kiệm ước tính theo ngày và biểu đồ 7 ngày gần nhất (có thể tắt hoặc đặt lại bất cứ lúc nào).

---

## Phím tắt Mặc định

Tất cả 5 phím tắt toàn cục đều được kiểm tra chống xung đột và có thể tùy chỉnh trực tiếp trong trang **Cài đặt**:

| Tổ hợp phím mặc định | Chức năng |
| :--- | :--- |
| **`Ctrl + Shift + V`** | Bật / Tắt nhanh bộ gõ tiếng Việt Telex |
| **`Ctrl + Shift + Space`** | Mở / Đóng bảng lệnh nhanh **Command Palette** |
| **`Ctrl + Shift + C`** | Mở nhanh trang **Clipboard Intelligence** |
| **`Ctrl + Shift + G`** | Bật / Tắt nhanh **Chế độ Trò chơi / Tập trung (Game Mode)** |
| **`Ctrl + Shift + Q`** | Thoát hoàn toàn ứng dụng và giải phóng Keyboard Hook |

---

## Quyền riêng tư & Minh bạch Dữ liệu (Privacy & Data Storage)

VietTelex 2.0 tuân thủ nguyên tắc **Privacy-by-Design**:
1. **Không ghi phím gõ (Zero Keylogging)**: VietTelex **không bao giờ** lưu nội dung câu chữ người dùng gõ vào tệp nhật ký (`viettelex.log`) hay cơ sở dữ liệu. Thống kê năng suất chỉ cộng dồn bộ đếm số nguyên vô danh (`words_typed`, `snippets_expanded`).
2. **Không tự động kết nối Internet**: Toàn bộ tính năng gõ tiếng Việt, gõ tắt, clipboard, hồ sơ ứng dụng và kiểm tra chính tả đều chạy **100% Offline**. Kiểm tra bản cập nhật mới trong *Cài đặt* chỉ thực hiện thủ công khi người dùng bấm nút **`Kiểm tra bản mới`**.
3. **Bảo vệ trường mật khẩu & dữ liệu nhạy cảm**: Tự động nhận diện ô nhập mật khẩu (`ES_PASSWORD`), cờ clipboard bảo mật (`ExcludeClipboardContentFromMonitorProcessing`) và danh sách tiến trình nhạy cảm để ngừng thu thập.

### Danh mục Tệp dữ liệu Lưu trữ Cục bộ
- **Chế độ cài đặt chuẩn**: Lưu tại `%APPDATA%\VietTelex\`
- **Chế độ Portable** (khi có tệp `portable.flag` cạnh `VietTelex.exe` hoặc cờ `--portable`): Lưu tại `<Thư_mục_VietTelex>\data\`

| Đường dẫn tương đối | Nội dung lưu trữ | Cách xóa dữ liệu |
| :--- | :--- | :--- |
| `config/settings.json` | Cài đặt giao diện, phím tắt, cờ quyền riêng tư | Đặt lại mặc định trong *Cài đặt* hoặc xóa tệp |
| `config/snippets.json` | Danh sách mẫu gõ tắt của người dùng | Xóa từng mẫu hoặc dùng nút *Xóa dữ liệu* |
| `config/snippet_variables.json` | Các biến cá nhân hóa cho mẫu gõ tắt | Sửa/xóa trong trang *Gõ tắt* |
| `config/app_profiles.json` | Quy tắc chế độ gõ riêng cho từng ứng dụng `.exe` | Xóa quy tắc trong trang *Ứng dụng* |
| `storage/viettelex.db` | Cơ sở dữ liệu SQLite (`WAL`) lưu Clipboard (nếu bật) và số đếm thống kê | Nhấn **Xóa lịch sử Clipboard** / **Xóa toàn bộ dữ liệu 2.0** trong *Privacy Dashboard* |
| `logs/viettelex.log` | Nhật ký kỹ thuật đã qua bộ lọc `PrivacyRedactionFilter` | Nhấn **Xóa Log cũ** trong trang *Chẩn đoán* |

> **Cách xóa sạch toàn bộ dữ liệu cá nhân ngay lập tức**: Mở **VietTelex → Cài đặt → Bảng điều khiển Quyền riêng tư (Privacy Dashboard)** và nhấn **`Xóa toàn bộ dữ liệu 2.0`**, hoặc xóa trực tiếp thư mục `%APPDATA%\VietTelex\` (hay thư mục `data\` đối với bản Portable). Bạn cũng có thể sao lưu/khôi phục toàn bộ dữ liệu sang tệp `.zip` ngay tại đây.

---

## Cài đặt & Chạy từ Mã nguồn (Windows & Linux)

### 1. Yêu cầu môi trường
- **Windows**: Windows 10 hoặc Windows 11 (64-bit)
- **Linux**: Ubuntu 22.04/24.04+, Debian 12+, Linux Mint, Fedora (X11 hoặc Wayland; khuyến nghị cài thêm `xdotool` trên X11 hoặc `wtype` trên Wayland)
- Python 3.11+ (khuyến nghị **Python 3.12 / 3.13**)

```powershell
pip install -r requirements.txt
```

### 2. Cài đặt Nhanh trên Linux (`.deb`, Portable `.tar.gz` hoặc Script 1 lệnh)

```bash
# Cách 1: Cài gói chuẩn Debian / Ubuntu / Linux Mint (.deb từ GitHub Releases)
sudo apt install ./viettelex_2.0.0_amd64.deb xdotool

# Cách 2: Cài đặt User-mode (không cần quyền root) từ gói Portable hoặc mã nguồn
chmod +x scripts/install_linux.sh
./scripts/install_linux.sh

# Khởi chạy ứng dụng sau khi cài:
viettelex
```
- Trên Linux, cấu hình & dữ liệu được lưu chuẩn XDG tại `~/.config/VietTelex/` và tự khởi động qua `~/.config/autostart/viettelex.desktop`.
- Để tự biên dịch gói `.deb` và `.tar.gz` trên máy Linux: chạy `python3 build_linux.py` (hoặc đẩy lên GitHub để pipeline `.github/workflows/build-release.yml` tự động biên dịch sẵn cho cả Linux & Windows).

### 2. Chạy ứng dụng

```powershell
# Mở giao diện chuẩn
python main.py

# Khởi chạy ẩn trực tiếp xuống System Tray
python main.py --minimized

# Chạy ở chế độ Portable (lưu toàn bộ cấu hình, SQLite & log tại ./data/)
python main.py --portable

# Chạy tự kiểm tra khởi động nhanh (Smoke Test headless)
python main.py --smoke-test
```

### 3. Kiểm thử Tự động

Chạy toàn bộ 15 module kiểm thử tự động (`162` bài test bao phủ cả lõi v1.0 lẫn toàn bộ hệ sinh thái v2.0):

```powershell
python -m pytest -v
```

---

## Đóng gói Phát hành (`VietTelex.exe`, `VietTelex_Setup.exe`, `Portable.zip`)

Kịch bản `build.py` đóng gói tự động cả 3 tạo phẩm phân phối của **VietTelex 2.0.0** bằng **PyInstaller**:

```powershell
# Đóng gói trọn bộ 3 tạo phẩm vào thư mục dist/:
#   1. dist/VietTelex/VietTelex.exe         (Bản thực thi độc lập, không cửa sổ console)
#   2. dist/VietTelex_Setup.exe             (Bộ cài tự động 1 chạm cho người dùng cuối)
#   3. dist/VietTelex_2.0.0_Portable.zip    (Gói Portable giải nén chạy ngay kèm portable.flag)
python build.py

# Chỉ đóng gói thư mục ứng dụng dist/VietTelex/:
python build.py --app-only

# Tạo cờ portable.flag trực tiếp trong dist/VietTelex/:
python build.py --portable
```

### Quy trình nâng cấp & cài đặt của `VietTelex_Setup.exe`
1. Giải nén ứng dụng vào `%APPDATA%\VietTelex\app\` (không cần quyền Administrator).
2. **Bảo toàn 100% dữ liệu người dùng khi nâng cấp từ bản cũ**: giữ nguyên `settings.json`, mẫu gõ tắt, hồ sơ ứng dụng và cơ sở dữ liệu hiện có, chỉ bổ sung các khóa cấu hình mới của v2.0 với mặc định an toàn (`clipboard_enabled = False`, `ai_enabled = False`).
3. Tạo lối tắt **`VietTelex`** (`VietTelex.lnk`) ngoài màn hình **Desktop** và bật khởi động cùng Windows (`HKCU\...\Run`).
4. Tự động mở giao diện **VietTelex 2.0.0** sẵn sàng sử dụng ngay.

---

## Kiến trúc Thư mục VietTelex 2.0

```text
VietKEY/
├── main.py                              # Điểm khởi chạy ứng dụng Desktop VietTelex 2.0
├── telex_engine.py                      # Thuật toán lõi TelexBuffer (bảo toàn nguyên vẹn 100%)
├── app.py                               # Phiên bản CLI gốc (giữ nguyên tương thích ngược)
├── installer.py                         # Bộ cài đặt & nâng cấp tự động bảo toàn dữ liệu cũ
├── build.py                             # Đóng gói VietTelex.exe, VietTelex_Setup.exe & Portable.zip
├── viettelex_app/
│   ├── __init__.py                      # Thông tin phiên bản APP_VERSION = "2.0.0"
│   ├── controller.py                    # AppController điều phối trạng thái qua Qt Signal/Slot
│   ├── feature_coordinator.py           # Điều phối viên kết nối toàn bộ dịch vụ VietTelex 2.0
│   └── lifecycle.py                     # SingleInstanceGuard & trình tự Khởi chạy / Thoát sạch
├── core/
│   ├── engine_loader.py                 # Nạp an toàn TelexBuffer cho cả Python & EXE
│   ├── input_state_manager.py           # Theo dõi độ dài ký tự hiển thị thực tế & ngữ cảnh nhập
│   └── keyboard_service.py              # Win32 Selective Hook + chống tái nhập + SendInput nguyên tử
├── services/
│   ├── config_service.py                # Lưu cấu hình JSON nguyên tử, kiểm tra 5 phím tắt toàn cục
│   ├── storage_service.py               # Hạ tầng SQLite WAL + Sao lưu/Khôi phục ZIP + Xóa sạch tức thì
│   ├── privacy_service.py               # Cổng Opt-in, nhận diện ES_PASSWORD & tiến trình nhạy cảm
│   ├── smart_text_service.py            # Công cụ Gõ tắt, biến động, hoàn tác & nhập/xuất JSON
│   ├── clipboard_service.py             # Lịch sử Clipboard thông minh, phân loại, ghim, TTL
│   ├── app_profile_service.py           # Hồ sơ chế độ gõ theo từng ứng dụng (.exe) & Game Mode
│   ├── text_processing_service.py       # Chuẩn hóa NFC, đổi hoa/thường, bỏ dấu, chính tả Offline & AI Adapter
│   ├── analytics_service.py             # Thống kê năng suất cục bộ vô danh & tính thời gian tiết kiệm
│   ├── update_checker.py                # Kiểm tra phiên bản mới thủ công theo yêu cầu người dùng
│   ├── logging_service.py               # Nhật ký xoay vòng kèm PrivacyRedactionFilter
│   └── startup_service.py               # Khởi động cùng Windows cấp độ User (HKCU Run)
├── ui/
│   ├── main_window.py                   # Cửa sổ Fluent Design 660x460, thanh điều hướng cuộn mượt, Lazy Pages
│   ├── dashboard.py                     # Trang Tổng quan & thanh trạng thái nhanh 2.0
│   ├── smart_text_page.py               # Trang Gõ tắt (Smart Text Studio)
│   ├── clipboard_page.py                # Trang Clipboard Intelligence
│   ├── app_profiles_page.py             # Trang Hồ sơ Ứng dụng & Game Mode
│   ├── writing_assistant_page.py        # Trang Trợ lý Biên tập Tiếng Việt (Trước/Sau + chọn từng gợi ý)
│   ├── analytics_page.py                # Trang Thống kê Năng suất 7 ngày
│   ├── command_palette.py               # Hộp thoại lệnh nổi Ctrl+Shift+Space
│   ├── settings.py                      # Trang Cài đặt, 5 phím tắt, Privacy Dashboard & kiểm tra bản mới
│   ├── diagnostics.py                   # Trang Nhật ký & Chẩn đoán toàn diện (bao gồm dịch vụ 2.0)
│   ├── tray.py                          # SystemTrayService (menu 5 mục chuẩn, double-click, thông báo)
│   ├── widgets.py                       # FluentToggleSwitch, StatusDot, HotkeyCaptureEdit
│   ├── icon_factory.py                  # Vẽ biểu tượng vector HiDPI cho toàn bộ trang & khay hệ thống
│   └── styles/                          # ThemeManager + light.qss & dark.qss
├── assets/icons/                        # viettelex.ico, viettelex.png, viettelex.svg
├── tests/                               # 15 module kiểm thử tự động pytest (162 test cases)
├── requirements.txt
├── README.md
├── BUILD_REPORT.md
└── RELEASE_NOTES.md
```
