# VIETTELEX 2.0 – ARCHITECTURE AUDIT & IMPLEMENTATION PLAN

**Ngày thực hiện Audit:** `2026-12-06`  
**Phiên bản nền tảng hiện tại:** `VietTelex v1.0.0` (Python `3.13.1`, PySide6 `6.11.1`, pynput `1.8.1`, PyInstaller `6.22.3`)  
**Trạng thái mã nguồn khi Audit:** Giữ nguyên 100% mã nguồn hiện tại và `telex_engine.py`, không thay đổi, xóa hoặc di chuyển bất kỳ tệp nào.

---

## 1. Phân tích Toàn bộ Kiến trúc & Mã nguồn Hiện tại

### 1.1. Tổng quan Kiến trúc Phân lớp v1.0
Dự án hiện tại gồm **43 tệp mã nguồn, tài nguyên, kịch bản đóng gói và kiểm thử**, được tổ chức thành 5 phân lớp tách biệt rõ ràng, giao tiếp an toàn luồng qua `Qt Signal/Slot` (`QueuedConnection`) và hàng đợi `queue.Queue`:

```text
VietKEY/
├── main.py                         # Điểm vào ứng dụng: High-DPI, SingleInstanceGuard, khởi chạy Lifecycle
├── telex_engine.py                 # Lõi thuật toán TelexBuffer (Unicode dựng sẵn NFC, tự định vị dấu, hoàn tác)
├── app.py                          # Phiên bản CLI ban đầu (được giữ nguyên để đối chiếu tương thích ngược)
├── installer.py                    # Bộ cài một chạm tự giải nén vào %APPDATA%\VietTelex\app, tạo Desktop .lnk
├── build.py                        # Kịch bản đóng gói PyInstaller (VietTelex.exe + VietTelex_Setup.exe)
├── core/
│   ├── engine_loader.py            # Nạp động an toàn TelexBuffer (hỗ trợ cả Python source & frozen EXE)
│   └── keyboard_service.py         # Win32 WH_KEYBOARD_LL selective hook + worker SendInput nguyên tử
├── viettelex_app/
│   ├── controller.py               # AppController: điều phối trạng thái UI <-> Services, bộ đếm uptime
│   └── lifecycle.py                # SingleInstanceGuard (QLocalServer IPC) + trình tự khởi chạy/thoát sạch
├── services/
│   ├── config_service.py           # Lưu/đọc JSON nguyên tử, tự sao lưu & phục hồi khi hỏng, kiểm tra hotkey
│   ├── logging_service.py          # RotatingFileHandler + bộ đệm RAM + PrivacyRedactionFilter
│   └── startup_service.py          # Đăng ký khởi động cùng Windows cấp độ User (HKCU\...\Run)
├── ui/
│   ├── main_window.py              # Khung cửa sổ thu gọn 660x460, Header kéo thả, SideNav 156px, Toast nổi
│   ├── dashboard.py                # Trang Tổng quan: công tắc lớn, 4 thẻ trạng thái, bảng quy tắc Telex
│   ├── settings.py                 # Trang Cài đặt: cài đặt chung, thu phím nóng, đổi Theme, thông báo
│   ├── diagnostics.py              # Trang Chẩn đoán: trạng thái Hook/Engine, đếm lỗi, xem/sao chép/dọn log
│   ├── tray.py                     # SystemTrayService: menu chuột phải 5 mục, nhấp đúp mở Dashboard
│   ├── widgets.py                  # FluentToggleSwitch, StatusDot, HotkeyCaptureEdit
│   ├── icon_factory.py             # Vẽ biểu tượng vector HiDPI bằng QPainter
│   └── styles/                     # ThemeManager + light.qss & dark.qss (nhận diện màu Windows 10/11)
├── assets/icons/                   # viettelex.ico (16–256px), viettelex.png, viettelex.svg
└── tests/                          # 8 module kiểm thử pytest (136 test cases)
```

### 1.2. Đánh giá Chi tiết Từng Thành phần Cốt lõi
1. **Telex Engine (`telex_engine.py`)**:
   - Lớp `TelexBuffer` lấy chuỗi hiển thị thực tế trên màn hình (`self._word`) làm nguồn chân lý duy nhất.
   - Phép tính diff tiền tố (`_compute_diff`) giúp chỉ gửi số phím `Backspace` tối thiểu cần thiết; khi gõ ký tự không gây biến đổi (`backspaces == 0 and insert_text == ch`), phím vật lý đi thẳng qua hệ điều hành với độ trễ bằng `0`.
   - Hỗ trợ đầy đủ dấu mũ/móc (`aa, aw, ee, oo, ow, uw`, cụm `uo+w -> ươ`), `dd -> đ/Đ`, 5 dấu thanh (`s, f, r, x, j`), xóa dấu (`z`), tự động dịch chuyển vị trí dấu thanh khi thêm phụ âm cuối (`toas + n -> toán`), hoàn tác phím lặp (`ass -> as`, `aaa -> aa`, `ddd -> dd`) và bảo toàn từ tiếng Anh (`win`, `web`).
