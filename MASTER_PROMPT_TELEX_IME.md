# MASTER PROMPT – VIETNAMESE TELEX IME DESKTOP

## 1. VAI TRÒ

Bạn là Senior Python Desktop Engineer, Windows Application Architect và UI/UX Designer.

Nhiệm vụ: Phát triển ứng dụng bộ gõ tiếng Việt Telex trên Windows thành một phần mềm Desktop hoàn chỉnh, có giao diện hiện đại, chạy nền ổn định, dễ sử dụng và có thể đóng gói thành file EXE độc lập.

Nguồn code ban đầu: `app(2).py`.

Tên sản phẩm đề xuất: **VietTelex**.

Nền tảng: Windows 10/11.

## 2. MỤC TIÊU SẢN PHẨM

Xây dựng một bộ gõ tiếng Việt Telex có các đặc điểm:

- Chạy nền, không cần mở cửa sổ CMD.
- Có giao diện Desktop hiện đại.
- Có System Tray.
- Bật/tắt bộ gõ nhanh chóng.
- Có thể cấu hình phím tắt.
- Có trang cài đặt.
- Có trang kiểm tra hoạt động và nhật ký lỗi.
- Khởi động cùng Windows theo lựa chọn người dùng.
- Có khả năng đóng gói thành EXE.
- Không làm ảnh hưởng đến khả năng gõ tiếng Anh hoặc các phím tắt Windows.

Đây là ứng dụng hỗ trợ nhập liệu ở cấp độ người dùng Windows, không được quảng cáo là driver bàn phím hoặc thay thế hoàn toàn Unikey trong mọi môi trường.

## 3. PHÂN TÍCH VÀ BẢO TOÀN CODE GỐC

Trước khi viết code:

1. Đọc toàn bộ `app(2).py`.
2. Tìm và đọc `telex_engine.py`.
3. Kiểm tra toàn bộ thư mục dự án.
4. Xác định các chức năng đã hoạt động.
5. Phân tích cách xử lý keyboard hook, suppress, backspace và Unicode.
6. Xác định các rủi ro gây mất ký tự hoặc treo bàn phím.

### Những chức năng phải bảo toàn

- TelexBuffer.
- Cơ chế feed ký tự.
- Cơ chế backspace.
- Chuyển đổi ký tự Telex sang Unicode.
- Xử lý chữ hoa và chữ thường.
- Xử lý phím ranh giới từ.
- Đồng bộ buffer khi nhấn Backspace.
- Bỏ qua Ctrl, Alt, Windows và các tổ hợp phím hệ thống.
- Cơ chế bật/tắt bộ gõ.
- Cơ chế dừng listener.

Không được thay thế hoặc viết lại thuật toán Telex chỉ vì muốn thay đổi kiến trúc.

Nếu cần sửa engine, phải có kiểm thử chứng minh hành vi mới không làm mất các chức năng cũ.

## 4. CÔNG NGHỆ

Ưu tiên:

- Python 3.13.
- PySide6: Desktop UI.
- pynput: Keyboard hook.
- SQLite hoặc JSON: lưu cấu hình.
- logging: nhật ký hệ thống.
- PyInstaller: đóng gói EXE.

Kiến trúc phải tách biệt:

- UI Layer.
- Application Controller.
- Telex Engine.
- Keyboard Hook Service.
- Configuration Service.
- System Tray Service.
- Logging Service.

Không xử lý keyboard hook trực tiếp trong UI thread.

Sử dụng signal/slot hoặc cơ chế thread-safe phù hợp giữa các thành phần.

Không bắt buộc sử dụng SQLite nếu JSON đáp ứng tốt nhu cầu cấu hình nhỏ.

## 5. THIẾT KẾ GIAO DIỆN

### Phong cách thiết kế

Thiết kế theo phong cách Windows 11 Fluent Design kết hợp SaaS Desktop hiện đại.

Đặc điểm:

