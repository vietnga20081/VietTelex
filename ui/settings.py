# -*- coding: utf-8 -*-
"""
Trang Cài đặt (Settings) của VietTelex theo Mục 5.2 Master Prompt:
- Cài đặt chung: Khởi động cùng Windows, Khởi động thu nhỏ xuống System Tray,
  Thu nhỏ khi đóng cửa sổ, Tự động lưu cấu hình.
- Phím tắt: Tùy chỉnh Bật/tắt & Thoát, kiểm tra xung đột trực tiếp, khôi phục phím tắt mặc định.
- Giao diện: Light Mode, Dark Mode, System Default.
- Thông báo: Bật/tắt thông báo chuyển trạng thái, hiển thị trạng thái Tray, thông báo thu nhỏ.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from services.config_service import AppConfig, validate_hotkey_map, validate_hotkeys
from services.update_checker import UpdateCheckResult, check_for_updates_manual
from ui.widgets import FluentToggleSwitch, HotkeyCaptureEdit
from viettelex_app.controller import AppController


class _UpdateCheckThread(QThread):
    finished_check = Signal(object)

    def run(self) -> None:
        self.finished_check.emit(check_for_updates_manual())


class _SettingToggleRow(QWidget):
    """Một dòng thiết lập chuẩn gồm Tiêu đề + Mô tả phụ bên trái và Công tắc bên phải."""

    def __init__(self, title: str, description: str, checked: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_lbl = QLabel(title)
        self.title_lbl.setProperty("cardValue", True)
        self.desc_lbl = QLabel(description)
        self.desc_lbl.setProperty("muted", True)
        self.desc_lbl.setWordWrap(True)

        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.desc_lbl)

        self.switch = FluentToggleSwitch(checked=checked)

        layout.addLayout(text_col, 1)
        layout.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)


class SettingsPage(QWidget):
    """Trang cấu hình hệ thống với cơ chế lưu thật và kiểm tra xung đột phím nóng."""

    THEME_OPTIONS = [
        ("light", "Sáng (Light Mode)"),
        ("dark", "Tối (Dark Mode)"),
        ("system", "Theo hệ thống (System Default)"),
    ]
    TRIGGER_OPTIONS = [
        ("space", "Phím cách (Space) hoặc Tab"),
        ("tab", "Chỉ phím Tab"),
        ("enter", "Chỉ phím Enter"),
        ("instant", "Tức thì ngay khi gõ đủ từ khóa"),
    ]
    CLIP_MAX_OPTIONS = [50, 100, 200, 500]
    CLIP_RETENTION_OPTIONS = [7, 14, 30, 90]

    def __init__(self, controller: AppController, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.controller = controller
        self._on_wipe_privacy_data: Optional[Callable[[], None]] = None
        self._loading = False
        self._build_ui()
        self._connect_signals()
        self.load_from_config(self.controller.config)

    def set_privacy_wipe_handler(self, handler: Optional[Callable[[], None]]) -> None:
        self._on_wipe_privacy_data = handler

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)

        # --- Nhóm 1: Cài đặt chung ---
        general_card = self._create_section_card("Cài đặt chung")
        g_layout = general_card.layout()

        self.row_startup = _SettingToggleRow(
            "Khởi động cùng Windows",
            "Tự động chạy VietTelex khi đăng nhập tài khoản Windows hiện tại (không cần quyền Admin).",
        )
        self.row_start_minimized = _SettingToggleRow(
            "Khởi động thu nhỏ xuống System Tray",
            "Chạy ngầm ngay dưới khay hệ thống thay vì bật cửa sổ chính khi khởi chạy.",
        )
        self.row_close_to_tray = _SettingToggleRow(
            "Thu nhỏ xuống System Tray khi đóng cửa sổ",
            "Nhấn nút X chỉ ẩn cửa sổ để bộ gõ tiếp tục hoạt động nền.",
        )
        self.row_auto_save = _SettingToggleRow(
            "Tự động lưu cấu hình",
            "Tự động ghi nhận mọi thay đổi cài đặt hợp lệ xuống đĩa ngay lập tức.",
        )

        g_layout.addWidget(self.row_startup)
        g_layout.addWidget(self.row_start_minimized)
        g_layout.addWidget(self.row_close_to_tray)
        g_layout.addWidget(self.row_auto_save)
        layout.addWidget(general_card)

        # --- Nhóm 2: Phím tắt ---
        hotkey_card = self._create_section_card("Phím tắt điều khiển")
        hk_layout = hotkey_card.layout()

        hk_hint = QLabel(
            "Nhấp chuột vào ô phím tắt và nhấn tổ hợp phím mới (cần kết hợp Ctrl, Alt hoặc Win). "
            "Nhấn Esc để hủy thao tác nhập."
        )
        hk_hint.setProperty("muted", True)
        hk_hint.setWordWrap(True)
        hk_layout.addWidget(hk_hint)

        # Dòng phím tắt Bật/Tắt
        toggle_row = QHBoxLayout()
        toggle_lbl = QLabel("Bật / Tắt bộ gõ")
        toggle_lbl.setProperty("cardValue", True)
        self.edit_toggle_hotkey = HotkeyCaptureEdit("Ctrl+Shift+V")
        self.edit_toggle_hotkey.setFixedWidth(155)
        toggle_row.addWidget(toggle_lbl, 1)
        toggle_row.addWidget(self.edit_toggle_hotkey, 0)
        hk_layout.addLayout(toggle_row)

        # Dòng phím tắt Thoát
        quit_row = QHBoxLayout()
        quit_lbl = QLabel("Thoát hoàn toàn ứng dụng")
        quit_lbl.setProperty("cardValue", True)
        self.edit_quit_hotkey = HotkeyCaptureEdit("Ctrl+Shift+Q")
        self.edit_quit_hotkey.setFixedWidth(155)
        quit_row.addWidget(quit_lbl, 1)
        quit_row.addWidget(self.edit_quit_hotkey, 0)
        hk_layout.addLayout(quit_row)

        # Dòng phím tắt Mở Clipboard Manager
        clip_hk_row = QHBoxLayout()
        clip_hk_lbl = QLabel("Mở nhanh Clipboard Manager")
        clip_hk_lbl.setProperty("cardValue", True)
        self.edit_clipboard_hotkey = HotkeyCaptureEdit("Ctrl+Shift+C")
        self.edit_clipboard_hotkey.setFixedWidth(155)
        clip_hk_row.addWidget(clip_hk_lbl, 1)
        clip_hk_row.addWidget(self.edit_clipboard_hotkey, 0)
        hk_layout.addLayout(clip_hk_row)

        # Dòng phím tắt Mở Command Palette
        pal_hk_row = QHBoxLayout()
        pal_hk_lbl = QLabel("Mở bảng lệnh Command Palette")
        pal_hk_lbl.setProperty("cardValue", True)
        self.edit_palette_hotkey = HotkeyCaptureEdit("Ctrl+Shift+Space")
        self.edit_palette_hotkey.setFixedWidth(155)
        pal_hk_row.addWidget(pal_hk_lbl, 1)
        pal_hk_row.addWidget(self.edit_palette_hotkey, 0)
        hk_layout.addLayout(pal_hk_row)

        # Dòng phím tắt Chuyển nhanh Game Mode
        game_hk_row = QHBoxLayout()
        game_hk_lbl = QLabel("Bật / Tắt nhanh Game Mode")
        game_hk_lbl.setProperty("cardValue", True)
        self.edit_game_hotkey = HotkeyCaptureEdit("Ctrl+Shift+G")
        self.edit_game_hotkey.setFixedWidth(155)
        game_hk_row.addWidget(game_hk_lbl, 1)
        game_hk_row.addWidget(self.edit_game_hotkey, 0)
        hk_layout.addLayout(game_hk_row)

        # Cảnh báo xung đột + nút khôi phục phím tắt mặc định
        hk_footer = QHBoxLayout()
        self.hotkey_validation_lbl = QLabel("Phím tắt hợp lệ, không phát hiện xung đột.")
        self.hotkey_validation_lbl.setWordWrap(True)
        self.hotkey_validation_lbl.setStyleSheet("color: #16A34A; font-size: 12px; font-weight: 600;")

        self.btn_reset_hotkeys = QPushButton("Mặc định (Ctrl+Shift+V / Q)")
        self.btn_reset_hotkeys.setObjectName("SecondaryButton")
        self.btn_reset_hotkeys.setCursor(Qt.CursorShape.PointingHandCursor)

        hk_footer.addWidget(self.hotkey_validation_lbl, 1)
        hk_footer.addWidget(self.btn_reset_hotkeys, 0)
        hk_layout.addLayout(hk_footer)
        layout.addWidget(hotkey_card)

        # --- Nhóm 2b: Gõ tắt Smart Text ---
        st_card = self._create_section_card("Smart Text Studio (Gõ tắt)")
        st_lay = st_card.layout()

        self.row_smart_text = _SettingToggleRow(
            "Kích hoạt gõ tắt & mẫu văn bản",
            "Bung tự động các từ khóa tắt (như ;email, ;date, ;report) trong trình soạn thảo.",
        )
        st_lay.addWidget(self.row_smart_text)

        trig_row = QHBoxLayout()
        trig_lbl = QLabel("Phím kích hoạt bung mẫu")
        trig_lbl.setProperty("cardValue", True)
        self.combo_smart_trigger = QComboBox()
        self.combo_smart_trigger.setMinimumWidth(185)
        for t_key, t_disp in self.TRIGGER_OPTIONS:
            self.combo_smart_trigger.addItem(t_disp, userData=t_key)
        trig_row.addWidget(trig_lbl, 1)
        trig_row.addWidget(self.combo_smart_trigger, 0)
        st_lay.addLayout(trig_row)
        layout.addWidget(st_card)

        # --- Nhóm 2c: Clipboard Intelligence (Opt-in) ---
        cb_card = self._create_section_card("Clipboard Intelligence (Quyền riêng tư Opt-in)")
        cb_lay = cb_card.layout()

        self.row_clipboard_opt_in = _SettingToggleRow(
            "Lưu lịch sử Clipboard cục bộ (Opt-in)",
            "Mặc định TẮT. Khi bật, chỉ lưu văn bản sao chép trên máy (tự bỏ qua mật khẩu & ảnh).",
        )
        cb_lay.addWidget(self.row_clipboard_opt_in)

        cb_limits_row = QHBoxLayout()
        cb_max_lbl = QLabel("Giới hạn số mục / Thời hạn lưu")
        cb_max_lbl.setProperty("cardValue", True)

        self.combo_clip_max = QComboBox()
        for num in self.CLIP_MAX_OPTIONS:
            self.combo_clip_max.addItem(f"Tối đa {num} mục", userData=num)

        self.combo_clip_retention = QComboBox()
        for days in self.CLIP_RETENTION_OPTIONS:
            self.combo_clip_retention.addItem(f"{days} ngày", userData=days)

        cb_limits_row.addWidget(cb_max_lbl, 1)
        cb_limits_row.addWidget(self.combo_clip_max, 0)
        cb_limits_row.addWidget(self.combo_clip_retention, 0)
        cb_lay.addLayout(cb_limits_row)
        layout.addWidget(cb_card)

        # --- Nhóm 3: Giao diện ---
        theme_card = self._create_section_card("Giao diện")
        th_layout = theme_card.layout()

        th_row = QHBoxLayout()
        th_info = QVBoxLayout()
        th_title = QLabel("Chế độ màu sắc")
        th_title.setProperty("cardValue", True)
        th_desc = QLabel("Chuyển đổi tức thì giữa nền sáng, nền tối hoặc đồng bộ theo Windows 11.")
        th_desc.setProperty("muted", True)
        th_info.addWidget(th_title)
        th_info.addWidget(th_desc)

        self.combo_theme = QComboBox()
        self.combo_theme.setMinimumWidth(185)
        for key, display in self.THEME_OPTIONS:
            self.combo_theme.addItem(display, userData=key)

        th_row.addLayout(th_info, 1)
        th_row.addWidget(self.combo_theme, 0, Qt.AlignmentFlag.AlignVCenter)
        th_layout.addLayout(th_row)
        layout.addWidget(theme_card)

        # --- Nhóm 4: Thông báo ---
        notify_card = self._create_section_card("Thông báo & Khay hệ thống")
        n_layout = notify_card.layout()

        self.row_notify_toggle = _SettingToggleRow(
            "Thông báo khi bật / tắt bộ gõ",
            "Hiển thị thông báo ngắn mỗi khi chuyển trạng thái bộ gõ tiếng Việt.",
        )
        self.row_tray_status = _SettingToggleRow(
            "Hiển thị trạng thái trong System Tray",
            "Đổi màu biểu tượng và tooltip trên khay hệ thống theo trạng thái BẬT / TẮT.",
        )
        self.row_notify_minimize = _SettingToggleRow(
            "Thông báo khi thu nhỏ xuống System Tray",
            "Nhắc người dùng rằng VietTelex vẫn đang chạy nền khi đóng cửa sổ chính.",
        )

        n_layout.addWidget(self.row_notify_toggle)
        n_layout.addWidget(self.row_tray_status)
        n_layout.addWidget(self.row_notify_minimize)
        layout.addWidget(notify_card)

        # --- Nhóm 5: Game Mode, Focus Mode & Privacy Dashboard ---
        privacy_card = self._create_section_card("Chế độ Tập trung & Privacy Dashboard")
        p_lay = privacy_card.layout()

        self.row_game_mode = _SettingToggleRow(
            "Game Mode (Chế độ Chơi game)",
            "Tạm ngưng gõ tắt và popup mở rộng để không ảnh hưởng cụm phím WASD.",
        )
        self.row_focus_mode = _SettingToggleRow(
            "Focus Mode (Chế độ Tập trung)",
            "Tạm dừng toàn bộ thông báo nổi và ngăn mở popup ngoài ý muốn.",
        )
        self.row_analytics = _SettingToggleRow(
            "Thống kê năng suất tổng hợp cục bộ",
            "Chỉ lưu tổng số thao tác theo ngày để ước tính thời gian tiết kiệm (0% nội dung phím bấm).",
        )

        p_lay.addWidget(self.row_game_mode)
        p_lay.addWidget(self.row_focus_mode)
        p_lay.addWidget(self.row_analytics)

        wipe_row = QHBoxLayout()
        wipe_info = QLabel(
            f"Lưu trữ cục bộ tại: {self.controller.config_service.config_dir.parent} · Core 100% Offline"
        )
        wipe_info.setProperty("muted", True)
        wipe_info.setWordWrap(True)

        self.btn_wipe_privacy = QPushButton("Xóa Lịch sử & Thống kê ngay")
        self.btn_wipe_privacy.setObjectName("DangerOutlineButton")
        self.btn_wipe_privacy.setCursor(Qt.CursorShape.PointingHandCursor)

        wipe_row.addWidget(wipe_info, 1)
        wipe_row.addWidget(self.btn_wipe_privacy, 0)
        p_lay.addLayout(wipe_row)
        layout.addWidget(privacy_card)

        # --- Thanh hành động lưu / khôi phục ---
        action_bar = QHBoxLayout()
        action_bar.setContentsMargins(2, 6, 2, 0)
        action_bar.setSpacing(10)

        self.save_status_lbl = QLabel("Đã đồng bộ cấu hình.")
        self.save_status_lbl.setProperty("muted", True)

        self.btn_check_update = QPushButton("Kiểm tra bản mới")
        self.btn_check_update.setObjectName("SecondaryButton")
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_restore_defaults = QPushButton("Khôi phục mặc định")
        self.btn_restore_defaults.setObjectName("DangerOutlineButton")
        self.btn_restore_defaults.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_save = QPushButton("Lưu cài đặt")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)

        action_bar.addWidget(self.save_status_lbl, 1)
        action_bar.addWidget(self.btn_check_update, 0)
        action_bar.addWidget(self.btn_restore_defaults, 0)
        action_bar.addWidget(self.btn_save, 0)

        layout.addLayout(action_bar)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _create_section_card(self, title: str) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(6)
        header = QLabel(title)
        header.setProperty("sectionTitle", True)
        lay.addWidget(header)
        return card

    def _connect_signals(self) -> None:
        for row in (
            self.row_startup,
            self.row_start_minimized,
            self.row_close_to_tray,
            self.row_auto_save,
            self.row_smart_text,
            self.row_clipboard_opt_in,
            self.row_notify_toggle,
            self.row_tray_status,
            self.row_notify_minimize,
            self.row_game_mode,
            self.row_focus_mode,
            self.row_analytics,
        ):
            row.switch.toggled.connect(self._on_field_edited)

        self.combo_smart_trigger.currentIndexChanged.connect(self._on_field_edited)
        self.combo_clip_max.currentIndexChanged.connect(self._on_field_edited)
        self.combo_clip_retention.currentIndexChanged.connect(self._on_field_edited)

        self.edit_toggle_hotkey.hotkey_captured.connect(lambda _v: self._on_hotkey_edited())
        self.edit_quit_hotkey.hotkey_captured.connect(lambda _v: self._on_hotkey_edited())
        self.edit_clipboard_hotkey.hotkey_captured.connect(lambda _v: self._on_hotkey_edited())
        self.edit_palette_hotkey.hotkey_captured.connect(lambda _v: self._on_hotkey_edited())
        self.edit_game_hotkey.hotkey_captured.connect(lambda _v: self._on_hotkey_edited())
        self.btn_wipe_privacy.clicked.connect(self._on_wipe_privacy_clicked)
        self.btn_reset_hotkeys.clicked.connect(self._reset_default_hotkeys)
        self.combo_theme.currentIndexChanged.connect(self._on_theme_combo_changed)

        self.btn_check_update.clicked.connect(self._on_check_update_clicked)
        self.btn_save.clicked.connect(self.save_now)
        self.btn_restore_defaults.clicked.connect(self._on_restore_defaults)
        self.controller.config_changed.connect(self.load_from_config)

    def load_from_config(self, cfg: AppConfig) -> None:
        self._loading = True
        try:
            self.row_startup.switch.setCheckedSilent(cfg.start_with_windows)
            self.row_start_minimized.switch.setCheckedSilent(cfg.start_minimized)
            self.row_close_to_tray.switch.setCheckedSilent(cfg.minimize_to_tray_on_close)
            self.row_auto_save.switch.setCheckedSilent(cfg.auto_save)
            self.row_smart_text.switch.setCheckedSilent(cfg.smart_text_enabled)
            self.row_clipboard_opt_in.switch.setCheckedSilent(cfg.clipboard_enabled)

            t_idx = self.combo_smart_trigger.findData(cfg.smart_text_trigger)
            if t_idx >= 0:
                self.combo_smart_trigger.setCurrentIndex(t_idx)

            m_idx = self.combo_clip_max.findData(cfg.clipboard_max_items)
            if m_idx >= 0:
                self.combo_clip_max.setCurrentIndex(m_idx)

            r_idx = self.combo_clip_retention.findData(cfg.clipboard_retention_days)
            if r_idx >= 0:
                self.combo_clip_retention.setCurrentIndex(r_idx)

            self.edit_toggle_hotkey.set_hotkey(cfg.toggle_hotkey)
            self.edit_quit_hotkey.set_hotkey(cfg.quit_hotkey)
            self.edit_clipboard_hotkey.set_hotkey(cfg.clipboard_hotkey)
            self.edit_palette_hotkey.set_hotkey(cfg.command_palette_hotkey)
            self.edit_game_hotkey.set_hotkey(cfg.game_mode_hotkey)
            self._validate_hotkey_inputs()

            idx = self.combo_theme.findData(cfg.theme)
            if idx >= 0:
                self.combo_theme.setCurrentIndex(idx)

            self.row_notify_toggle.switch.setCheckedSilent(cfg.notify_on_toggle)
            self.row_tray_status.switch.setCheckedSilent(cfg.show_tray_status)
            self.row_notify_minimize.switch.setCheckedSilent(cfg.notify_on_minimize)
            self.row_game_mode.switch.setCheckedSilent(cfg.game_mode_enabled)
            self.row_focus_mode.switch.setCheckedSilent(cfg.focus_mode_enabled)
            self.row_analytics.switch.setCheckedSilent(cfg.analytics_enabled)
            self.save_status_lbl.setText("Đã đồng bộ cấu hình.")
        finally:
            self._loading = False

    def collect_form_config(self) -> AppConfig:
        base = self.controller.config
        selected_theme = self.combo_theme.currentData() or "light"
        return replace(
            base,
            start_with_windows=self.row_startup.switch.isChecked(),
            start_minimized=self.row_start_minimized.switch.isChecked(),
            minimize_to_tray_on_close=self.row_close_to_tray.switch.isChecked(),
            auto_save=self.row_auto_save.switch.isChecked(),
            toggle_hotkey=self.edit_toggle_hotkey.text().strip(),
            quit_hotkey=self.edit_quit_hotkey.text().strip(),
            clipboard_hotkey=self.edit_clipboard_hotkey.text().strip(),
            command_palette_hotkey=self.edit_palette_hotkey.text().strip(),
            game_mode_hotkey=self.edit_game_hotkey.text().strip(),
            theme=selected_theme,
            smart_text_enabled=self.row_smart_text.switch.isChecked(),
            smart_text_trigger=(self.combo_smart_trigger.currentData() or "space"),
            clipboard_enabled=self.row_clipboard_opt_in.switch.isChecked(),
            clipboard_max_items=int(self.combo_clip_max.currentData() or 200),
            clipboard_retention_days=int(self.combo_clip_retention.currentData() or 30),
            game_mode_enabled=self.row_game_mode.switch.isChecked(),
            focus_mode_enabled=self.row_focus_mode.switch.isChecked(),
            analytics_enabled=self.row_analytics.switch.isChecked(),
            notify_on_toggle=self.row_notify_toggle.switch.isChecked(),
            show_tray_status=self.row_tray_status.switch.isChecked(),
            notify_on_minimize=self.row_notify_minimize.switch.isChecked(),
        )

    def _validate_hotkey_inputs(self) -> bool:
        ok, err = validate_hotkeys(
            self.edit_toggle_hotkey.text().strip(),
            self.edit_quit_hotkey.text().strip(),
        )
        if ok:
            ok, err = validate_hotkey_map(
                {
                    "Bật/Tắt bộ gõ": self.edit_toggle_hotkey.text().strip(),
                    "Thoát ứng dụng": self.edit_quit_hotkey.text().strip(),
                    "Clipboard Manager": self.edit_clipboard_hotkey.text().strip(),
                    "Command Palette": self.edit_palette_hotkey.text().strip(),
                    "Game Mode": self.edit_game_hotkey.text().strip(),
                }
            )
        if ok:
            self.hotkey_validation_lbl.setText("Phím tắt hợp lệ, không có xung đột.")
            self.hotkey_validation_lbl.setStyleSheet("color: #16A34A; font-size: 12px; font-weight: 600;")
        else:
            self.hotkey_validation_lbl.setText(err)
            self.hotkey_validation_lbl.setStyleSheet("color: #DC2626; font-size: 12px; font-weight: 600;")
        return ok

    def _on_hotkey_edited(self) -> None:
        if self._loading:
            return
        if self._validate_hotkey_inputs():
            self._on_field_edited()
        else:
            self.save_status_lbl.setText("Chưa lưu do phím tắt bị xung đột hoặc không hợp lệ.")

    def _reset_default_hotkeys(self) -> None:
        self.edit_toggle_hotkey.set_hotkey("Ctrl+Shift+V")
        self.edit_quit_hotkey.set_hotkey("Ctrl+Shift+Q")
        self.edit_clipboard_hotkey.set_hotkey("Ctrl+Shift+C")
        self.edit_palette_hotkey.set_hotkey("Ctrl+Shift+Space")
        self.edit_game_hotkey.set_hotkey("Ctrl+Shift+G")
        self._on_hotkey_edited()

    def _on_wipe_privacy_clicked(self) -> None:
        if self._on_wipe_privacy_data is not None:
            self._on_wipe_privacy_data()
            self.controller.notification_requested.emit(
                "Quyền riêng tư",
                "Đã xóa sạch toàn bộ lịch sử Clipboard và dữ liệu thống kê cục bộ.",
            )

    def _on_check_update_clicked(self) -> None:
        self.btn_check_update.setEnabled(False)
        self.save_status_lbl.setText("Đang kiểm tra phiên bản mới...")
        self._upd_thread = _UpdateCheckThread(self)
        self._upd_thread.finished_check.connect(self._on_update_result)
        self._upd_thread.start()

    def _on_update_result(self, res: UpdateCheckResult) -> None:
        self.btn_check_update.setEnabled(True)
        self.save_status_lbl.setText(res.message)
        self.controller.notification_requested.emit("Kiểm tra cập nhật", res.message)

    def _on_theme_combo_changed(self) -> None:
        if self._loading:
            return
        # Đổi theme luôn áp dụng ngay lập tức để người dùng thấy hiệu quả trực quan
        selected_theme = self.combo_theme.currentData() or "light"
        self.controller.theme_changed.emit(selected_theme)
        self._on_field_edited()

    def _on_field_edited(self) -> None:
        if self._loading:
            return
        if self.row_auto_save.switch.isChecked():
            self.save_now(silent_toast=True)
        else:
            self.save_status_lbl.setText("Có thay đổi chưa lưu — nhấn 'Lưu cài đặt' để áp dụng.")

    def save_now(self, silent_toast: bool = False) -> bool:
        if not self._validate_hotkey_inputs():
            if not silent_toast:
                self.controller.notification_requested.emit(
                    "Không thể lưu cài đặt",
                    self.hotkey_validation_lbl.text(),
                )
            return False

        new_cfg = self.collect_form_config()
        ok, err = self.controller.update_config(new_cfg)
        if ok:
            self.save_status_lbl.setText(
                "Đã lưu tự động." if self.row_auto_save.switch.isChecked() and silent_toast else "Đã lưu cài đặt thành công."
            )
            if not silent_toast:
                self.controller.notification_requested.emit(
                    "Đã lưu cài đặt",
                    "Cấu hình VietTelex đã được cập nhật.",
                )
            return True

        self.save_status_lbl.setText(f"Lỗi lưu cấu hình: {err}")
        self.controller.notification_requested.emit("Lỗi cấu hình", err)
        return False

    def _on_restore_defaults(self) -> None:
        self.controller.reset_defaults()
        self.save_status_lbl.setText("Đã khôi phục toàn bộ cài đặt về mặc định.")
        self.controller.notification_requested.emit(
            "Khôi phục mặc định",
            "Toàn bộ cài đặt và phím tắt đã trở về giá trị gốc.",
        )
