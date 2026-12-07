# -*- coding: utf-8 -*-
"""
Giao diện Typing Intelligence / Analytics (Mốc 6 - Module F):
- Hiển thị tổng hợp thời gian hoạt động, số lần bỏ dấu Telex, gõ tắt Smart Text,
  dán Clipboard, thao tác biên tập văn bản và thời gian tiết kiệm ước tính.
- Bộ lọc khung thời gian: Hôm nay (1 ngày), 7 ngày qua (Tuần), 30 ngày qua (Tháng).
- Biểu đồ cột hoạt động 7 ngày vẽ mượt bằng QPainter (hỗ trợ cả Light & Dark Mode).
- Cho phép tắt thống kê hoặc xóa sạch dữ liệu ngay lập tức.
"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from services.analytics_service import AnalyticsService, DailyMetricPoint
from ui.widgets import FluentToggleSwitch
from viettelex_app.controller import AppController, format_duration


class _DailyBarChartWidget(QWidget):
    """Biểu đồ cột trực quan hiển thị tổng số thao tác hỗ trợ trong 7 ngày gần nhất."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._points: List[DailyMetricPoint] = []
        self.setMinimumHeight(130)

    def set_points(self, points: List[DailyMetricPoint]) -> None:
        self._points = list(points)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        is_dark = self.palette().window().color().lightness() < 128
        bar_col = QColor("#3B82F6" if is_dark else "#2563EB")
        empty_col = QColor("#334155" if is_dark else "#E2E8F0")
        text_col = QColor("#94A3B8" if is_dark else "#64748B")
        val_col = QColor("#F8FAFC" if is_dark else "#172033")

        if not self._points:
            painter.setPen(text_col)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu thống kê")
            painter.end()
            return

        n = len(self._points)
        max_val = max([p.total_actions for p in self._points] + [1])

        top_pad = 22.0
        bot_pad = 24.0
        usable_h = max(20.0, h - top_pad - bot_pad)
        slot_w = w / max(1, n)
        bar_w = min(38.0, slot_w * 0.52)

        label_font = QFont("Segoe UI", 8)
        val_font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)

        for idx, pt in enumerate(self._points):
            cx = slot_w * idx + slot_w / 2.0
            x = cx - bar_w / 2.0

            if pt.total_actions > 0:
                bh = max(6.0, (pt.total_actions / max_val) * usable_h)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bar_col)
                painter.drawRoundedRect(QRectF(x, top_pad + usable_h - bh, bar_w, bh), 4.0, 4.0)

                painter.setFont(val_font)
                painter.setPen(val_col)
                painter.drawText(
                    QRectF(cx - slot_w / 2.0, top_pad + usable_h - bh - 16.0, slot_w, 15.0),
                    Qt.AlignmentFlag.AlignCenter,
                    str(pt.total_actions),
                )
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(empty_col)
                painter.drawRoundedRect(QRectF(x, top_pad + usable_h - 4.0, bar_w, 4.0), 2.0, 2.0)

            short_day = pt.metric_date[-5:].replace("-", "/")
            painter.setFont(label_font)
            painter.setPen(text_col)
            painter.drawText(
                QRectF(cx - slot_w / 2.0, h - bot_pad + 4.0, slot_w, 18.0),
                Qt.AlignmentFlag.AlignCenter,
                short_day,
            )

        painter.end()