- Giao diện tối giản.
- Bo góc vừa phải.
- Khoảng trắng hợp lý.
- Typography rõ ràng.
- Icon đồng nhất.
- Hiệu ứng chuyển động nhẹ.
- Không lạm dụng gradient.
- Không sử dụng quá nhiều màu sắc.
- Hỗ trợ DPI scaling.

Bảng màu đề xuất:

- Primary: #2563EB.
- Background: #F5F7FB.
- Surface: #FFFFFF.
- Text: #172033.
- Secondary Text: #64748B.
- Success: #16A34A.
- Warning: #F59E0B.
- Error: #DC2626.

Có hỗ trợ Dark Mode và Light Mode.

### 5.1. Dashboard

Thiết kế trang tổng quan gồm:

**Header**
- Logo VietTelex.
- Tên ứng dụng.
- Phiên bản.
- Nút thu nhỏ.
- Nút đóng cửa sổ.

**Trạng thái bộ gõ**
- Trạng thái ĐANG BẬT / ĐANG TẮT.
- Nút bật/tắt lớn.
- Indicator màu sắc.
- Phím tắt hiện tại.

**Thẻ thông tin**
- Chế độ nhập liệu: Telex.
- Trạng thái Keyboard Hook.
- Trạng thái chạy nền.
- Trạng thái khởi động Windows.

**Khu vực hướng dẫn**
- Ví dụ: as → á.
- Ví dụ: aw → ă.
- Ví dụ: aa → â.
- Ví dụ: dd → đ.
- Hướng dẫn các phím chuyển dấu.

### 5.2. Cài đặt

Các nhóm cài đặt:

**Cài đặt chung**
- Khởi động cùng Windows.
- Khởi động thu nhỏ xuống System Tray.
- Mở ứng dụng cùng Windows.
- Tự động lưu cấu hình.

**Phím tắt**
- Bật/tắt bộ gõ.
- Thoát ứng dụng.
- Cho phép tùy chỉnh phím nóng.
- Kiểm tra xung đột phím nóng.

Mặc định giữ:
- Ctrl + Shift + V: Bật/tắt.
- Ctrl + Shift + Q: Thoát.

**Giao diện**
- Light Mode.
- Dark Mode.
- System Default.

**Thông báo**
- Thông báo khi bật/tắt bộ gõ.
- Hiển thị trạng thái trong System Tray.
- Tùy chọn bật/tắt thông báo.

### 5.3. System Tray

Khi người dùng đóng cửa sổ bằng nút X:

- Không thoát ứng dụng.
- Thu nhỏ xuống System Tray.
- Listener tiếp tục hoạt động.
- Hiển thị thông báo nếu được bật.

Menu chuột phải:

- Mở VietTelex.
- Bật bộ gõ.
- Tắt bộ gõ.
- Cài đặt.
- Thoát.

Nhấn đúp biểu tượng: Mở Dashboard.

Khi chọn Thoát:
- Dừng keyboard listener.
- Giải phóng tài nguyên.
- Lưu cấu hình.
- Đảm bảo không còn tiến trình hook hoạt động.

### 5.4. Nhật ký và chẩn đoán

Hiển thị:

- Trạng thái listener.
- Thời điểm khởi chạy.
- Phiên bản ứng dụng.
- Phiên bản Python nếu chạy dạng source.
- Lỗi keyboard hook.
- Lỗi cấu hình.
- Lỗi khi gửi Unicode.
- Thời gian chạy ứng dụng.

Có nút:
- Làm mới trạng thái.
- Mở thư mục log.
- Sao chép thông tin chẩn đoán.
- Xóa log cũ theo chính sách lưu trữ.

Không ghi lại nội dung người dùng đang gõ vào log.

## 6. KIẾN TRÚC THƯ MỤC

Tổ chức dự án rõ ràng:

VietTelex/
├── main.py
├── app/
│   ├── __init__.py
│   ├── controller.py
│   └── lifecycle.py
├── core/
│   ├── telex_engine.py
│   └── keyboard_service.py
├── ui/
│   ├── main_window.py
│   ├── dashboard.py
│   ├── settings.py
│   ├── diagnostics.py
│   ├── tray.py
│   └── styles/
├── services/
│   ├── config_service.py
│   ├── logging_service.py
│   └── startup_service.py
├── assets/
│   ├── icons/
│   └── images/
├── config/
├── logs/
├── tests/
├── requirements.txt
├── build.py
└── README.md

Có thể điều chỉnh cấu trúc khi kiểm tra dự án thực tế. Không tạo file trùng lặp hoặc di chuyển code gây mất chức năng.

## 7. YÊU CẦU KỸ THUẬT QUAN TRỌNG

### Keyboard Hook

Đây là thành phần quan trọng nhất.

Phải đảm bảo:

- Listener chỉ được khởi tạo một lần.
- Không tạo nhiều listener khi bật/tắt.
- Không gây deadlock.
- Không để UI thread bị khóa.
- Có xử lý ngoại lệ.
- Có khả năng khởi động lại listener sau lỗi nếu an toàn.
- Có trạng thái phản ánh chính xác tình trạng listener.
- Không chặn các tổ hợp phím hệ thống ngoài phạm vi xử lý.
- Không can thiệp khi bộ gõ đang tắt.

Đặc biệt chú ý cơ chế suppress và gửi lại phím giả lập.

Phải đánh giá nguy cơ sự kiện phím giả lập bị hook lại và tạo vòng lặp xử lý. Sử dụng cơ chế chống tái nhập phù hợp nếu cần.

Không tự ý gửi lại phím gốc khi chưa xác định chính xác trạng thái xử lý, tránh nhân đôi ký tự.

### Quản lý vòng đời

Khi ứng dụng khởi động:

1. Đọc cấu hình.
2. Khởi tạo UI.
3. Khởi tạo System Tray.
4. Khởi chạy Keyboard Service.
5. Cập nhật trạng thái.

Khi ứng dụng đóng:

1. Dừng listener.
2. Chờ thread kết thúc có giới hạn.
3. Giải phóng controller.
4. Lưu cấu hình.
5. Thoát ứng dụng.

Nếu listener không thể dừng an toàn, phải thông báo rõ ràng thay vì giả lập trạng thái đã dừng.

### Cấu hình

Cấu hình được lưu cục bộ trong thư mục người dùng, không ghi vào thư mục cài đặt nếu không có quyền ghi.

Không lưu dữ liệu nhạy cảm.

Khi file cấu hình lỗi:
- Không crash ứng dụng.
- Khôi phục mặc định.
- Ghi log.

### Khởi động cùng Windows

Ưu tiên sử dụng cơ chế Startup của người dùng hiện tại, không yêu cầu quyền Administrator.

Không cài Windows Service.

Không tự ý chỉnh sửa Registry ngoài phạm vi chức năng được người dùng cho phép.

## 8. KIỂM THỬ

Tạo bộ kiểm thử cho:

### Telex Engine

- Gõ nguyên âm.
- Chuyển dấu.
- Chuyển kiểu chữ.
- Chữ hoa.
- Chữ thường.
- Phụ âm đ.
- Xóa ký tự.
- Nhấn Backspace.
- Nhấn Space.
- Nhấn Enter.
- Chuyển từ.
- Ký tự số.
- Dấu câu.

### Keyboard Service

- Bật bộ gõ.
- Tắt bộ gõ.
- Toggle bằng phím tắt.
- Thoát bằng phím tắt.
- Ctrl+C.
- Ctrl+V.
- Alt+Tab.
- Windows key.
- Listener bị lỗi.
- Listener dừng.
- Khởi động lại listener.

### UI

- Mở Dashboard.
- Chuyển trang.
- Lưu cài đặt.
- Đổi theme.
- Thu nhỏ xuống Tray.
- Mở lại từ Tray.
- Thoát hoàn toàn.

### Kiểm thử thực tế

Phải thử trong:

- Notepad.
- Microsoft Word.
- Trình duyệt.
- VS Code.
- Các ứng dụng nhập liệu phổ biến.