2. **Keyboard Hook Service (`core/keyboard_service.py`)**:
   - Dùng `pynput.keyboard.Listener(suppress=False, win32_event_filter=...)` để chỉ gọi `suppress_event()` trên đúng phím kích hoạt biến đổi Telex hoặc phím tắt của ứng dụng.
   - Chống vòng lặp tự hook (anti-reentrancy) kép qua cờ `LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED` và nhãn riêng `VIETTELEX_EXTRA_INFO = 0x56544C58`.
   - Tách riêng luồng `VietTelex-SendWorker` gọi `SendInput` theo lô UTF-16LE nguyên tử (`sizeof(_INPUT) == 40` chuẩn x64), không bao giờ giữ luồng `WH_KEYBOARD_LL`.
   - Đọc trạng thái phím bổ trợ trực tiếp từ `GetAsyncKeyState` tránh lỗi kẹt `Ctrl`/`Alt` sau `Alt+Tab` hoặc `Win+L`.
3. **Application & Lifecycle (`viettelex_app/controller.py`, `viettelex_app/lifecycle.py`)**:
   - `SingleInstanceGuard` dùng `QLocalServer` ngăn chạy trùng nhiều tiến trình hook và tự đánh thức cửa sổ đang ẩn dưới khay hệ thống.
   - Cầu nối `_CrossThreadBridge` đảm bảo mọi sự kiện từ luồng Hook chuyển về luồng chính Qt qua `Qt.ConnectionType.QueuedConnection`.
4. **Hạ tầng Dịch vụ & Bảo mật (`services/`)**:
   - `ConfigService` ghi nguyên tử qua file `.tmp` rồi `replace()`, lọc trường qua `__dataclass_fields__` và sao lưu `.corrupt.bak` nếu JSON lỗi.
   - `LoggingService` áp dụng `PrivacyRedactionFilter` chặn rò rỉ dữ liệu văn bản vào file log.
   - Hỗ trợ đầy đủ cả chế độ cài đặt chuẩn (`%APPDATA%\VietTelex`) và chế độ Portable (`./data` khi có `portable.flag` hoặc `--portable`).

### 1.3. Chỉ số Hiệu năng Baseline (Đo thực tế trước khi nâng cấp)
| Chỉ số đo đạc trên máy hiện tại | Giá trị Baseline (v1.0) | Ngưỡng mục tiêu cho v2.0 |
| :--- | :--- | :--- |
| Độ trễ trung bình `TelexBuffer.feed(ch)` | **`3.67 µs` / ký tự** | `< 10 µs` / ký tự |
| Độ trễ trung bình `KeyboardService.handle_vk_event` | **`156.72 µs` / sự kiện** (~0.15 ms) | `< 300 µs` (nhỏ hơn 1.000 lần giới hạn 300 ms của Windows) |
| Bộ nhớ RAM tiến trình nền (RSS baseline) | **`27.23 MB`** | `< 45 MB` khi chạy nền dưới Tray |
| Thời gian chạy toàn bộ bộ kiểm thử tự động | **`2.53 giây`** (136 tests) | `< 6 giây` |

---

## 2. Kết quả Chạy Toàn bộ Kiểm thử Hiện tại

Đã thực thi lệnh `python -m pytest -v` trên toàn bộ repository hiện tại. Kết quả đạt **136/136 PASSED (100%)**:

| Module kiểm thử | Số lượng Test | Trạng thái | Phạm vi bảo vệ |
| :--- | :---: | :---: | :--- |
| `tests/test_telex_engine.py` | 80 | **PASSED** | Nguyên âm, 5 dấu thanh, xóa dấu `z`, mũ/móc, `đ/Đ`, hoa/thường, `Backspace`, ranh giới từ, số, dấu câu, hoàn tác phím lặp, dịch dấu tự động |
| `tests/test_app_ime.py` | 28 | **PASSED** | Tương thích ngược với lớp `TelexIME` trong `app.py` gốc |
| `tests/test_keyboard_service.py` | 14 | **PASSED** | Bật/tắt, hotkey `vkCode`, bypass `Ctrl+C/V`/`Alt+Tab`/`Win`, chống tái nhập `LLKHF_INJECTED`, đổi `HWND`, dừng/khởi động lại Listener |
| `tests/test_ui.py` | 5 | **PASSED** | Mở Dashboard, bật/tắt đồng bộ, điều hướng trang, đổi Theme Light/Dark, lưu/chặn xung đột hotkey, trang Chẩn đoán, ẩn xuống Tray |
| `tests/test_services.py` | 5 | **PASSED** | Chuẩn hóa hotkey, lưu/nạp JSON, khôi phục JSON hỏng, lọc bảo mật log, dọn log cũ, `StartupService` |
| `tests/test_tray_lifecycle.py` | 2 | **PASSED** | Khóa đơn tiến trình IPC, menu chuột phải 5 mục, nhấp đúp Tray, thoát sạch giải phóng Listener |
| `tests/test_e2e_typing.py` | 1 | **PASSED** | Luồng gõ câu tiếng Việt + chuyển chế độ tiếng Anh bằng `Ctrl+Shift+V` + sửa từ bằng `Backspace` |
| `tests/test_installer.py` | 1 | **PASSED** | Giải nén gói cài đặt vào `%APPDATA%`, tạo `VietTelex.lnk`, bắt buộc bật `start_with_windows` |
| **TỔNG CỘNG** | **136** | **136 PASSED** | **0 Failed, 0 Errors** |

---

## 3. Danh mục Chính xác Các Chức năng Đang Hoạt động

