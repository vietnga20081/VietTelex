# VietTelex 2.0.0 – Release Notes

**Phiên bản phát hành:** `2.0.0`  
**Tên phát hành:** *VietTelex 2.0 – Smart Vietnamese Input & Productivity Platform for Windows*  
**Nền tảng hỗ trợ:** Windows 10 & Windows 11 (64-bit)

---

## Điểm nhấn Phát hành

**VietTelex 2.0.0** nâng cấp VietTelex từ một bộ gõ tiếng Việt Desktop gọn nhẹ thành **Nền tảng Nhập liệu Tiếng Việt Thông minh & Năng suất Cá nhân**, trong khi **bảo toàn nguyên vẹn 100% lõi thuật toán `telex_engine.py`** cùng tốc độ phản hồi siêu thấp (`< 15 µs` trên mỗi sự kiện phím) và triết lý **100% Offline-First, Zero Keylogging**.

---

## Tính năng Mới trong Phiên bản 2.0.0

### 1. Smart Text Studio (Gõ tắt & Mẫu văn bản động)
- Mở rộng từ khóa tắt (ví dụ: `;date`, `;time`, `;datetime`, `;email`, `;addr`, `;sig`) theo phím kích hoạt (`Space`, `Tab`, `Enter`) hoặc khớp tức thì.
- Hỗ trợ biến động thời gian thực (`{{date}}`, `{{time}}`, `{{datetime}}`, `{{clipboard}}`) và bộ biến cá nhân hóa tùy chỉnh (`{{my_name}}`, `{{my_email}}`, `{{company}}`, ...).
- Bộ quản lý trạng thái nhập liệu `InputStateManager` theo dõi chính xác số ký tự Unicode thực tế hiển thị trên màn hình, giúp xóa đúng độ dài từ khóa tắt ngay cả khi từ khóa bị biến đổi dấu Telex giữa chừng.
- Hỗ trợ chèn đoạn văn nhiều dòng bằng tổ hợp xuống dòng mềm `Shift+Enter` an toàn trong các ứng dụng nhắn tin, kèm tính năng hoàn tác gõ tắt và nhập/xuất tệp `.json`.

### 2. Clipboard Intelligence (Quản lý Lịch sử Clipboard Thông minh)
- Thiết kế **Opt-in (Mặc định Tắt)** — chỉ lưu lịch sử khi người dùng chủ động bật.
- Tự động phân loại nội dung sao chép: `Văn bản`, `Liên kết (URL)`, `Email`, `Số điện thoại`, `Đoạn mã (Code)`.
- Tìm kiếm nhanh theo từ khóa và bộ lọc nhóm, ghim (`Pin`) mục quan trọng, tạm dừng thu thập (`Pause`), tự động dọn mục quá hạn theo số ngày lưu trữ (`TTL`) và dán trực tiếp trở lại cửa sổ trước đó (`Ctrl+Shift+C`).
- Tự động bỏ qua dữ liệu nhạy cảm từ các trình quản lý mật khẩu và cờ bảo mật clipboard của Windows.

### 3. Smart App Profiles & Game / Focus Mode
- Tự động chuyển chế độ **Tiếng Việt / Tiếng Anh**, bật/tắt **Gõ tắt** hoặc kích hoạt **Game Mode** riêng theo từng tệp thực thi ứng dụng (`.exe`) và tự động khôi phục trạng thái chung khi chuyển sang cửa sổ khác.
- **Game / Focus Mode (`Ctrl+Shift+G`)**: Tạm ngắt biến đổi Telex, lọc cụm phím di chuyển `WASD` và tắt thông báo nổi để chơi game hoặc trình chiếu mượt mà.

### 4. Vietnamese Writing Assistant (Trợ lý Biên tập Tiếng Việt Offline)
- Chuẩn hóa mã **Unicode dựng sẵn (NFC)**, dọn khoảng trắng thừa và chuẩn hóa dấu câu tiếng Việt.
- Chuyển đổi kiểu chữ (`IN HOA`, `chữ thường`, `Viết Hoa Đầu Câu`, `Viết Hoa Đầu Từ`) và **Bỏ dấu Tiếng Việt**.
- Kiểm tra chính tả, quy tắc đặt vị trí dấu thanh và khôi phục từ tiếng Anh bị gõ nhầm dấu Telex **100% Offline**, đi kèm giao diện xem trước **Trước / Sau** và hộp kiểm chọn áp dụng từng gợi ý.
- Hỗ trợ cổng `AIProviderAdapter` tùy chọn (mặc định Tắt, yêu cầu xác nhận rõ ràng trước mỗi lần gửi).

### 5. Command Palette (`Ctrl+Shift+Space`) & Typing Intelligence
- **Command Palette (`Ctrl+Shift+Space`)**: Hộp thoại tìm kiếm lệnh nổi điều hướng hoàn toàn bằng bàn phím, ưu tiên hiển thị các lệnh dùng gần đây.
- **Typing Intelligence**: Thống kê cục bộ số từ đã gõ, số lần bung gõ tắt, thời gian tiết kiệm ước tính trong ngày và biểu đồ 7 ngày gần nhất mà không lưu bất kỳ nội dung phím gõ nào.

### 6. Privacy Dashboard & Hạ tầng Lưu trữ Bền vững
- Cơ sở dữ liệu cục bộ **SQLite (`WAL`)** kết hợp ghi tệp JSON nguyên tử.
- **Bảng điều khiển Quyền riêng tư (Privacy Dashboard)** ngay trong *Cài đặt*: tắt/bật từng mô-đun thu thập, sao lưu & khôi phục toàn bộ dữ liệu sang tệp `.zip`, xóa riêng lịch sử Clipboard, đặt lại thống kê hoặc **xóa sạch toàn bộ dữ liệu 2.0 chỉ với 1 cú nhấp chuột**.
- Bổ sung nút **Kiểm tra bản mới** thủ công (không tự động kết nối mạng ngầm).

---

## Tương thích Ngược & Nâng cấp An toàn

- **Bảo toàn 100% lõi v1.0**: `telex_engine.py`, `app.py`, cơ chế Win32 Selective Hook, khóa đơn tiến trình `SingleInstanceGuard` và menu System Tray chuẩn hoạt động ổn định tuyệt đối.
- **Nâng cấp không mất dữ liệu**: Chạy `VietTelex_Setup.exe` đè lên bản v1.0 sẽ tự động giữ nguyên giao diện, phím tắt và toàn bộ dữ liệu cá nhân hiện có của người dùng.

---

## Các Gói Phân phối Phát hành

1. **`VietTelex_Setup.exe`** *(Khuyên dùng cho đa số người dùng)*: Bộ cài đặt tự động 1 chạm vào `%APPDATA%\VietTelex\app\`, tự tạo biểu tượng Desktop, bật khởi động cùng Windows và mở ứng dụng ngay.
2. **`VietTelex_2.0.0_Portable.zip`**: Bản Portable giải nén chạy ngay không cần cài đặt (đã kèm sẵn `portable.flag`, lưu toàn bộ dữ liệu trong thư mục `./data/`).
3. **`VietTelex/` (`VietTelex.exe`)**: Thư mục thực thi độc lập dành cho triển khai nội bộ hoặc đóng gói tùy chỉnh.
