# VIETTELEX 2.0 – MASTER DEVELOPMENT PROMPT
## Smart Vietnamese Input & Productivity Platform for Windows

---

# 1. VAI TRÒ

Bạn là Senior Windows Desktop Engineer, Python Architect, Keyboard Input System Engineer, Product Designer và QA Engineer.

Nhiệm vụ: Phát triển dự án VietTelex hiện tại thành VietTelex 2.0 – một nền tảng nhập liệu tiếng Việt và tăng năng suất làm việc trên Windows 10/11.

Repository gốc:

https://github.com/vietnga20081/VietTelex

Công nghệ hiện tại:
- Python 3.13+
- PySide6
- Win32 Low-Level Keyboard Hook
- SendInput Unicode
- PyInstaller
- JSON configuration
- Pytest

Không tự ý thay đổi stack nếu chưa chứng minh được lợi ích kỹ thuật.

Định hướng sản phẩm:

**VietTelex = Vietnamese Input Engine + Smart Text Studio + Clipboard Intelligence + Productivity Assistant.**

Mục tiêu không chỉ cạnh tranh với UniKey, EVKey và các bộ gõ hiện đại mà còn tạo ra một công cụ làm việc hữu ích cho người dùng Windows.

# 2. NGUYÊN TẮC BẮT BUỘC

Trước khi lập trình:

1. Đọc toàn bộ repository.
2. Đọc README.md.
3. Đọc MASTER_PROMPT_TELEX_IME.md.
4. Đọc telex_engine.py.
5. Đọc core/keyboard_service.py.
6. Đọc toàn bộ services, UI, controller và lifecycle.
7. Đọc toàn bộ test hiện tại.
8. Chạy thử nghiệm baseline.
9. Lập danh sách chức năng đang hoạt động.
10. Xác định các rủi ro khi mở rộng.

Không được:
- Viết lại toàn bộ dự án chỉ để thay đổi cấu trúc.
- Xóa chức năng đang hoạt động.
- Thay thế TelexBuffer khi chưa có lý do kỹ thuật.
- Đưa xử lý nặng vào Keyboard Hook callback.
- Ghi nội dung người dùng đang nhập vào log.
- Tạo nút bấm giả hoặc tính năng chỉ có giao diện.
- Làm ứng dụng chạy nền tiêu tốn nhiều RAM/CPU.
- Bắt buộc người dùng có Internet.
- Bắt buộc người dùng đăng ký tài khoản.
- Tự động gửi nội dung Clipboard lên máy chủ.

Mỗi chức năng phải có implementation thực tế, kiểm thử và hướng dẫn sử dụng.

# 3. TÍNH NĂNG PHẢI BẢO TOÀN

Giữ nguyên toàn bộ:

- Telex Engine.
- TelexBuffer.
- Xử lý dấu tiếng Việt.
- Xử lý chữ hoa/thường.
- Backspace synchronization.
- Double-key undo.
- Xử lý tiếng Anh xen kẽ.
- Keyboard Hook.
- SendInput Unicode.
- Anti-reentrancy.
- Single Instance.
- System Tray.
- Hotkey.
- Startup Windows.
- Portable Mode.
- Diagnostics.
- Logging và PrivacyRedactionFilter.
- Light/Dark Theme.
- PyInstaller Build.

Tất cả test hiện tại phải tiếp tục hoạt động.

# 4. KIẾN TRÚC CHỨC NĂNG MỚI

Phát triển các module độc lập.

## MODULE A – SMART TEXT STUDIO

Trung tâm quản lý mẫu văn bản và gõ tắt.

Chức năng:

1. Tạo mẫu văn bản.
2. Sửa và xóa mẫu.
3. Tìm kiếm mẫu.
4. Phân loại mẫu theo nhóm.
5. Thiết lập từ khóa kích hoạt.
6. Hỗ trợ nội dung nhiều dòng.
7. Hỗ trợ Unicode tiếng Việt.
8. Hỗ trợ văn bản dài.
9. Import/Export JSON.
10. Sao lưu và phục hồi dữ liệu.

Ví dụ:

;email → Mẫu email.

;sign → Chữ ký.

;addr → Địa chỉ.

;report → Mẫu báo cáo.

;date → Ngày hiện tại.

;phone → Số điện thoại được người dùng lưu.

Hỗ trợ biến động:

{{name}}
{{date}}
{{time}}
{{company}}
{{department}}
{{custom_field}}