1. **Chuyển đổi kiểu gõ Telex sang Unicode dựng sẵn (NFC)** đầy đủ nguyên âm, dấu mũ/móc, `đ/Đ`, 5 thanh điệu và phím `z` xóa dấu.
2. **Tự động định vị lại dấu thanh chuẩn chính tả** khi người dùng gõ thêm nguyên âm hoặc phụ âm cuối.
3. **Hoàn tác phím lặp (`ass -> as`, `aaa -> aa`, `ddd -> dd`)** và giữ nguyên từ tiếng Anh bắt đầu bằng `w` (`win`, `web`, `window`).
4. **Đồng bộ tuyệt đối bộ đệm khi nhấn `Backspace`**, phím điều hướng, `Space`, `Enter`, chữ số, dấu câu và khi chuyển cửa sổ (`HWND`).
5. **Bỏ qua an toàn toàn bộ tổ hợp phím hệ thống** (`Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Ctrl+Z`, `Alt+Tab`, `Win+...`) qua kiểm tra `GetAsyncKeyState` thực tế.
6. **Chặn phím có chọn lọc trên Win32** (`suppress=False` + `win32_event_filter`) và **chống tự hook tái nhập 100%**.
7. **Phát chuỗi thay thế UTF-16 nguyên tử** bằng một lệnh `SendInput` duy nhất trên luồng worker tách biệt.
8. **Phím tắt toàn cục tùy chỉnh được** (mặc định `Ctrl+Shift+V` bật/tắt, `Ctrl+Shift+Q` thoát) kèm kiểm tra xung đột phím nóng.
9. **Khóa đơn tiến trình (`SingleInstanceGuard`)**: tự động đánh thức cửa sổ đang chạy thay vì tạo nhiều hook trùng lặp.
10. **Chạy nền System Tray hoàn chỉnh**: nhấn `X` thu nhỏ xuống khay, nhấp đúp mở Dashboard, menu chuột phải 5 thao tác, đổi màu icon và thông báo bóng nổi.
11. **Giao diện Fluent Desktop thu gọn (`660x460`)** tự căn giữa màn hình, hỗ trợ High-DPI scaling.
12. **Chuyển đổi tức thì 3 chế độ màu**: `Light Mode`, `Dark Mode` và `System Default` (đọc màu hệ thống Windows 10/11).
13. **Lưu trữ cấu hình JSON nguyên tử** tại `%APPDATA%\VietTelex\config\settings.json`, tự sao lưu và phục hồi mặc định khi file lỗi.
14. **Chế độ Portable linh hoạt** (`--portable` hoặc `portable.flag`) tự kiểm tra quyền ghi và fallback an toàn về `%APPDATA%`.
15. **Khởi động cùng Windows cấp độ User (`HKCU\...\Run`)** luôn bật mặc định, không yêu cầu quyền Administrator.
16. **Nhật ký xoay vòng & Chẩn đoán thời gian thực**: bộ đếm uptime, đếm lỗi `Hook / Cấu hình / Unicode`, khởi động lại Listener nóng, mở thư mục log, sao chép báo cáo sạch, dọn log cũ và bộ lọc `PrivacyRedactionFilter`.
17. **Đóng gói thực thi độc lập (`VietTelex.exe`)** và **bộ cài đặt tự động một chạm (`VietTelex_Setup.exe`)** tạo lối tắt Desktop và tự khởi chạy.

---

## 4. Phân tích Điểm Nguy cơ Xung đột Khi Mở rộng Lên VietTelex 2.0

### 4.1. Xung đột giữa Smart Text Studio (Gõ tắt) với `KeyboardService` & `TelexBuffer`
- **Điểm xung đột 1 – Ký tự tiền tố gõ tắt (`;email`, `/sign`, `;phone1`) bị nuốt ở nhánh reset**:
  - Tại `core/keyboard_service.py` (dòng 96–101 & 662–664), các phím dấu câu OEM (`;` ứng với `vk=0xBA`, `/` ứng với `vk=0xBF`) và chữ số (`0-9`) hiện chỉ gọi `self._buffer.reset()` rồi trả về `False`, và `_vk_to_ascii_letter` chỉ nhận `a-z`/`A-Z`.
  - **Giải pháp**: Bổ sung bộ theo dõi từ khóa tắt độc lập trong RAM (`InputStateManager` / `SnippetMatcher` giới hạn 32 ký tự cuối kể từ ranh giới từ), dịch thêm ký tự ASCII in được (`;`, `/`, `.`, `-`, `_`, `0-9`) mà **không sửa `TelexBuffer`**.
- **Điểm xung đột 2 – Sai lệch số lượng `Backspace` khi từ khóa tắt bị biến đổi Telex giữa chừng (RẤT NGHIÊM TRỌNG)**:
  - *Ví dụ thực tế*: Người dùng đặt từ khóa `;report` (7 phím gõ) khi đang bật Tiếng Việt. Khi gõ `;` -> `r` -> `e` -> `p` -> `o` -> `r`, chữ `r` thứ hai biến `o` thành `ỏ`, khiến trên màn hình thực tế đang hiển thị **`;repỏt` (chỉ có 6 ký tự Unicode, không phải 7!)**. Nếu bộ gõ tắt gửi `7` lần `Backspace` theo độ dài từ khóa thô `len(";report")`, nó sẽ **xóa lẹm mất 1 ký tự văn bản đứng trước dấu `;`**!
  - **Giải pháp**: `InputStateManager` theo dõi chính xác cặp `(raw_keystrokes, displayed_char_count)` kể từ ranh giới từ gần nhất (cập nhật `displayed_char_count += len(insert_text) - backspaces` sau mỗi bước của `TelexBuffer`). Khi khớp mẫu lúc nhấn phím kích hoạt (`Space`/`Tab`/`Enter` hoặc khớp tức thì), số lượng `Backspace` cần xóa được lấy từ `displayed_char_count` thực tế trên màn hình — chính xác tuyệt đối 100% trong cả chế độ Việt lẫn Anh!
