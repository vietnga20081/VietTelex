# -*- coding: utf-8 -*-
"""
Trang Nhật ký & Chẩn đoán (Diagnostics) theo Mục 5.4 Master Prompt:
- Hiển thị trạng thái listener, thời điểm khởi chạy, thời gian chạy, phiên bản ứng dụng & Python.
- Hiển thị bộ đếm lỗi keyboard hook, lỗi cấu hình, lỗi gửi Unicode.
- Khung xem nhật ký hệ thống (tuyệt đối không chứa nội dung gõ của người dùng).
- 4 Nút chức năng thật: Làm mới trạng thái, Mở thư mục log, Sao chép chẩn đoán, Xóa log cũ.
"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from viettelex_app.controller import AppController, DiagnosticsSnapshot


class _MetricBox(QFrame):
    def __init__(self, label: str, initial: str = "-", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setProperty("card", True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)

        self.lbl_title = QLabel(label)
        self.lbl_title.setProperty("cardTitle", True)
        self.lbl_value = QLabel(initial)
        self.lbl_value.setProperty("cardValue", True)
        self.lbl_value.setWordWrap(True)

        lay.addWidget(self.lbl_title)
        lay.addWidget(self.lbl_value)

    def set_value(self, text: str, color_hex: Optional[str] = None) -> None:
        self.lbl_value.setText(text)
        if color_hex:
            self.lbl_value.setStyleSheet(f"color: {color_hex}; font-weight: 700; font-size: 14px;")
        else:
            self.lbl_value.setStyleSheet("")


class DiagnosticsPage(QWidget):
    """Trang theo dõi sức khỏe hệ thống và nhật ký kỹ thuật của VietTelex."""

    def __init__(self, controller: AppController, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.controller = controller
        self._last_log_snapshot: List[str] = []
        self._build_ui()
        self._connect_signals()
        self.update_view(self.controller.get_diagnostics_snapshot())

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        # --- Tiêu đề + Thanh nút công cụ 2 dòng gọn gàng không tràn ngang ---
        title = QLabel("Chẩn đoán & Nhật ký hệ thống")
        title.setProperty("sectionTitle", True)
        layout.addWidget(title)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.btn_refresh = QPushButton("Làm mới")
        self.btn_refresh.setObjectName("SecondaryButton")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_restart_listener = QPushButton("Khởi động lại Hook")
        self.btn_restart_listener.setObjectName("SecondaryButton")
        self.btn_restart_listener.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_open_folder = QPushButton("Thư mục log")
        self.btn_open_folder.setObjectName("SecondaryButton")
        self.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_copy_diag = QPushButton("Sao chép")
        self.btn_copy_diag.setObjectName("PrimaryButton")
        self.btn_copy_diag.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_clear_logs = QPushButton("Xóa log")
        self.btn_clear_logs.setObjectName("DangerOutlineButton")
        self.btn_clear_logs.setCursor(Qt.CursorShape.PointingHandCursor)

        top_bar.addWidget(self.btn_refresh, 0)
        top_bar.addWidget(self.btn_restart_listener, 0)
        top_bar.addWidget(self.btn_open_folder, 0)
        top_bar.addWidget(self.btn_copy_diag, 0)
        top_bar.addWidget(self.btn_clear_logs, 0)
        top_bar.addStretch(1)
        layout.addLayout(top_bar)

        # --- Lưới thông tin hệ thống ---
        info_grid = QGridLayout()
        info_grid.setHorizontalSpacing(8)
        info_grid.setVerticalSpacing(6)

        self.box_listener = _MetricBox("Trạng thái Listener")
        self.box_engine = _MetricBox("Trạng thái Telex Engine")
        self.box_started = _MetricBox("Thời điểm khởi chạy")
        self.box_uptime = _MetricBox("Thời gian chạy ứng dụng")
        self.box_version = _MetricBox("Phiên bản ứng dụng")
        self.box_python = _MetricBox("Môi trường thực thi")

        info_grid.addWidget(self.box_listener, 0, 0)
        info_grid.addWidget(self.box_engine, 0, 1)
        info_grid.addWidget(self.box_started, 0, 2)
        info_grid.addWidget(self.box_uptime, 1, 0)
        info_grid.addWidget(self.box_version, 1, 1)
        info_grid.addWidget(self.box_python, 1, 2)
        layout.addLayout(info_grid)

        # --- Lưới bộ đếm lỗi ---
        err_grid = QGridLayout()
        err_grid.setHorizontalSpacing(8)

        self.box_err_hook = _MetricBox("Lỗi Keyboard Hook", "0")
        self.box_err_config = _MetricBox("Lỗi Cấu hình", "0")
        self.box_err_unicode = _MetricBox("Lỗi khi gửi Unicode", "0")

        err_grid.addWidget(self.box_err_hook, 0, 0)
        err_grid.addWidget(self.box_err_config, 0, 1)
        err_grid.addWidget(self.box_err_unicode, 0, 2)
        layout.addLayout(err_grid)

        # --- Khung xem Nhật ký ---
        log_card = QFrame()
        log_card.setProperty("card", True)
        log_lay = QVBoxLayout(log_card)
        log_lay.setContentsMargins(12, 8, 12, 10)
        log_lay.setSpacing(6)

        log_header_row = QHBoxLayout()
        log_lbl = QLabel("Nhật ký hoạt động gần đây")
        log_lbl.setProperty("cardValue", True)
        self.lbl_services_state = QLabel("")
        self.lbl_services_state.setProperty("muted", True)
        log_header_row.addWidget(log_lbl, 0)
        log_header_row.addStretch(1)
        log_header_row.addWidget(self.lbl_services_state, 0)

        self.log_viewer = QPlainTextEdit()
        self.log_viewer.setObjectName("LogViewer")
        self.log_viewer.setReadOnly(True)
        self.log_viewer.setPlaceholderText("Chưa có bản ghi nhật ký nào...")

        log_lay.addLayout(log_header_row)
        log_lay.addWidget(self.log_viewer, 1)
        layout.addWidget(log_card, 1)

    def _connect_signals(self) -> None:
        self.btn_refresh.clicked.connect(self._on_refresh_clicked)
        self.btn_restart_listener.clicked.connect(self._on_restart_listener)
        self.btn_open_folder.clicked.connect(self._on_open_log_dir)
        self.btn_copy_diag.clicked.connect(self._on_copy_diagnostics)
        self.btn_clear_logs.clicked.connect(self._on_clear_logs)
        self.controller.diagnostics_updated.connect(self.update_view)

    def update_view(self, snap: DiagnosticsSnapshot) -> None:
        listener_color = "#16A34A" if snap.listener_running else ("#F59E0B" if not snap.engine_ready else None)
        self.box_listener.set_value(snap.listener_status, listener_color)

        engine_color = "#16A34A" if snap.engine_ready else "#F59E0B"
        self.box_engine.set_value(snap.engine_status, engine_color)

        self.box_started.set_value(snap.started_at)
        self.box_uptime.set_value(snap.uptime_text)
        self.box_version.set_value(f"{snap.app_name} v{snap.app_version}")
        self.box_python.set_value(snap.python_version)
        if snap.services_summary:
            self.lbl_services_state.setText(snap.services_summary)

        self.box_err_hook.set_value(
            str(snap.counters.hook_errors),
            "#DC2626" if snap.counters.hook_errors > 0 else "#16A34A",
        )
        self.box_err_config.set_value(
            str(snap.counters.config_errors),
            "#F59E0B" if snap.counters.config_errors > 0 else "#16A34A",
        )
        self.box_err_unicode.set_value(
            str(snap.counters.unicode_errors),
            "#DC2626" if snap.counters.unicode_errors > 0 else "#16A34A",
        )

        if snap.recent_logs != self._last_log_snapshot:
            self._last_log_snapshot = list(snap.recent_logs)
            self.log_viewer.setPlainText("\n".join(self._last_log_snapshot))
            scrollbar = self.log_viewer.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def _on_refresh_clicked(self) -> None:
        self.controller.refresh_diagnostics()
        self.controller.notification_requested.emit(
            "Đã làm mới",
            "Trạng thái hệ thống và nhật ký đã được cập nhật.",
        )

    def _on_restart_listener(self) -> None:
        ok, msg = self.controller.restart_keyboard_service()
        self.controller.notification_requested.emit(
            "Keyboard Listener" if ok else "Lỗi Listener",
            msg,
        )

    def _on_open_log_dir(self) -> None:
        ok, detail = self.controller.open_log_directory()
        if not ok:
            self.controller.notification_requested.emit("Không thể mở thư mục", detail)

    def _on_copy_diagnostics(self) -> None:
        report = self.controller.format_diagnostic_report()
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(report)
        self.controller.notification_requested.emit(
            "Đã sao chép chẩn đoán",
            "Thông tin chẩn đoán đã được chép vào Clipboard.",
        )

    def _on_clear_logs(self) -> None:
        removed = self.controller.clear_old_logs()
        self.controller.notification_requested.emit(
            "Dọn dẹp nhật ký",
            f"Đã dọn dẹp {removed} tệp/mục nhật ký cũ.",
        )