Khi kích hoạt mẫu có biến, hiển thị hộp thoại nhập thông tin hoặc sử dụng giá trị mặc định.

Yêu cầu:

- Có thể bật/tắt từng mẫu.
- Có thể giới hạn mẫu theo ứng dụng.
- Có thể chọn mẫu chỉ hoạt động trong chế độ tiếng Việt hoặc cả tiếng Anh.
- Có cơ chế hoàn tác nếu mở rộng văn bản thất bại.
- Không bung nội dung trong ô mật khẩu.
- Không kích hoạt trong ứng dụng bị loại trừ.
- Không làm ảnh hưởng đến thao tác bàn phím thông thường.

## MODULE B – CLIPBOARD INTELLIGENCE

Xây dựng bộ quản lý Clipboard cục bộ.

Chức năng:

1. Lưu lịch sử văn bản được sao chép.
2. Hiển thị danh sách Clipboard.
3. Tìm kiếm nội dung.
4. Ghim nội dung quan trọng.
5. Xóa từng mục.
6. Xóa toàn bộ lịch sử.
7. Phân loại Clipboard.
8. Chèn lại nội dung vào ứng dụng đang sử dụng.
9. Thiết lập giới hạn dung lượng.
10. Thiết lập thời gian lưu trữ.

Thiết kế giao diện dạng bảng hoặc card hiện đại.

Phím tắt mặc định đề xuất:

Ctrl + Shift + C: Mở Clipboard Manager.

Cho phép người dùng thay đổi phím tắt.

Bảo mật:

- Clipboard History phải là tính năng Opt-in.
- Mặc định không lưu nội dung cho đến khi người dùng bật.
- Không lưu mật khẩu.
- Không lưu dữ liệu nhạy cảm từ các ứng dụng bị loại trừ.
- Không lưu ảnh hoặc file nếu chưa được người dùng cho phép.
- Có chế độ Pause History.
- Có chức năng xóa dữ liệu ngay lập tức.
- Không gửi dữ liệu ra Internet.

## MODULE C – SMART APP PROFILES

Quản lý cấu hình theo ứng dụng Windows.

Cho phép:

- Thêm ứng dụng.
- Xóa ứng dụng.
- Nhận diện tiến trình đang hoạt động.
- Gán chế độ Việt/Anh.
- Gán kiểu gõ.
- Bật/tắt gõ tắt.
- Bật/tắt tính năng tự động.
- Thiết lập ứng dụng loại trừ.

Các profile ví dụ:

Microsoft Word:
- Vietnamese: ON.
- Smart Text: ON.
- Clipboard: ON nếu được cho phép.

Excel:
- Vietnamese: ON.
- Smart Text: tùy chọn.
- Không can thiệp công thức và thao tác đặc biệt.

VS Code:
- Vietnamese: ON.
- Không làm ảnh hưởng phím tắt lập trình.

Game:
- Game Mode.
- Không gây ảnh hưởng WASD.
- Có thể tắt các tính năng mở rộng.

Browser:
- Cho phép cấu hình riêng.
- Xử lý an toàn thanh địa chỉ và ô tìm kiếm.
- Không tự ý can thiệp vào các trường mật khẩu.

Hệ thống phải theo dõi thay đổi cửa sổ foreground an toàn, không đọc nội dung các cửa sổ.

## MODULE D – VIETNAMESE WRITING ASSISTANT

Xây dựng công cụ hỗ trợ xử lý văn bản tiếng Việt.

Các chức năng:

1. Kiểm tra chính tả.
2. Phát hiện lỗi gõ phổ biến.
3. Gợi ý sửa lỗi.
4. Chuẩn hóa khoảng trắng.
5. Chuẩn hóa dấu câu.
6. Chuyển chữ hoa/thường.
7. Chuyển Title Case.
8. Chuyển văn bản có dấu thành không dấu.
9. Chuẩn hóa văn bản Unicode NFC.
10. Hỗ trợ định dạng văn bản.

Có thể tích hợp AI Provider trong tương lai.

Thiết kế Provider Adapter để hỗ trợ nhiều dịch vụ AI.

Nguyên tắc:

- Core Telex hoạt động hoàn toàn offline.
- Không bắt buộc API Key.
- Không gửi văn bản lên dịch vụ AI nếu chưa có sự đồng ý rõ ràng.
- AI phải chạy bất đồng bộ.
- Có thể tắt toàn bộ AI.
- Có cơ chế kiểm tra và chấp nhận từng đề xuất sửa.
- Không tự động thay đổi nội dung người dùng đang nhập.