- **Điểm xung đột 3 – Văn bản nhiều dòng, biến động `{{name}}` và ô mật khẩu**:
  - Gửi `VK_RETURN` trực tiếp trong ứng dụng chat (Zalo, Teams, Messenger, Telegram) sẽ làm gửi tin nhắn đi ngay lập tức thay vì xuống dòng; với mẫu nhiều dòng cần dùng `Shift+Enter` hoặc cơ chế dán nguyên khối qua hàng đợi ngoài luồng Hook.
  - Mẫu có biến động (`{{name}}`, `{{custom_field}}`): **Tuyệt đối không mở hộp thoại Qt trên luồng Hook**. Phải lưu `target_hwnd` hiện tại, phát tín hiệu `QueuedConnection` về UI thread để mở hộp thoại điền biến; nếu người dùng bấm Hủy thì giữ nguyên hoặc hoàn tác sạch, nếu Đồng ý thì trả focus về `target_hwnd` rồi chèn trên worker thread.
  - Ô mật khẩu: Kiểm tra nhanh cờ `ES_PASSWORD` trên `hwndFocus` (qua `GetGUIThreadInfo`) kết hợp danh sách ứng dụng quản lý mật khẩu/loại trừ để không bao giờ bung gõ tắt trong ô mật khẩu.

### 4.2. Xung đột giữa Clipboard Intelligence với Hotkey, Thao tác Nội bộ & Quyền riêng tư
- **Điểm xung đột 1 – Tự bắt lặp Clipboard nội bộ (Self-Capture Loop)**:
  - Khi VietTelex dùng Clipboard để chèn lại mục lịch sử, bung mẫu văn bản dài, hoặc bấm nút *"Sao chép chẩn đoán"*, tín hiệu `QClipboard.dataChanged` sẽ bắn ngược lại vào `ClipboardService` gây nhân bản mục lịch sử hoặc xáo trộn thứ tự.
  - **Giải pháp**: Đặt cờ bảo vệ nội bộ `_internal_clipboard_op` trong `ClipboardService` và tôn trọng các định dạng bảo mật chuẩn của Windows 10/11 (`ExcludeClipboardContentFromMonitorProcessing`, `CanIncludeInClipboardHistory`, `ClipboardViewerIgnore`) để tự động bỏ qua mật khẩu từ trình quản lý mật khẩu (Bitwarden, 1Password, KeePass...).
- **Điểm xung đột 2 – Phím tắt `Ctrl+Shift+C` đụng độ Windows Terminal & DevTools**:
  - `Ctrl+Shift+C` trùng tổ hợp Copy trong Windows Terminal và Inspect trong Chrome DevTools.
  - **Giải pháp**: Xây dựng bộ định tuyến `HotkeyRegistry` hỗ trợ nhiều phím tắt tùy chỉnh (`Toggle IME`, `Quit`, `Clipboard Manager`, `Command Palette`, `Game Mode`) kèm khả năng tự động nhường phím tắt phụ khi cửa sổ hiện hành nằm trong danh sách loại trừ hoặc đang bật Game Mode.
- **Điểm xung đột 3 – Mất cửa sổ đích khi mở Popup Clipboard / Command Palette**:
  - Khi cửa sổ Clipboard hoặc Command Palette bật lên nhận focus để người dùng gõ tìm kiếm, `GetForegroundWindow()` trở thành cửa sổ của VietTelex.
  - **Giải pháp**: Lưu `last_external_hwnd` (cửa sổ hợp lệ gần nhất không thuộc PID của VietTelex) ngay trước khi mở popup; khi người dùng nhấn `Enter` chọn chèn hoặc nhấn `Esc` hủy, ẩn popup và khôi phục `SetForegroundWindow(last_external_hwnd)` mượt mà trước khi phát văn bản.

### 4.3. Xung đột giữa Smart App Profiles / Game Mode với `AppController` & `KeyboardService`
- **Điểm xung đột 1 – Ghi đè cấu hình gốc khi chuyển đổi cửa sổ tự động**:
  - Hiện tại `AppController.set_ime_enabled()` (`viettelex_app/controller.py` dòng 162–187) vừa lưu thẳng xuống `settings.json` vừa bắn thông báo Toast. Nếu `AppProfileService` gọi trực tiếp hàm này mỗi khi người dùng `Alt+Tab` qua lại giữa Word và VS Code/Game, ổ cứng sẽ bị ghi JSON liên tục, thông báo bật/tắt nổ liên hồi và làm mất trạng thái mặc định mà người dùng đã chọn!
  - **Giải pháp**: Tách rõ **Trạng thái Gốc của Người dùng (`user_ime_enabled`)** và **Trạng thái Hiệu lực Thời gian thực (`EffectiveInputContext`)**. Khi chuyển sang ứng dụng có Profile riêng hoặc Game Mode, chỉ cập nhật `EffectiveInputContext` trong RAM (đồng bộ lên badge giao diện/Tray mà không ghi đè `settings.json` và không spam Toast!). Khi thoát ứng dụng có Profile riêng, tự động khôi phục về đúng `user_ime_enabled`.