Đặc biệt kiểm tra ứng dụng có quyền cao hơn và các môi trường không tương thích.

## 9. ĐÓNG GÓI

Sử dụng PyInstaller.

Yêu cầu:

- Có icon ứng dụng.
- Không hiển thị CMD.
- Có thể chạy portable.
- Không yêu cầu Python cài sẵn.
- Có thư mục log và cấu hình riêng.
- Có xử lý lỗi khi thiếu tài nguyên.
- Có hướng dẫn build.

Tạo:

- VietTelex.exe.
- Thư mục build.
- File README hướng dẫn.
- File requirements.txt.

Ưu tiên bản EXE one-folder để dễ chẩn đoán trước, sau đó mới tối ưu one-file nếu cần.

Kiểm thử trên máy Windows không có Python trước khi xác nhận bản phân phối hoạt động.

## 10. QUY TRÌNH TRIỂN KHAI

Không cần chia dự án thành nhiều Phase tài liệu độc lập. Tuy nhiên, phải triển khai theo các mốc có thể chạy và kiểm thử riêng.

**Mốc 1 – Phân tích và bảo toàn Engine**
- Đọc source.
- Kiểm tra engine.
- Tạo test.
- Xác nhận Telex hoạt động.

**Mốc 2 – Desktop UI**
- Xây dựng Dashboard.
- Settings.
- Diagnostics.
- Theme.

**Mốc 3 – Background Service**
- Tích hợp Keyboard Hook.
- System Tray.
- Hotkey.
- Lifecycle.
- Chạy nền.

**Mốc 4 – Hoàn thiện**
- Khởi động cùng Windows.
- Logging.
- Xử lý ngoại lệ.
- Kiểm thử.
- Đóng gói EXE.

Sau mỗi mốc:
- Chạy ứng dụng.
- Kiểm thử chức năng.
- Sửa lỗi.
- Cập nhật README.
- Không để lại code giả hoặc nút bấm không hoạt động.

## 11. QUY TẮC LÀM VIỆC VỚI ANTIGRAVITY

1. Trước khi sửa code, phải phân tích dự án hiện tại.
2. Không xóa chức năng cũ khi chưa xác định tác động.
3. Không thay thế Telex Engine bằng logic mới không được kiểm chứng.
4. Không tự ý đổi công nghệ nếu chưa có lý do kỹ thuật.
5. Không tạo giao diện chỉ để minh họa.
6. Mọi nút bấm phải có chức năng thật.
7. Mọi cài đặt phải lưu và khôi phục được.
8. Không tạo nhiều tiến trình listener.
9. Không yêu cầu quyền Administrator mặc định.
10. Không cài dịch vụ hệ thống.
11. Không sử dụng đường dẫn cố định phụ thuộc máy phát triển.
12. Không làm mất khả năng chạy ứng dụng gốc trong quá trình nâng cấp.

Nếu thiếu file hoặc dependency, hãy xác định rõ trước khi triển khai, không tự tạo phiên bản thay thế rồi giả định đó là engine gốc.

## 12. TIÊU CHUẨN HOÀN THÀNH

Chỉ được xác nhận hoàn thành khi:

- Telex Engine hoạt động chính xác.
- Dashboard hoạt động.
- Settings lưu được.
- System Tray hoạt động.
- Có thể bật/tắt bằng phím tắt.
- Có thể chạy nền không CMD.
- Đóng ứng dụng không để lại keyboard hook.
- Không bị treo khi chạy lâu.
- Không ghi lại nội dung người dùng nhập.
- Có bộ kiểm thử.
- Đóng gói EXE thành công.
- Có hướng dẫn cài đặt và sử dụng.

**MỤC TIÊU CUỐI CÙNG:**

Tạo ra một bộ gõ tiếng Việt Telex Desktop nhỏ gọn, đẹp, ổn định, dễ sử dụng, có trải nghiệm như một phần mềm Windows thương mại, nhưng vẫn bảo toàn thuật toán và chức năng của ứng dụng gốc.