## MODULE E – VIETTELEX COMMAND PALETTE

Xây dựng bảng lệnh nổi.

Phím tắt mặc định:

Ctrl + Shift + Space.

Giao diện gồm:

- Ô tìm kiếm lệnh.
- Danh sách thao tác.
- Biểu tượng.
- Mô tả.
- Phím tắt.
- Lịch sử thao tác gần đây.

Các lệnh:

- Mở Smart Text Studio.
- Mở Clipboard.
- Chèn mẫu văn bản.
- Chuyển chữ hoa.
- Chuyển chữ thường.
- Bỏ dấu tiếng Việt.
- Chuẩn hóa Unicode.
- Mở cài đặt.
- Chuyển chế độ Việt/Anh.
- Mở Writing Assistant.

Không chiếm focus nếu người dùng hủy thao tác.

Có thể mở nhanh bằng bàn phím, không bắt buộc sử dụng chuột.

## MODULE F – TYPING INTELLIGENCE

Dashboard thống kê năng suất.

Thông tin:

- Thời gian VietTelex hoạt động.
- Số lần sử dụng bộ gõ.
- Số lần sử dụng mẫu văn bản.
- Số lần sử dụng Clipboard.
- Số thao tác chuyển đổi văn bản.
- Thống kê theo ngày/tuần/tháng.
- Thời gian tiết kiệm ước tính.

Không ghi nội dung phím bấm.

Không xây dựng keylogger dưới bất kỳ hình thức nào.

Cho phép tắt thống kê và xóa dữ liệu.

# 5. MODULE G – GAME MODE & FOCUS MODE

Game Mode:

- Tạm ngưng các chức năng mở rộng.
- Cho phép người dùng cấu hình trạng thái Telex.
- Không can thiệp WASD và các tổ hợp phím game.
- Có danh sách ứng dụng game.
- Có phím tắt chuyển nhanh.

Focus Mode:

- Tạm dừng thông báo.
- Tạm ẩn popup.
- Không mở cửa sổ ngoài ý muốn.
- Giữ bộ gõ hoạt động theo cấu hình.

Không cam kết tương thích với mọi game hoặc ứng dụng có cơ chế bảo vệ đầu vào riêng.

# 6. THIẾT KẾ UI/UX

Định hướng:

Windows 11 Fluent Design + Premium Productivity Desktop.

Phong cách:

- Hiện đại.
- Chuyên nghiệp.
- Tối giản.
- Nhẹ nhàng.
- Không lạm dụng gradient.
- Không sử dụng quá nhiều màu.
- Typography rõ ràng.
- Icon đồng nhất.
- Bo góc hợp lý.
- Có Light/Dark Mode.
- Hỗ trợ DPI Scaling.

Màu sắc:

Primary: #2563EB
Background: #F5F7FB
Surface: #FFFFFF
Text: #172033
Secondary: #64748B
Success: #16A34A
Warning: #F59E0B
Error: #DC2626

## Cấu trúc giao diện

### 1. Dashboard

- Trạng thái bộ gõ.
- Nút bật/tắt.
- Chế độ Việt/Anh.
- Phím tắt.
- Hoạt động gần đây.
- Thống kê năng suất.
- Truy cập nhanh các chức năng.

### 2. Smart Text Studio

- Danh sách mẫu.
- Tìm kiếm.
- Nhóm mẫu.
- Tạo mẫu.
- Chỉnh sửa.
- Xem trước.
- Quản lý biến.
- Import/Export.

### 3. Clipboard

- Danh sách nội dung.
- Tìm kiếm.
- Ghim.
- Xóa.
- Chèn lại.
- Pause History.

### 4. App Profiles

- Danh sách ứng dụng.
- Trạng thái.
- Chế độ gõ.
- Cấu hình riêng.
- Danh sách loại trừ.

### 5. Writing Assistant

- Vùng nhập văn bản.
- Công cụ xử lý.
- Kết quả xem trước.
- So sánh trước/sau.
- Chấp nhận hoặc từ chối thay đổi.

### 6. Command Palette

- Giao diện nổi.
- Tìm kiếm lệnh.
- Điều hướng bàn phím.
- Danh sách lệnh gần đây.

### 7. Analytics