- **Điểm xung đột 2 – Vị trí kiểm tra `cur_hwnd` trong `KeyboardService.handle_vk_event`**:
  - Tại `core/keyboard_service.py` dòng 641–649, lệnh kiểm tra đổi cửa sổ `cur_hwnd` đang nằm *sau* câu lệnh `if not self._enabled: return False`. Đồng thời **tuyệt đối không được gọi Win32 `OpenProcess` / `QueryFullProcessImageNameW` trong callback `WH_KEYBOARD_LL`** vì tốn thời gian syscall.
  - **Giải pháp**: `AppProfileService` theo dõi sự kiện đổi cửa sổ foreground hoàn toàn độc lập ngoài luồng Hook (qua `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` hoặc chu kỳ kiểm tra nhẹ khi `HWND` đổi, có cache `HWND -> exe_name`), sau đó chỉ đẩy các cờ boolean nguyên tử (`ime_active`, `smart_text_active`, `game_mode_active`) sang `KeyboardService` với chi phí đọc trong Hook bằng `O(1)` (`~0.1 µs`).

### 4.4. Xung đột Bố cục Giao diện & Bộ nhớ Chạy nền
- Cửa sổ chính hiện tại được tối ưu thu gọn ở mức `660x460` (`SideNav` rộng `156px`). Việc mở rộng từ 3 trang lên 8 trang nội trú + 1 bảng lệnh nổi (`Command Palette`) nếu khởi tạo đồng loạt lúc mở app sẽ làm tăng RAM chạy nền và tràn chiều dọc thanh điều hướng.
- **Giải pháp**: Đặt danh sách mục trong `SideNav` vào vùng cuộn mượt gọn gàng (chia nhóm trực quan) và áp dụng **Lazy Loading** cho các trang chuyên sâu (chỉ khởi tạo widget trang khi người dùng mở trang đó lần đầu). `Command Palette` tách thành hộp thoại nổi độc lập không làm phình cửa sổ chính.

---

## 5. Đề xuất Kiến trúc Mở rộng Ít Thay đổi Nhất (Minimal-Invasion Architecture)

### 5.1. Nguyên tắc Mở rộng Không Xâm lấn
1. **Giữ nguyên 100% `telex_engine.py` và `app.py`**: Không sửa đổi bất kỳ dòng nào của thuật toán `TelexBuffer`.
2. **Mở rộng `KeyboardService` bằng Hook Plugin / Callback mỏng (`O(1)`)**:
   - Chỉ bổ sung bảng `extra_hotkeys` (tra cứu bằng `(frozenset_mods, vk_code)`) và một điểm gọi mỏng tới `InputStateManager` (xử lý hoàn toàn trong bộ nhớ RAM, dưới `15 µs`, đẩy mọi tác vụ bung mẫu hoặc gọi hộp thoại sang worker/UI thread).
   - Toàn bộ các tham số khởi tạo hiện có của `KeyboardService` giữ nguyên giá trị mặc định để 100% bài kiểm thử cũ chạy không cần sửa đổi.
3. **Bổ sung `FeatureCoordinator` song song với `AppController`**:
   - Giữ `AppController` gọn sạch cho các chức năng cốt lõi v1.0; `FeatureCoordinator` đóng vai trò kết nối các dịch vụ mới (`SmartTextService`, `ClipboardService`, `AppProfileService`, `TextProcessingService`, `AnalyticsService`, `PrivacyService`, `CommandRegistry`) với `AppController` và `KeyboardService`.
4. **Chiến lược Lưu trữ Kết hợp (JSON + SQLite stdlib)**:
   - Không cài thêm bất kỳ thư viện database bên thứ ba nào — dùng trực tiếp `sqlite3` chuẩn của Python 3.13.
   - `config/settings.json`: Cấu hình chung, phím tắt, cờ quyền riêng tư (Opt-in Clipboard, Opt-in AI, Pause History, Focus/Game Mode).
   - `config/snippets.json`: Danh sách mẫu gõ tắt Smart Text (dễ sao lưu, Import/Export JSON).
   - `config/app_profiles.json`: Cấu hình theo từng tiến trình `.exe` và danh sách ứng dụng loại trừ / Game.
   - `storage/viettelex.db` (SQLite, chế độ WAL): Bảng `clipboard_items` (lịch sử Clipboard cục bộ khi người dùng bật Opt-in, hỗ trợ ghim, phân loại, tìm kiếm FTS/LIKE, giới hạn dung lượng & tự xóa theo hạn lưu trữ) và bảng `daily_metrics` (chỉ lưu số đếm tổng hợp theo ngày `YYYY-MM-DD`, không lưu nội dung phím gõ).

### 5.2. Sơ đồ Kiến trúc Tổng thể VietTelex 2.0

