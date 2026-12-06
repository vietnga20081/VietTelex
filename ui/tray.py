# -*- coding: utf-8 -*-
"""
System Tray Service cho VietTelex theo Mục 5.3 Master Prompt:
- Menu chuột phải đủ 5 mục: Mở VietTelex, Bật bộ gõ, Tắt bộ gõ, Cài đặt, Thoát.
- Nhấp đúp biểu tượng: Mở Dashboard.
- Đóng cửa sổ bằng nút X: Thu nhỏ xuống System Tray, giữ Listener chạy nền,
  hiển thị thông báo nếu được bật.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from services.config_service import AppConfig
from ui.icon_factory import create_app_icon
from ui.main_window import MainWindow
from viettelex_app import APP_NAME
from viettelex_app.controller import AppController


class SystemTrayService(QObject):
    """Quản lý biểu tượng khay hệ thống, menu ngữ cảnh và thông báo chạy nền."""

    def __init__(
        self,
        controller: AppController,
        main_window: MainWindow,
        on_quit_requested: Callable[[], None],
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.main_window = main_window
        self._on_quit_requested = on_quit_requested

        self._tray = QSystemTrayIcon(self)
        self._menu = QMenu()
        self._build_menu()
        self._tray.setContextMenu(self._menu)

        self._connect_signals()
        self._refresh_tray_appearance()

    @property
    def tray_icon(self) -> QSystemTrayIcon:
        return self._tray

    @property
    def menu(self) -> QMenu:
        return self._menu

    @staticmethod
    def is_system_tray_available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        if self.is_system_tray_available():
            self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def _build_menu(self) -> None:
        self.action_open = QAction(f"Mở {APP_NAME}", self._menu)
        self.action_enable = QAction("Bật bộ gõ", self._menu)
        self.action_disable = QAction("Tắt bộ gõ", self._menu)
        self.action_settings = QAction("Cài đặt", self._menu)
        self.action_quit = QAction("Thoát", self._menu)

        self._menu.addAction(self.action_open)
        self._menu.addSeparator()
        self._menu.addAction(self.action_enable)
        self._menu.addAction(self.action_disable)
        self._menu.addSeparator()
        self._menu.addAction(self.action_settings)
        self._menu.addSeparator()
        self._menu.addAction(self.action_quit)

    def _connect_signals(self) -> None:
        self.action_open.triggered.connect(self.open_dashboard)
        self.action_enable.triggered.connect(lambda: self.controller.set_ime_enabled(True, notify=True))
        self.action_disable.triggered.connect(lambda: self.controller.set_ime_enabled(False, notify=True))
        self.action_settings.triggered.connect(self.open_settings)
        self.action_quit.triggered.connect(self._on_quit_requested)

        self._tray.activated.connect(self._on_tray_activated)
        self.controller.ime_state_changed.connect(lambda _e: self._refresh_tray_appearance())
        self.controller.config_changed.connect(self._on_config_changed)
        self.controller.notification_requested.connect(self._on_notification_requested)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_dashboard()

    def open_dashboard(self) -> None:
        self.main_window.switch_page(MainWindow.PAGE_DASHBOARD)
        self._restore_and_focus_window()

    def open_settings(self) -> None:
        self.main_window.switch_page(MainWindow.PAGE_SETTINGS)
        self._restore_and_focus_window()

    def _restore_and_focus_window(self) -> None:
        if self.main_window.isMinimized():
            self.main_window.setWindowState(
                self.main_window.windowState() & ~Qt.WindowState.WindowMinimized
            )
        self.main_window.show()
        self.main_window.raise_()
        self.main_window.activateWindow()

    def handle_window_close_to_tray(self) -> bool:
        """
        Được gọi từ `MainWindow.closeEvent`.
        Trả về `True` nếu đã thu nhỏ xuống System Tray thành công.
        """
        if not self.is_system_tray_available():
            return False

        if not self._tray.isVisible():
            self._tray.show()

        cfg = self.controller.config
        if cfg.notify_on_minimize:
            self.show_balloon(
                APP_NAME,
                f"{APP_NAME} vẫn đang chạy nền dưới khay hệ thống ({cfg.toggle_hotkey} để bật/tắt).",
            )
        return True

    def _on_config_changed(self, _cfg: AppConfig) -> None:
        self._refresh_tray_appearance()

    def _refresh_tray_appearance(self) -> None:
        cfg = self.controller.config
        enabled = self.controller.ime_enabled

        # Nếu người dùng bật hiển thị trạng thái trong System Tray thì đổi icon xanh/xám
        icon_active = enabled if cfg.show_tray_status else True
        self._tray.setIcon(create_app_icon(active=icon_active))

        state_str = "ĐANG BẬT" if enabled else "ĐANG TẮT"
        if cfg.show_tray_status:
            self._tray.setToolTip(f"{APP_NAME} — {state_str} ({cfg.toggle_hotkey})")
        else:
            self._tray.setToolTip(APP_NAME)

        self.action_enable.setEnabled(not enabled)
        self.action_disable.setEnabled(enabled)

    def _on_notification_requested(self, title: str, message: str) -> None:
        # Khi cửa sổ đang ẩn dưới Tray, hiển thị thông báo nổi của khay hệ thống Windows
        if self.main_window.isHidden() and self._tray.isVisible():
            self.show_balloon(title, message)

    def show_balloon(self, title: str, message: str) -> None:
        if self._tray.isVisible() and self._tray.supportsMessages():
            self._tray.showMessage(
                title,
                message,
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