- Biểu đồ sử dụng.
- Thống kê tính năng.
- Lịch sử hoạt động tổng hợp.

### 8. Settings

- General.
- Keyboard.
- Smart Text.
- Clipboard.
- App Profiles.
- Privacy.
- Appearance.
- Hotkeys.
- Advanced.

### 9. Diagnostics

- Trạng thái Hook.
- Trạng thái Engine.
- Trạng thái các Services.
- Lỗi.
- Log.
- Sao chép báo cáo.

# 7. KIẾN TRÚC PHẦN MỀM

Phải duy trì kiến trúc phân lớp.

Core:
- Telex Engine.
- Keyboard Service.
- Input State Manager.

Application:
- App Controller.
- Feature Coordinator.
- Lifecycle Manager.

Services:
- Config Service.
- Smart Text Service.
- Clipboard Service.
- App Profile Service.
- Text Processing Service.
- Analytics Service.
- Privacy Service.
- Logging Service.

UI:
- Main Window.
- Dashboard.
- Smart Text Studio.
- Clipboard Manager.
- App Profiles.
- Writing Assistant.
- Command Palette.
- Analytics.
- Settings.
- Diagnostics.
- System Tray.

Data:
- SQLite cho dữ liệu lịch sử và thống kê khi cần.
- JSON cho cấu hình và dữ liệu mẫu có thể export.
- Có migration và backup.
- Không lưu dữ liệu trong thư mục cài đặt nếu không có quyền ghi.

Tất cả module mới phải độc lập, có API nội bộ rõ ràng.

Keyboard Hook không được trực tiếp xử lý giao diện, database hoặc các tác vụ nặng.

# 8. BẢO MẬT VÀ QUYỀN RIÊNG TƯ

Đây là yêu cầu quan trọng nhất.

VietTelex phải theo nguyên tắc Privacy First.

1. Không ghi lại nội dung phím bấm.
2. Không thu thập mật khẩu.
3. Không gửi dữ liệu người dùng ra Internet mặc định.
4. Không tự động tải lên Clipboard.
5. Không lưu văn bản trong log.
6. Không thu thập dữ liệu cá nhân không cần thiết.
7. Cho phép người dùng xóa dữ liệu.
8. Có trang Privacy Dashboard.
9. Có thể sử dụng toàn bộ chức năng Core offline.
10. AI chỉ hoạt động khi người dùng chủ động bật và đồng ý gửi nội dung.

Phải có tài liệu giải thích rõ dữ liệu nào được lưu, lưu ở đâu và cách xóa.

# 9. KIỂM THỬ

Bảo toàn tất cả test cũ.

Tạo test mới cho:

Smart Text:
- Tạo mẫu.
- Sửa mẫu.
- Xóa mẫu.
- Gõ tắt.
- Mẫu nhiều dòng.
- Biến động.
- Import/Export.
- Hoàn tác.

Clipboard:
- Lưu lịch sử.
- Tìm kiếm.
- Ghim.
- Xóa.
- Pause.
- Loại trừ.
- Giới hạn dung lượng.

App Profiles:
- Nhận diện ứng dụng.
- Chuyển profile.
- Loại trừ ứng dụng.
- Khôi phục cấu hình.

Writing Assistant:
- Unicode.
- Chuẩn hóa NFC.
- Chuyển hoa/thường.
- Bỏ dấu.
- Xử lý khoảng trắng.
- Không làm thay đổi dữ liệu khi người dùng từ chối.

Command Palette:
- Mở/đóng.
- Tìm lệnh.
- Chạy lệnh.
- Hủy lệnh.
- Không xung đột hotkey.

Integration:
- Notepad.
- Microsoft Word.
- Excel.
- Chrome.
- Edge.
- VS Code.
- Các ứng dụng chạy quyền Administrator khi có thể kiểm thử.
- System Tray.
- Startup.
- Portable.

Phải kiểm tra:
- Không nhân đôi ký tự.
- Không mất ký tự.
- Không treo bàn phím.
- Không tạo nhiều Hook.
- Không rò rỉ tiến trình.
- Không làm tăng CPU bất thường khi idle.

# 10. HIỆU NĂNG

Mục tiêu:

- Chạy nền nhẹ.
- Không làm giật khi nhập liệu.
- Không khóa UI.
- Không truy vấn database trong Keyboard Hook callback.
- Không chạy AI trong luồng nhập liệu.
- Có lazy loading cho các trang chức năng.
- Giải phóng tài nguyên khi thoát.
- Các dịch vụ mới phải có cơ chế bật/tắt riêng.