```mermaid
flowchart TB
    subgraph CORE["Core Input Layer (O(1) Real-Time, Offline)"]
        KS["KeyboardService (WH_KEYBOARD_LL + SendWorker)"]
        ISM["InputStateManager (Token & Displayed-Length Tracker)"]
        TE["TelexBuffer (telex_engine.py - NGUYÊN BẢN)"]
    end

    subgraph APP["Application Coordination Layer"]
        AC["AppController (Core State, Config, Diagnostics)"]
        FC["FeatureCoordinator (2.0 Modules Orchestrator)"]
        LC["LifecycleManager & SingleInstanceGuard"]
    end

    subgraph SVC["Independent Services Layer"]
        STS["SmartTextService (Snippets, {{vars}}, Undo)"]
        CBS["ClipboardService (Opt-in History, Guard, Pin)"]
        APS["AppProfileService (Foreground HWND, Game/Focus Mode)"]
        TPS["TextProcessingService (Spellcheck, NFC, Case, AI Adapter)"]
        ANS["AnalyticsService (Aggregated Daily Counters)"]
        PRS["PrivacyService (Opt-in Gate, Excluded Apps, Wipe)"]
        DB["StorageManager (SQLite WAL + JSON Backup/Migration)"]
    end

    subgraph UI["PySide6 Fluent Desktop UI (Lazy-Loaded Pages)"]
        MW["MainWindow (660x460 Compact Shell)"]
        P_OLD["Dashboard | Settings | Diagnostics | SystemTray"]
        P_NEW["Smart Text | Clipboard | App Profiles | Writing Assistant | Analytics"]
        CP["CommandPaletteOverlay (Floating Ctrl+Shift+Space)"]
    end

    KS --> ISM
    ISM --> TE
    KS <-->|"Atomic State & Worker Queue"| FC
    LC --> AC & FC
    FC <--> AC
    FC --> STS & CBS & APS & TPS & ANS & PRS
    STS & CBS & APS & ANS & PRS --> DB
    MW --> P_OLD & P_NEW
    UI <-->|"Qt Queued Signals/Slots"| AC & FC
    CP <--> FC
```

---

## 6. Danh sách Chi tiết File Không Chạm, Cần Chỉnh sửa & Cần Tạo mới

### 6.1. Các tệp ĐƯỢC BẢO TOÀN NGUYÊN TRẠNG (Không chỉnh sửa)
- `telex_engine.py` *(Bảo toàn tuyệt đối 100% thuật toán Telex)*
- `app.py` *(Bảo toàn bản CLI gốc)*
- `core/engine_loader.py`
- `services/startup_service.py`
- Toàn bộ 8 tệp kiểm thử hiện có trong `tests/` *(Giữ nguyên làm chốt chặn hồi quy)*

### 6.2. Các tệp hiện có CẦN CHỈNH SỬA TỐI THIỂU (Tương thích ngược 100%)
1. `viettelex_app/__init__.py`: Nâng hằng số phiên bản hiển thị lên `2.0.0` (khi hoàn tất tích hợp).
2. `core/keyboard_service.py`:
   - Mở rộng đăng ký danh sách `extra_hotkeys` động (`Clipboard`, `Command Palette`, `Game Mode`).
   - Thêm hook mỏng tùy chọn (`input_interceptor`) kết nối `InputStateManager` cho Smart Text và cờ tạm ngưng theo `EffectiveInputContext` (giữ nguyên toàn bộ mặc định cũ).
   - Bổ sung hàm gửi văn bản an toàn cho nội dung nhiều dòng (`Shift+Enter`).
3. `services/config_service.py`:
   - Bổ sung các trường cấu hình mới có giá trị mặc định an toàn vào `AppConfig` (`clipboard_enabled: bool = False` theo chuẩn Opt-in, `clipboard_hotkey: str = "Ctrl+Shift+C"`, `command_palette_hotkey: str = "Ctrl+Shift+Space"`, `game_mode_hotkey: str = "Ctrl+Shift+G"`, `smart_text_enabled: bool = True`, `app_profiles_enabled: bool = True`, `analytics_enabled: bool = True`, `focus_mode: bool = False`, `ai_enabled: bool = False`).
   - Mở rộng kiểm tra trùng lặp trên toàn bộ tập phím tắt đang bật (vẫn giữ nguyên hàm `validate_hotkeys(toggle, quit)` cũ).
4. `services/logging_service.py`:
   - Mở rộng `PrivacyRedactionFilter` chặn thêm các khóa nhạy cảm (`snippet_body`, `clipboard_text`, `assistant_input`).
5. `viettelex_app/controller.py` & `viettelex_app/lifecycle.py`:
   - Tách `set_effective_ime_state()` (theo App Profile tạm thời, không ghi đè `settings.json`) khỏi `set_ime_enabled()` (thao tác chủ động của người dùng).
   - Khởi chạy và dừng sạch `FeatureCoordinator` trong `LifecycleManager`.
6. `ui/main_window.py`, `ui/dashboard.py`, `ui/settings.py`, `ui/diagnostics.py`, `ui/tray.py`, `ui/icon_factory.py`:
   - `MainWindow`: Hỗ trợ thanh điều hướng cuộn gọn kèm **Lazy Page Loader** cho các trang mới.
   - `DashboardPage`: Thêm khu vực truy cập nhanh và thẻ tóm tắt năng suất gọn nhẹ.
   - `SettingsPage`: Bổ sung nhóm thiết lập *Smart Text*, *Clipboard*, *Quyền riêng tư (Privacy Dashboard + Xóa dữ liệu)* và *Phím tắt mở rộng*.
   - `DiagnosticsPage`: Hiển thị thêm trạng thái các Services 2.0 (`SmartText`, `Clipboard`, `AppProfile`, `SQLite`).
   - `SystemTrayService`: Bổ sung truy cập nhanh *Command Palette*, *Clipboard*, *Game Mode / Focus Mode*.
