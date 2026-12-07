# -*- coding: utf-8 -*-
"""
Quản lý Vòng đời Ứng dụng & Khóa Đơn Tiến trình (Single-Instance) cho VietTelex.

Tuân thủ Mục 7 & Mục 11 Master Prompt:
- Đảm bảo không bao giờ chạy 2 tiến trình VietTelex tạo 2 keyboard hook trùng nhau.
- Nếu mở lại ứng dụng khi đang ẩn dưới System Tray, tự động đánh thức cửa sổ hiện có.
- Điều phối trình tự Khởi động (Config -> UI -> Tray -> KeyboardService -> Status)
  và trình tự Thoát sạch (Stop Listener -> Join có giới hạn -> Lưu Config -> Giải phóng Tray -> Quit).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from viettelex_app.feature_coordinator import FeatureCoordinator

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from core.keyboard_service import KeyboardService
from services.logging_service import LoggingService
from ui.main_window import MainWindow
from ui.tray import SystemTrayService
from viettelex_app import APP_NAME
from viettelex_app.controller import AppController

DEFAULT_IPC_NAME = "VietTelex_SingleInstance_IPC_v1"


class SingleInstanceGuard(QObject):
    """Đảm bảo chỉ một tiến trình VietTelex hoạt động trên phiên người dùng hiện tại."""

    activate_requested = Signal()

    def __init__(self, server_name: str = DEFAULT_IPC_NAME, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.server_name = server_name
        self._server: Optional[QLocalServer] = None

    def try_acquire_or_notify_existing(self) -> bool:
        """
        Trả về `True` nếu đây là tiến trình đầu tiên (đã chiếm khóa thành công).
        Trả về `False` nếu đã có tiến trình VietTelex đang chạy (đã gửi tín hiệu mở cửa sổ).
        """
        probe = QLocalSocket()
        probe.connectToServer(self.server_name)
        if probe.waitForConnected(250):
            probe.write(b"ACTIVATE")
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            return False

        # Dọn socket mồ côi (nếu tiến trình cũ từng bị tắt cưỡng bức) rồi lắng nghe
        QLocalServer.removeServer(self.server_name)
        server = QLocalServer(self)
        if not server.listen(self.server_name):
            return False

        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        while self._server is not None and self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                break
            if conn.bytesAvailable() == 0:
                conn.waitForReadyRead(200)
            payload = bytes(conn.readAll()).decode("utf-8", errors="ignore")
            conn.disconnectFromServer()
            if "ACTIVATE" in payload or payload == "":
                self.activate_requested.emit()

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            QLocalServer.removeServer(self.server_name)
            self._server = None


class _CrossThreadBridge(QObject):
    """Cầu nối chuyển callback từ luồng Keyboard Hook về đúng luồng chính Qt (QueuedConnection)."""

    toggle_signal = Signal()
    quit_signal = Signal()
    status_signal = Signal()


class LifecycleManager(QObject):
    """Điều phối toàn bộ vòng đời khởi chạy nền và thoát sạch của VietTelex."""

    def __init__(
        self,
        app: QApplication,
        controller: AppController,
        main_window: MainWindow,
        logging_service: LoggingService,
        instance_guard: Optional[SingleInstanceGuard] = None,
        feature_coordinator: Optional["FeatureCoordinator"] = None,
        keyboard_service_factory: Optional[Callable[..., KeyboardService]] = None,
        enable_keyboard_hook: bool = True,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.app = app
        self.controller = controller
        self.main_window = main_window
        self.logging_service = logging_service
        self.instance_guard = instance_guard
        self.feature_coordinator = feature_coordinator
        self._enable_keyboard_hook = enable_keyboard_hook
        self._shutting_down = False

        self._bridge = _CrossThreadBridge(self)
        self._bridge.toggle_signal.connect(
            lambda: self.controller.toggle_ime(notify=True),
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.quit_signal.connect(
            self.shutdown_and_quit,
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.status_signal.connect(
            self.controller.refresh_diagnostics,
            Qt.ConnectionType.QueuedConnection,
        )

        factory = keyboard_service_factory or KeyboardService
        cfg = self.controller.config
        kb_kwargs = dict(
            logging_service=self.logging_service,
            toggle_hotkey=cfg.toggle_hotkey,
            quit_hotkey=cfg.quit_hotkey,
            enabled=self.controller.ime_enabled,
            on_toggle_requested=self._bridge.toggle_signal.emit,
            on_quit_requested=self._bridge.quit_signal.emit,
            on_status_changed=self._bridge.status_signal.emit,
        )
        if self.feature_coordinator is not None and keyboard_service_factory is None:
            kb_kwargs["input_state_manager"] = self.feature_coordinator.input_state
            kb_kwargs["on_word_boundary_committed"] = self.feature_coordinator.on_hook_word_boundary
            kb_kwargs["on_instant_token_updated"] = self.feature_coordinator.on_hook_instant_token
            kb_kwargs["on_ime_transform"] = self.feature_coordinator.on_hook_ime_transform

        self.keyboard_service: KeyboardService = factory(**kb_kwargs)
        if self.feature_coordinator is not None:
            self.feature_coordinator.bind_keyboard_service(self.keyboard_service)

        self.tray_service = SystemTrayService(
            controller=self.controller,
            main_window=self.main_window,
            on_quit_requested=self.shutdown_and_quit,
            parent=self,
        )

        self.controller.attach_keyboard_service(self.keyboard_service)
        self.controller.config_changed.connect(self._on_config_changed)
        self.main_window.set_close_to_tray_handler(self.tray_service.handle_window_close_to_tray)

        if self.instance_guard is not None:
            self.instance_guard.activate_requested.connect(self.tray_service.open_dashboard)

    def start_services(self, start_minimized: bool = False) -> None:
        """
        Thực thi trình tự khởi động chuẩn Mục 7:
        1. Cấu hình (đã nạp trong Controller)
        2. UI & System Tray
        3. Keyboard Service
        4. Cập nhật trạng thái
        """
        # Để ứng dụng vẫn sống dưới System Tray khi cửa sổ chính ẩn
        if self.tray_service.is_system_tray_available():
            self.app.setQuitOnLastWindowClosed(False)
            self.tray_service.show()

        if self._enable_keyboard_hook:
            self.keyboard_service.start()

        self.controller.refresh_diagnostics()

        if start_minimized and self.tray_service.is_system_tray_available():
            self.main_window.hide()
        elif start_minimized:
            self.main_window.showMinimized()
        else:
            self.main_window.show()

    def _on_config_changed(self, cfg) -> None:
        self.keyboard_service.update_hotkeys(cfg.toggle_hotkey, cfg.quit_hotkey)

    def shutdown_and_quit(self) -> bool:
        """
        Thực thi trình tự đóng ứng dụng chuẩn Mục 7:
        1. Dừng listener
        2. Chờ thread kết thúc có giới hạn (báo rõ nếu không dừng được)
        3. Giải phóng controller & tray
        4. Lưu cấu hình
        5. Thoát ứng dụng
        """
        if self._shutting_down:
            return True
        self._shutting_down = True

        stopped_cleanly = self.keyboard_service.stop(timeout=2.0)
        if not stopped_cleanly:
            warn_msg = (
                "Không thể xác nhận Keyboard Listener đã dừng trong thời gian giới hạn (2.0s). "
                "Vui lòng kiểm tra Nhật ký & Task Manager nếu cần."
            )
            self.logging_service.record_hook_error(warn_msg)
            if self.main_window.isVisible():
                QMessageBox.warning(self.main_window, f"Cảnh báo {APP_NAME}", warn_msg)

        self.tray_service.hide()
        if self.instance_guard is not None:
            self.instance_guard.release()

        self.main_window.set_close_to_tray_handler(None)
        self.main_window.request_force_quit()
        if self.feature_coordinator is not None:
            self.feature_coordinator.shutdown()
        self.controller.shutdown()
        self.app.quit()
        return stopped_cleanly