Đo hiệu năng baseline trước khi nâng cấp và so sánh sau nâng cấp.

# 11. QUY TRÌNH TRIỂN KHAI

Triển khai theo các mốc độc lập, mỗi mốc phải chạy được và kiểm thử được.

Mốc 1 – Foundation:
- Phân tích repository.
- Backup.
- Test baseline.
- Thiết kế kiến trúc mở rộng.
- Bảo toàn Core.

Mốc 2 – Smart Text Studio:
- Database hoặc JSON.
- Quản lý mẫu.
- Gõ tắt.
- Biến động.
- UI hoàn chỉnh.

Mốc 3 – Clipboard Intelligence:
- Clipboard Service.
- History.
- Search.
- Pin.
- Privacy.
- UI.

Mốc 4 – Smart App Profiles:
- Foreground Application Detection.
- Profile Manager.
- Exclusion.
- UI.

Mốc 5 – Writing Assistant:
- Text Processing.
- Spell Checking.
- Unicode Tools.
- AI Provider Adapter tùy chọn.

Mốc 6 – Command Palette & Productivity:
- Command Registry.
- Floating Palette.
- Analytics.
- Game Mode.
- Focus Mode.

Mốc 7 – Finalization:
- Tích hợp.
- Kiểm thử hồi quy.
- Hiệu năng.
- Bảo mật.
- Build EXE.
- Portable.
- Installer.
- README.

Không chuyển sang mốc tiếp theo khi mốc hiện tại còn lỗi nghiêm trọng.

# 12. BUILD VÀ PHÂN PHỐI

Tiếp tục sử dụng PyInstaller.

Tạo:

- VietTelex.exe.
- VietTelex_Setup.exe.
- Portable Package.
- Build Report.
- Release Notes.

Yêu cầu:

- Không hiện CMD.
- Có icon.
- Có phiên bản.
- Có xử lý lỗi.
- Không cần Python cài sẵn.
- Cấu hình người dùng được giữ lại khi cập nhật.
- Không xóa dữ liệu người dùng khi gỡ cài đặt nếu chưa được cho phép.

Có cơ chế kiểm tra phiên bản mới tùy chọn, không tự động cài đặt nếu chưa có sự đồng ý.

# 13. TIÊU CHUẨN HOÀN THÀNH

VietTelex 2.0 chỉ được coi là hoàn thành khi:

- Tất cả tính năng cũ hoạt động.
- Telex Engine không bị suy giảm.
- Smart Text hoạt động thực tế.
- Clipboard hoạt động thực tế.
- App Profiles hoạt động thực tế.
- Writing Assistant hoạt động thực tế.
- Command Palette hoạt động thực tế.
- Privacy Settings hoạt động thực tế.
- UI hoàn thiện, nhất quán.
- Không còn nút giả.
- Không có lỗi nghiêm trọng.
- Build EXE thành công.
- Chạy thử được trên Windows.
- Có tài liệu sử dụng.

# 14. BÁO CÁO SAU MỖI MỐC

Bắt buộc báo cáo:

1. Chức năng đã hoàn thành.
2. File đã tạo.
3. File đã chỉnh sửa.
4. Chức năng cũ được bảo toàn.
5. Test đã chạy.
6. Kết quả test.
7. Lỗi còn tồn tại.
8. Hướng dẫn chạy thử.
9. Lệnh build.
10. Công việc tiếp theo.

Không được tuyên bố hoàn thành nếu chưa thực sự chạy và kiểm thử.

---

# YÊU CẦU CUỐI CÙNG

Hãy bắt đầu bằng việc kiểm tra toàn bộ source code hiện tại.

Không lập trình ngay khi chưa hiểu kiến trúc.

Sau khi phân tích, đưa ra Implementation Plan có thứ tự ưu tiên và danh sách file cần thay đổi.

Sau đó triển khai lần lượt từng mốc, đảm bảo mỗi mốc đều chạy được.

Ưu tiên hàng đầu:

**Stability > Typing Accuracy > Privacy > Performance > Features > Visual Effects.**

Mục tiêu cuối cùng là một VietTelex 2.0 có chất lượng sản phẩm thương mại, dễ sử dụng, nhẹ, đáng tin cậy và có bản sắc riêng.