7. `main.py`, `build.py`, `installer.py`, `README.md`:
   - Kết nối `FeatureCoordinator`, đảm bảo `build.py` đóng gói đầy đủ `sqlite3` và các module mới vào `VietTelex.exe` & `VietTelex_Setup.exe`, bảo toàn dữ liệu người dùng khi cài đè nâng cấp.

### 6.3. Các tệp MỚI cần tạo theo từng Module độc lập
- **Tầng Core & Điều phối**:
  - `core/input_state_manager.py` *(Theo dõi từ khóa gõ tắt + số ký tự hiển thị thực tế trên màn hình + kiểm tra ô mật khẩu)*
  - `viettelex_app/feature_coordinator.py` *(Điều phối trung tâm các module 2.0 và Command Registry)*
- **Tầng Dữ liệu & Dịch vụ (`services/`)**:
  - `services/storage_service.py` *(Quản lý SQLite WAL, schema migration, backup/restore an toàn)*
  - `services/privacy_service.py` *(Quản lý Opt-in, kiểm tra cửa sổ mật khẩu / ứng dụng loại trừ, xóa sạch dữ liệu tức thì)*
  - `services/smart_text_service.py` *(CRUD mẫu văn bản, nhóm, tìm kiếm, biến động `{{date}}`/`{{time}}`/`{{custom}}`, Import/Export JSON, hoàn tác)*
  - `services/clipboard_service.py` *(Lịch sử Clipboard Opt-in, `ClipboardGuard` chống lặp, ghim, phân loại, giới hạn dung lượng & thời gian lưu, Pause History)*
  - `services/app_profile_service.py` *(Theo dõi foreground process an toàn, chuyển đổi Profile tự động, danh sách loại trừ, Game Mode & Focus Mode)*
  - `services/text_processing_service.py` *(Chuẩn hóa Unicode NFC, khoảng trắng, dấu câu, Hoa/Thường/Title Case, bỏ dấu tiếng Việt, phát hiện lỗi chính tả/lỗi gõ tiếng Việt phổ biến offline + `AIProviderAdapter` bất đồng bộ tùy chọn)*
  - `services/analytics_service.py` *(Thống kê tổng hợp theo ngày/tuần/tháng, ước tính thời gian tiết kiệm, tắt/xóa thống kê)*
- **Tầng Giao diện (`ui/`)**:
  - `ui/smart_text_page.py` *(Smart Text Studio + hộp thoại nhập biến động nhanh)*
  - `ui/clipboard_page.py` *(Clipboard Manager dạng card/bảng hiện đại, tìm kiếm, ghim, chèn lại vào `last_external_hwnd`)*
  - `ui/app_profiles_page.py` *(Quản lý App Profiles, chọn tiến trình đang mở, cấu hình loại trừ & Game Mode)*
  - `ui/writing_assistant_page.py` *(Trình xử lý văn bản, xem trước so sánh Trước/Sau, chấp nhận/từ chối từng đề xuất)*
  - `ui/command_palette.py` *(Bảng lệnh nổi `Ctrl+Shift+Space` điều hướng hoàn toàn bằng bàn phím)*
  - `ui/analytics_page.py` *(Biểu đồ & thống kê năng suất trực quan vẽ bằng `QPainter` nhẹ, không cần thư viện ngoài)*
- **Tầng Kiểm thử Mới (`tests/`)**:
  - `tests/test_smart_text.py`
  - `tests/test_clipboard_service.py`
  - `tests/test_app_profiles.py`
  - `tests/test_writing_assistant.py`
  - `tests/test_command_palette.py`
  - `tests/test_analytics_privacy.py`

---

## 7. Thứ tự Triển khai Độc lập (7 Mốc Có thể Chạy & Kiểm thử Riêng)

Tuân thủ nghiêm ngặt thứ tự ưu tiên: **Stability > Typing Accuracy > Privacy > Performance > Features > Visual Effects**.

