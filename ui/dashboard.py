# -*- coding: utf-8 -*-
"""
Trang Tổng quan (Dashboard) của VietTelex theo Mục 5.1 Master Prompt:
- Trạng thái ĐANG BẬT / ĐANG TẮT, Indicator màu sắc, nút bật/tắt lớn, phím tắt hiện hành.
- 4 Thẻ thông tin: Chế độ nhập liệu, Keyboard Hook, Chạy nền, Khởi động cùng Windows.
- Khu vực hướng dẫn nhanh quy tắc gõ Telex & chuyển dấu.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from services.config_service import AppConfig
from ui.widgets import FluentToggleSwitch, StatusDot
from viettelex_app.controller import AppController, DiagnosticsSnapshot


class _InfoStatCard(QFrame):
    """Thẻ hiển thị 1 chỉ số hệ thống trong lưới 2x2 của Dashboard."""

    def __init__(self, title: str, initial_value: str = "-", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setProperty("card", True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)

        self.title_label = QLabel(title)
        self.title_label.setProperty("cardTitle", True)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.dot = StatusDot("#2563EB", diameter=8)
        self.value_label = QLabel(initial_value)
        self.value_label.setProperty("cardValue", True)
        self.value_label.setWordWrap(True)

        row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.value_label, 1, Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(self.title_label)
        layout.addLayout(row)

    def set_status(self, text: str, color_hex: str) -> None:
        self.value_label.setText(text)
        self.dot.set_color(color_hex)


class DashboardPage(QWidget):
    """Trang tổng quan điều khiển nhanh và tra cứu quy tắc Telex."""

    open_command_palette_clicked = Signal()

    def __init__(self, controller: AppController, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.controller = controller
        self._build_ui()
        self._connect_signals()
        self.refresh_from_snapshot(self.controller.get_diagnostics_snapshot())

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # --- 1. Hero Card: Trạng thái bộ gõ (gọn gàng) ---
        self.hero_card = QFrame()
        self.hero_card.setObjectName("HeroCard")
        hero_layout = QHBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(16, 12, 16, 12)
        hero_layout.setSpacing(12)

        left_col = QVBoxLayout()
        left_col.setSpacing(4)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.status_dot = StatusDot("#16A34A", diameter=10)
        self.status_headline = QLabel("ĐANG BẬT")
        self.status_headline.setObjectName("StatusHeadlineOn")
        status_row.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status_headline, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addStretch(1)

        self.status_subtitle = QLabel("Sẵn sàng chuyển đổi ký tự tiếng Việt theo kiểu gõ Telex.")
        self.status_subtitle.setProperty("muted", True)
        self.status_subtitle.setWordWrap(True)

        hotkey_row = QHBoxLayout()
        hotkey_row.setSpacing(6)
        hk_caption = QLabel("Phím tắt:")
        hk_caption.setProperty("muted", True)
        self.hotkey_pill = QLabel("Ctrl + Shift + V")
        self.hotkey_pill.setObjectName("HotkeyPill")
        hotkey_row.addWidget(hk_caption)
        hotkey_row.addWidget(self.hotkey_pill)
        hotkey_row.addStretch(1)

        left_col.addLayout(status_row)
        left_col.addWidget(self.status_subtitle)
        left_col.addLayout(hotkey_row)

        right_col = QVBoxLayout()
        right_col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        right_col.setSpacing(6)

        self.master_switch = FluentToggleSwitch(
            checked=self.controller.ime_enabled,
            width=48,
            height=24,
            active_color="#16A34A",
        )
        self.toggle_btn = QPushButton("Tắt bộ gõ")
        self.toggle_btn.setObjectName("PrimaryButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.setMinimumWidth(108)

        right_col.addWidget(self.master_switch, 0, Qt.AlignmentFlag.AlignHCenter)
        right_col.addWidget(self.toggle_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        hero_layout.addLayout(left_col, 1)
        hero_layout.addLayout(right_col, 0)
        layout.addWidget(self.hero_card)

        # --- 1b. Thanh Truy cập nhanh & Chế độ làm việc (Command Palette, Game Mode, Focus Mode) ---
        quick_bar = QHBoxLayout()
        quick_bar.setSpacing(6)

        self.btn_open_palette = QPushButton("Bảng lệnh (Ctrl+Shift+Space)")
        self.btn_open_palette.setObjectName("SecondaryButton")
        self.btn_open_palette.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_quick_game = QPushButton("Game Mode: TẮT")
        self.btn_quick_game.setObjectName("SecondaryButton")
        self.btn_quick_game.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_quick_focus = QPushButton("Focus Mode: TẮT")
        self.btn_quick_focus.setObjectName("SecondaryButton")
        self.btn_quick_focus.setCursor(Qt.CursorShape.PointingHandCursor)

        quick_bar.addWidget(self.btn_open_palette, 1)
        quick_bar.addWidget(self.btn_quick_game, 0)
        quick_bar.addWidget(self.btn_quick_focus, 0)
        layout.addLayout(quick_bar)

        # --- 2. Lưới 4 Thẻ thông tin ---
        cards_title = QLabel("Thông tin hoạt động")
        cards_title.setProperty("sectionTitle", True)
        layout.addWidget(cards_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        self.card_mode = _InfoStatCard("Chế độ nhập liệu", "Telex (Unicode)")
        self.card_hook = _InfoStatCard("Trạng thái Keyboard Hook", "Đang kiểm tra...")
        self.card_background = _InfoStatCard("Trạng thái chạy nền", "Thu nhỏ xuống System Tray")
        self.card_startup = _InfoStatCard("Khởi động cùng Windows", "Đang tắt")

        grid.addWidget(self.card_mode, 0, 0)
        grid.addWidget(self.card_hook, 0, 1)
        grid.addWidget(self.card_background, 1, 0)
        grid.addWidget(self.card_startup, 1, 1)
        layout.addLayout(grid)

        # --- 3. Khu vực hướng dẫn gõ Telex ---
        guide_card = QFrame()
        guide_card.setProperty("card", True)
        guide_layout = QVBoxLayout(guide_card)
        guide_layout.setContentsMargins(14, 10, 14, 12)
        guide_layout.setSpacing(8)

        guide_header = QLabel("Quy tắc gõ nhanh Telex")
        guide_header.setProperty("sectionTitle", True)
        guide_layout.addWidget(guide_header)

        examples_grid = QGridLayout()
        examples_grid.setHorizontalSpacing(6)
        examples_grid.setVerticalSpacing(6)

        example_items = [
            ("as → á", "Sắc (s)"),
            ("aw → ă", "Á (w)"),
            ("aa → â", "Mũ a"),
            ("dd → đ", "Chữ đ"),
            ("ee/oo → ê/ô", "Mũ e, o"),
            ("ow/uw → ơ/ư", "Móc ơ, ư"),
            ("f / r / x / j", "Huyền, Hỏi, Ngã, Nặng"),
            ("z", "Xóa dấu"),
        ]
        for idx, (combo, meaning) in enumerate(example_items):
            cell = QFrame()
            cell.setProperty("card", True)
            c_layout = QVBoxLayout(cell)
            c_layout.setContentsMargins(8, 6, 8, 6)
            c_layout.setSpacing(1)

            top_lbl = QLabel(combo)
            top_lbl.setProperty("cardValue", True)
            sub_lbl = QLabel(meaning)
            sub_lbl.setProperty("muted", True)
            c_layout.addWidget(top_lbl)
            c_layout.addWidget(sub_lbl)
            examples_grid.addWidget(cell, idx // 4, idx % 4)

        guide_layout.addLayout(examples_grid)
        layout.addWidget(guide_card)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _connect_signals(self) -> None:
        self.toggle_btn.clicked.connect(lambda: self.controller.toggle_ime(notify=True))
        self.master_switch.toggled.connect(lambda checked: self.controller.set_ime_enabled(checked, notify=True))
        self.btn_open_palette.clicked.connect(self.open_command_palette_clicked.emit)
        self.btn_quick_game.clicked.connect(self._toggle_game_mode_quick)
        self.btn_quick_focus.clicked.connect(self._toggle_focus_mode_quick)

        self.controller.ime_state_changed.connect(self._update_ime_visuals)
        self.controller.config_changed.connect(self._on_config_changed)
        self.controller.diagnostics_updated.connect(self.refresh_from_snapshot)
        self._sync_mode_buttons(self.controller.config)

    def _toggle_game_mode_quick(self) -> None:
        cfg = self.controller.config
        cfg.game_mode_enabled = not cfg.game_mode_enabled
        self.controller.update_config(cfg)

    def _toggle_focus_mode_quick(self) -> None:
        cfg = self.controller.config
        cfg.focus_mode_enabled = not cfg.focus_mode_enabled
        self.controller.update_config(cfg)

    def _sync_mode_buttons(self, cfg: AppConfig) -> None:
        self.btn_open_palette.setText(f"Bảng lệnh ({cfg.command_palette_hotkey or 'Command Palette'})")
        self.btn_quick_game.setText("Game Mode: BẬT" if cfg.game_mode_enabled else "Game Mode: TẮT")
        self.btn_quick_focus.setText("Focus Mode: BẬT" if cfg.focus_mode_enabled else "Focus Mode: TẮT")

    def _format_hotkey_display(self, raw_hotkey: str) -> str:
        return " + ".join(p.strip() for p in raw_hotkey.split("+") if p.strip())

    def _on_config_changed(self, cfg: AppConfig) -> None:
        self.hotkey_pill.setText(self._format_hotkey_display(cfg.toggle_hotkey))
        self._sync_mode_buttons(cfg)

    def _update_ime_visuals(self, enabled: bool) -> None:
        self.master_switch.setCheckedSilent(enabled)
        if enabled:
            self.status_dot.set_color("#16A34A")
            self.status_headline.setText("ĐANG BẬT")
            self.status_headline.setObjectName("StatusHeadlineOn")
            self.status_subtitle.setText("Đang kích hoạt chuyển đổi tiếng Việt kiểu gõ Telex.")
            self.toggle_btn.setText("Tắt bộ gõ")
        else:
            self.status_dot.set_color("#64748B")
            self.status_headline.setText("ĐANG TẮT")
            self.status_headline.setObjectName("StatusHeadlineOff")
            self.status_subtitle.setText("Bộ gõ tạm tắt — bàn phím gõ tiếng Anh nguyên bản.")
            self.toggle_btn.setText("Bật bộ gõ")

        # Ép Qt nạp lại style theo objectName mới (StatusHeadlineOn / StatusHeadlineOff)
        self.status_headline.style().unpolish(self.status_headline)
        self.status_headline.style().polish(self.status_headline)

    def refresh_from_snapshot(self, snap: DiagnosticsSnapshot) -> None:
        self._update_ime_visuals(snap.ime_enabled)
        self.hotkey_pill.setText(self._format_hotkey_display(snap.toggle_hotkey))

        self.card_mode.set_status(f"{snap.input_mode} (Unicode)", "#2563EB")

        if snap.listener_running:
            self.card_hook.set_status(snap.listener_status, "#16A34A")
        elif not snap.engine_ready:
            self.card_hook.set_status(snap.listener_status, "#F59E0B")
        else:
            self.card_hook.set_status(snap.listener_status, "#64748B")

        bg_color = "#16A34A" if "System Tray" in snap.background_mode_status else "#64748B"
        self.card_background.set_status(snap.background_mode_status, bg_color)

        if snap.startup_enabled:
            self.card_startup.set_status("Đang bật (HKCU Run)", "#16A34A")
        else:
            self.card_startup.set_status("Đang tắt", "#64748B")