class _StatBox(QFrame):
    def __init__(self, title: str, initial: str = "0", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setProperty("card", True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)

        self.lbl_title = QLabel(title)
        self.lbl_title.setProperty("cardTitle", True)
        self.lbl_val = QLabel(initial)
        self.lbl_val.setProperty("cardValue", True)

        lay.addWidget(self.lbl_title)
        lay.addWidget(self.lbl_val)

    def set_value(self, text: str) -> None:
        self.lbl_val.setText(text)


class AnalyticsPage(QWidget):
    """Trang thống kê năng suất làm việc (hoàn toàn không lưu nội dung phím gõ)."""

    def __init__(
        self,
        controller: AppController,
        analytics_service: AnalyticsService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.service = analytics_service

        self._build_ui()
        self._connect_signals()
        self.refresh_stats()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # --- 1. Thanh điều khiển ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.enable_switch = FluentToggleSwitch(
            checked=self.controller.config.analytics_enabled,
            width=42,
            height=22,
        )
        self.enable_switch.setToolTip("Bật / Tắt thống kê năng suất tổng hợp")

        title = QLabel("Thống kê Năng suất")
        title.setProperty("sectionTitle", True)

        self.combo_period = QComboBox()
        self.combo_period.addItem("Hôm nay", userData=1)
        self.combo_period.addItem("7 ngày qua", userData=7)
        self.combo_period.addItem("30 ngày qua", userData=30)
        self.combo_period.setCurrentIndex(1)

        self.btn_refresh = QPushButton("Làm mới")
        self.btn_refresh.setObjectName("SecondaryButton")

        self.btn_clear = QPushButton("Xóa dữ liệu")
        self.btn_clear.setObjectName("DangerOutlineButton")

        top_bar.addWidget(self.enable_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top_bar.addWidget(title, 1)
        top_bar.addWidget(self.combo_period, 0)
        top_bar.addWidget(self.btn_refresh, 0)
        top_bar.addWidget(self.btn_clear, 0)
        layout.addLayout(top_bar)

        # --- 2. Lưới 6 Thẻ chỉ số ---
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)

        self.box_saved_time = _StatBox("Thời gian tiết kiệm ước tính", "0 giây")
        self.box_active_time = _StatBox("Thời gian VietTelex hoạt động", "00:00:00")
        self.box_ime_count = _StatBox("Số lần chuyển dấu Telex", "0")
        self.box_snippet_count = _StatBox("Số lần bung mẫu gõ tắt", "0")
        self.box_clip_count = _StatBox("Số lần chèn từ Clipboard", "0")
        self.box_text_ops = _StatBox("Số thao tác biên tập văn bản", "0")

        grid.addWidget(self.box_saved_time, 0, 0)
        grid.addWidget(self.box_active_time, 0, 1)
        grid.addWidget(self.box_ime_count, 0, 2)
        grid.addWidget(self.box_snippet_count, 1, 0)
        grid.addWidget(self.box_clip_count, 1, 1)
        grid.addWidget(self.box_text_ops, 1, 2)
        layout.addLayout(grid)

        # --- 3. Biểu đồ hoạt động 7 ngày ---
        chart_card = QFrame()
        chart_card.setProperty("card", True)
        c_lay = QVBoxLayout(chart_card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        c_lay.setSpacing(4)

        hdr = QHBoxLayout()
        c_title = QLabel("Biểu đồ hỗ trợ nhập liệu 7 ngày gần nhất")
        c_title.setProperty("cardValue", True)
        privacy_lbl = QLabel("Cam kết Privacy First: Không ghi nhận nội dung phím bấm")
        privacy_lbl.setProperty("muted", True)
        hdr.addWidget(c_title, 1)
        hdr.addWidget(privacy_lbl, 0)

        self.chart_widget = _DailyBarChartWidget(self)

        c_lay.addLayout(hdr)
        c_lay.addWidget(self.chart_widget, 1)
        layout.addWidget(chart_card, 1)

    def _connect_signals(self) -> None:
        self.enable_switch.toggled.connect(self._on_toggle_enabled)
        self.controller.config_changed.connect(
            lambda cfg: self.enable_switch.setCheckedSilent(cfg.analytics_enabled)
        )
        self.combo_period.currentIndexChanged.connect(lambda _i: self.refresh_stats())
        self.btn_refresh.clicked.connect(self.refresh_stats)
        self.btn_clear.clicked.connect(self._on_clear_clicked)

    def _on_toggle_enabled(self, checked: bool) -> None:
        cfg = self.controller.config
        if cfg.analytics_enabled != checked:
            cfg.analytics_enabled = bool(checked)
            self.controller.update_config(cfg)
            self.service.set_enabled(checked)
            self.refresh_stats()

    @staticmethod
    def _format_saved_time(seconds: int) -> str:
        if seconds < 60:
            return f"~{seconds} giây"
        minutes, secs = divmod(seconds, 60)
        if minutes < 60:
            return f"~{minutes} phút {secs} giây"
        hours, rem_m = divmod(minutes, 60)
        return f"~{hours} giờ {rem_m} phút"

    def refresh_stats(self) -> None:
        days = int(self.combo_period.currentData() or 7)
        summary = self.service.get_summary(days=days)

        self.box_saved_time.set_value(self._format_saved_time(summary.estimated_seconds_saved))
        self.box_active_time.set_value(format_duration(summary.active_seconds))
        self.box_ime_count.set_value(f"{summary.ime_transforms:,}")
        self.box_snippet_count.set_value(f"{summary.snippets_expanded:,}")
        self.box_clip_count.set_value(f"{summary.clipboard_pastes:,}")
        self.box_text_ops.set_value(f"{summary.text_ops:,}")

        self.chart_widget.set_points(self.service.get_daily_series(days=7))

    def _on_clear_clicked(self) -> None:
        self.service.clear_all_metrics()
        self.refresh_stats()
        self.controller.notification_requested.emit(
            "Thống kê",
            "Đã xóa toàn bộ dữ liệu thống kê năng suất.",
        )