| Mốc | Tên Mốc | Phạm vi Thực hiện | Điều kiện Nghiệm thu Độc lập |
| :---: | :--- | :--- | :--- |
| **Mốc 1** | **Foundation & Core Extension Hooks** *(Đang ở bước Audit)* | Hoàn tất Audit Report; xây dựng `storage_service.py`, `privacy_service.py`, `input_state_manager.py`, mở rộng không xâm lấn `config_service.py` & `keyboard_service.py` (`HotkeyRegistry` + `EffectiveInputContext`), khung Lazy Navigation trong `MainWindow`. | 136 test cũ xanh 100% + test nền tảng mới xanh; ứng dụng chạy ổn định không đổi hành vi gõ. |
| **Mốc 2** | **Smart Text Studio** | Xây dựng `smart_text_service.py` + `ui/smart_text_page.py` + hộp thoại biến động `{{...}}` + bung gõ tắt thực tế (1 dòng & nhiều dòng, cả chế độ Việt/Anh, có hoàn tác, chặn ô mật khẩu) + Import/Export JSON. | Tạo/sửa/xóa/bung mẫu `;email`, `;date`, `;report` chính xác trong trình soạn thảo mà không xóa lẹm ký tự; vượt qua `test_smart_text.py`. |
| **Mốc 3** | **Clipboard Intelligence** | Xây dựng `clipboard_service.py` (mặc định **Opt-in TẮT**) + `ClipboardGuard` + lọc mật khẩu + `ui/clipboard_page.py` + hotkey `Ctrl+Shift+C` + chèn lại đúng cửa sổ trước đó + Pause/Wipe/TTL. | Bật Opt-in mới lưu; sao chép, tìm kiếm, ghim, chèn lại hoạt động thật; không tự bắt lặp; vượt qua `test_clipboard_service.py`. |
| **Mốc 4** | **Smart App Profiles, Game Mode & Focus Mode** | Xây dựng `app_profile_service.py` nhận diện foreground `.exe` an toàn + `ui/app_profiles_page.py` + chuyển chế độ Việt/Anh/SmartText tạm thời không ghi đè cấu hình gốc + Game Mode (bảo toàn WASD) & Focus Mode. | Chuyển cửa sổ tự đổi chế độ mượt, không ghi đĩa liên tục, không spam thông báo; vượt qua `test_app_profiles.py`. |
| **Mốc 5** | **Vietnamese Writing Assistant** | Xây dựng `text_processing_service.py` (NFC, khoảng trắng, dấu câu, Hoa/Thường/Title Case, bỏ dấu, kiểm tra lỗi chính tả/gõ tiếng Việt offline + khung `AIProviderAdapter` bất đồng bộ tắt mặc định) + `ui/writing_assistant_page.py` (so sánh Trước/Sau). | Mọi công cụ xử lý văn bản chạy hoàn toàn offline, từ chối thay đổi giữ nguyên văn bản gốc; vượt qua `test_writing_assistant.py`. |
| **Mốc 6** | **Command Palette & Typing Intelligence** | Xây dựng `ui/command_palette.py` (`Ctrl+Shift+Space`, điều hướng bàn phím, trả focus an toàn khi `Esc`) + `analytics_service.py` + `ui/analytics_page.py` + cập nhật Privacy Dashboard trong Settings. | Mở/tìm/chạy lệnh không cần chuột; thống kê chỉ lưu số đếm tổng hợp (0% keylogger); vượt qua `test_command_palette.py` & `test_analytics_privacy.py`. |
| **Mốc 7** | **Finalization, Performance & Packaging** | Kiểm thử tích hợp toàn diện, đo lại độ trễ Hook & RAM so với Baseline mục 1.3, đóng gói `VietTelex.exe` + `VietTelex_Setup.exe` + Portable Package, xuất Build Report, Release Notes & cập nhật `README.md`. | 100% test cũ + mới PASSED, chạy thực tế bản `.exe` & bộ cài Setup không lỗi, không rò rỉ tiến trình, giữ nguyên dữ liệu khi cập nhật. |

---

## 8. Bộ Kiểm thử Hồi quy Bắt buộc (Mandatory Regression Matrix)

Sau **mỗi mốc triển khai**, bắt buộc chạy và vượt qua toàn bộ các chốt chặn hồi quy sau trước khi chuyển sang mốc kế tiếp:

1. **Chốt chặn Thuật toán Telex (`tests/test_telex_engine.py` & `tests/test_app_ime.py` – 108 tests)**:
   - Không được suy giảm bất kỳ quy tắc bỏ dấu, mũ/móc, `đ/Đ`, chữ hoa/thường, hoàn tác phím lặp (`ass`, `aaa`, `ddd`), từ tiếng Anh (`win`, `web`), hay đồng bộ `Backspace`.
2. **Chốt chặn Độ an toàn Keyboard Hook (`tests/test_keyboard_service.py` & `tests/test_e2e_typing.py` – 15 tests)**:
   - Không tạo nhiều hơn 1 Listener khi bật/tắt, đổi Profile hoặc mở/đóng cửa sổ.
   - Không nhân đôi ký tự, không mất ký tự, không tự hook lại sự kiện `SendInput` (`LLKHF_INJECTED` & `VIETTELEX_EXTRA_INFO`).
   - Không chặn `Ctrl+C`, `Ctrl+V`, `Alt+Tab`, `Win+...`, phím WASD trong Game Mode.
   - Độ trễ trung bình trong `handle_vk_event` duy trì `< 300 µs` (không truy vấn SQLite/JSON/OpenProcess/AI bên trong callback Hook).
3. **Chốt chặn Quyền riêng tư & Bảo mật (`Privacy First` Gate)**:
   - Kiểm tra tự động file `viettelex.log` và cơ sở dữ liệu `viettelex.db` sau phiên chạy thử: xác nhận **0%** chuỗi văn bản gõ thường xuất hiện trong log hoặc bảng thống kê; xác nhận Clipboard không lưu gì khi chưa bật Opt-in hoặc đang ở chế độ Pause / cửa sổ mật khẩu.
4. **Chốt chặn Vòng đời, Giao diện & Đóng gói (`tests/test_ui.py`, `tests/test_tray_lifecycle.py`, `tests/test_installer.py`)**:
   - Đóng cửa sổ `X` thu nhỏ xuống System Tray; chọn `Thoát` giải phóng sạch Hook trong `< 2.0s` và không còn tiến trình chạy ngầm.
   - Chạy `VietTelex.exe --smoke-test` và `VietTelex_Setup.exe` thành công với mã thoát `0`, giữ nguyên cấu hình người dùng khi nâng cấp từ bản v1.0 lên v2.0.
