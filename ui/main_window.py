# -*- coding: utf-8 -*-
"""
Cửa sổ chính (MainWindow) của ứng dụng Desktop VietTelex.

Thiết kế theo Windows 11 Fluent Design kết hợp SaaS Desktop hiện đại:
- Header chuẩn Mục 5.1: Logo VietTelex, Tên ứng dụng, Phiên bản, Nút thu nhỏ, Nút đóng.
- Thanh điều hướng trái (Navigation Rail) chuyển mượt giữa Tổng quan, Cài đặt, Chẩn đoán.
- Banner thông báo nổi (Toast) nhẹ nhàng ngay trong cửa sổ.
- Sẵn sàng cơ chế ẩn xuống System Tray khi tích hợp Tray ở Mốc 3.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QMouseEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ui.dashboard import DashboardPage
from ui.diagnostics import DiagnosticsPage
from ui.icon_factory import create_app_icon, create_app_logo_pixmap, create_nav_icon
from ui.settings import SettingsPage
from ui.styles.theme_manager import ThemeManager
from viettelex_app import APP_NAME, APP_VERSION
from viettelex_app.controller import AppController


class _DraggableHeader(QFrame):
    """Thanh Header tùy chỉnh cho phép kéo di chuyển cửa sổ mượt mà trên Windows."""

    def __init__(self, host_window: QMainWindow, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._host = host_window
        self._drag_offset: Optional[QPoint] = None
        self.setObjectName("AppHeader")
        self.setFixedHeight(44)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win_handle = self._host.windowHandle()
            if win_handle is not None and hasattr(win_handle, "startSystemMove"):
                win_handle.startSystemMove()
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._host.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class MainWindow(QMainWindow):
    """Cửa sổ chính quản lý điều hướng và vòng đời giao diện VietTelex."""

    PAGE_DASHBOARD = 0
    PAGE_SETTINGS = 1
    PAGE_DIAGNOSTICS = 2

    def __init__(
        self,
        controller: AppController,
        theme_manager: ThemeManager,
        on_close_to_tray: Optional[Callable[[], bool]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.theme_manager = theme_manager
        self._on_close_to_tray = on_close_to_tray
        self._force_quit = False

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setWindowIcon(create_app_icon(active=self.controller.ime_enabled))
        self.setMinimumSize(600, 420)
        self.resize(660, 460)

        self._build_ui()
        self._center_on_screen()
        self._connect_signals()
        self._refresh_nav_icons()

    def _center_on_screen(self) -> None:
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            frame = self.frameGeometry()
            frame.moveCenter(avail.center())
            self.move(frame.topLeft())

    def set_close_to_tray_handler(self, handler: Optional[Callable[[], bool]]) -> None:
        """Gắn hàm xử lý thu nhỏ xuống System Tray (dùng ở Mốc 3)."""
        self._on_close_to_tray = handler

    def request_force_quit(self) -> None:
        """Đánh dấu thoát hoàn toàn ứng dụng thay vì ẩn xuống Tray."""
        self._force_quit = True
        self.close()

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("RootContainer")
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # --- 1. Thanh Header chuẩn Mục 5.1 (thu gọn) ---
        self.header = _DraggableHeader(self, root)
        h_lay = QHBoxLayout(self.header)
        h_lay.setContentsMargins(14, 0, 10, 0)
        h_lay.setSpacing(8)

        self.logo_label = QLabel()
        self.logo_label.setPixmap(create_app_logo_pixmap(24, active=self.controller.ime_enabled))

        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("HeaderTitle")

        self.version_badge = QLabel(f"v{APP_VERSION}")
        self.version_badge.setObjectName("VersionBadge")

        self.toast_banner = QLabel("")
        self.toast_banner.setVisible(False)
        self.toast_banner.setMaximumWidth(280)
        self.toast_banner.setStyleSheet(
            "background-color: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; "
            "border-radius: 6px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )

        self.btn_minimize = QPushButton()
        self.btn_minimize.setObjectName("WinCtrlBtn")
        self.btn_minimize.setToolTip("Thu nhỏ cửa sổ")
        self.btn_minimize.setFixedSize(28, 28)
        self.btn_minimize.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("WinCloseBtn")
        self.btn_close.setToolTip("Đóng cửa sổ")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)

        h_lay.addWidget(self.logo_label, 0, Qt.AlignmentFlag.AlignVCenter)
        h_lay.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        h_lay.addWidget(self.version_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        h_lay.addStretch(1)
        h_lay.addWidget(self.toast_banner, 0, Qt.AlignmentFlag.AlignVCenter)
        h_lay.addSpacing(8)
        h_lay.addWidget(self.btn_minimize, 0, Qt.AlignmentFlag.AlignVCenter)
        h_lay.addWidget(self.btn_close, 0, Qt.AlignmentFlag.AlignVCenter)

        root_lay.addWidget(self.header)

        # --- 2. Thân cửa sổ: SideNav + Stacked Pages ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.side_nav = QFrame()
        self.side_nav.setObjectName("SideNav")
        self.side_nav.setFixedWidth(156)
        nav_lay = QVBoxLayout(self.side_nav)
        nav_lay.setContentsMargins(8, 12, 8, 12)
        nav_lay.setSpacing(4)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        self.btn_nav_dashboard = self._make_nav_button("Tổng quan", self.PAGE_DASHBOARD)
        self.btn_nav_settings = self._make_nav_button("Cài đặt", self.PAGE_SETTINGS)
        self.btn_nav_diagnostics = self._make_nav_button("Chẩn đoán", self.PAGE_DIAGNOSTICS)
        self.btn_nav_dashboard.setChecked(True)

        nav_lay.addWidget(self.btn_nav_dashboard)
        nav_lay.addWidget(self.btn_nav_settings)
        nav_lay.addWidget(self.btn_nav_diagnostics)
        nav_lay.addStretch(1)

        self.sidebar_footer = QLabel(f"Kiểu gõ: Telex\nBật/Tắt: {self.controller.config.toggle_hotkey}")
        self.sidebar_footer.setProperty("muted", True)
        self.sidebar_footer.setWordWrap(True)
        nav_lay.addWidget(self.sidebar_footer)

        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage(self.controller, self)
        self.settings_page = SettingsPage(self.controller, self)
        self.diagnostics_page = DiagnosticsPage(self.controller, self)

        self.stack.addWidget(self.dashboard_page)
        self.stack.addWidget(self.settings_page)
        self.stack.addWidget(self.diagnostics_page)

        body.addWidget(self.side_nav)
        body.addWidget(self.stack, 1)
        root_lay.addLayout(body, 1)

        self.setCentralWidget(root)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.toast_banner.setVisible(False))

    def _make_nav_button(self, text: str, page_index: int) -> QPushButton:
        btn = QPushButton(f"  {text}")
        btn.setProperty("navItem", True)
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setIconSize(QSize(18, 18))
        self.nav_group.addButton(btn, page_index)
        return btn

    def _connect_signals(self) -> None:
        self.nav_group.idClicked.connect(self.switch_page)
        self.btn_minimize.clicked.connect(self.showMinimized)
        self.btn_close.clicked.connect(self.close)

        self.controller.ime_state_changed.connect(self._on_ime_state_changed)
        self.controller.config_changed.connect(self._on_config_changed)
        self.controller.theme_changed.connect(self._on_theme_requested)
        self.controller.notification_requested.connect(self.show_inline_toast)
        self.theme_manager.effective_theme_changed.connect(lambda _t: self._refresh_nav_icons())

    def switch_page(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            btn = self.nav_group.button(index)
            if btn is not None and not btn.isChecked():
                btn.setChecked(True)
            self._refresh_nav_icons()
            if index == self.PAGE_DIAGNOSTICS:
                self.controller.refresh_diagnostics()

    def _refresh_nav_icons(self) -> None:
        is_dark = self.theme_manager.is_dark
        normal_col = "#94A3B8" if is_dark else "#64748B"
        active_col = "#93C5FD" if is_dark else "#2563EB"
        win_col = "#E2E8F0" if is_dark else "#172033"

        cur = self.stack.currentIndex()
        self.btn_nav_dashboard.setIcon(
            create_nav_icon("dashboard", active_col if cur == self.PAGE_DASHBOARD else normal_col)
        )
        self.btn_nav_settings.setIcon(
            create_nav_icon("settings", active_col if cur == self.PAGE_SETTINGS else normal_col)
        )
        self.btn_nav_diagnostics.setIcon(
            create_nav_icon("diagnostics", active_col if cur == self.PAGE_DIAGNOSTICS else normal_col)
        )
        self.btn_minimize.setIcon(create_nav_icon("minimize", win_col, size=16))
        self.btn_close.setIcon(create_nav_icon("close", win_col, size=16))

        if is_dark:
            self.toast_banner.setStyleSheet(
                "background-color: #1E3A8A; color: #DBEAFE; border: 1px solid #2563EB; "
                "border-radius: 7px; padding: 4px 12px; font-size: 12px; font-weight: 600;"
            )
        else:
            self.toast_banner.setStyleSheet(
                "background-color: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; "
                "border-radius: 7px; padding: 4px 12px; font-size: 12px; font-weight: 600;"
            )

    def _on_ime_state_changed(self, enabled: bool) -> None:
        self.logo_label.setPixmap(create_app_logo_pixmap(24, active=enabled))
        self.setWindowIcon(create_app_icon(active=enabled))

    def _on_config_changed(self, cfg) -> None:
        self.sidebar_footer.setText(f"Kiểu gõ: {cfg.input_mode}\nBật/Tắt: {cfg.toggle_hotkey}")

    def _on_theme_requested(self, mode: str) -> None:
        self.theme_manager.apply_theme(mode)

    def show_inline_toast(self, title: str, message: str) -> None:
        self.toast_banner.setText(f"{title}: {message}")
        self.toast_banner.setVisible(True)
        self._toast_timer.start(3500)

    def closeEvent(self, event: QCloseEvent) -> None:
        # Nếu đã tích hợp System Tray (Mốc 3) và người dùng bật thu nhỏ xuống Tray:
        if (
            not self._force_quit
            and self._on_close_to_tray is not None
            and self.controller.config.minimize_to_tray_on_close
        ):
            if self._on_close_to_tray():
                event.ignore()
                self.hide()
                return

        self.controller.shutdown()
        event.accept()
