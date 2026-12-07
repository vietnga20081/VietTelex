# -*- coding: utf-8 -*-
"""
Giao diện Smart App Profiles (Mốc 4 - Module C):
- AppProfilesPage: Quản lý cấu hình nhập liệu theo từng ứng dụng `.exe` (Việt/Anh, Smart Text,
  Clipboard, Game Mode bảo toàn WASD, danh sách Loại trừ), theo dõi ứng dụng foreground trực tiếp.
- RunningProcessPickerDialog: Hộp thoại chọn nhanh từ các ứng dụng đang mở trên Windows hoặc duyệt tệp `.exe`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from services.app_profile_service import (
    AppProfile,
    AppProfileService,
    list_running_window_processes,
    normalize_exe_name,
)
from ui.widgets import FluentToggleSwitch
from viettelex_app.controller import AppController


class RunningProcessPickerDialog(QDialog):
    """Hộp thoại chọn ứng dụng từ danh sách tiến trình đang mở hoặc chọn tệp `.exe`."""

    def __init__(
        self,
        process_lister: Optional[Callable[[], List[str]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Chọn ứng dụng Windows")
        self.setMinimumSize(380, 340)
        self._lister = process_lister or list_running_window_processes
        self._selected_exe: str = ""
        self._build_ui()
        self.refresh_processes()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        hint = QLabel("Chọn một tiến trình đang hoạt động hoặc duyệt tới tệp .exe:")
        hint.setProperty("muted", True)
        lay.addWidget(hint)

        self.list_procs = QListWidget()
        self.list_procs.itemDoubleClicked.connect(lambda _it: self._on_accept())
        lay.addWidget(self.list_procs, 1)

        manual_row = QHBoxLayout()
        self.edit_manual = QLineEdit()
        self.edit_manual.setPlaceholderText("Hoặc nhập tên tệp (vd: photoshop.exe)...")
        self.btn_browse = QPushButton("Duyệt .exe...")
        self.btn_browse.setObjectName("SecondaryButton")
        self.btn_browse.clicked.connect(self._on_browse_exe)
        manual_row.addWidget(self.edit_manual, 1)
        manual_row.addWidget(self.btn_browse, 0)
        lay.addLayout(manual_row)

        footer = QHBoxLayout()
        self.btn_refresh = QPushButton("Làm mới")
        self.btn_refresh.setObjectName("SecondaryButton")
        self.btn_refresh.clicked.connect(self.refresh_processes)

        btn_cancel = QPushButton("Hủy")
        btn_cancel.setObjectName("SecondaryButton")
        btn_ok = QPushButton("Thêm ứng dụng")
        btn_ok.setObjectName("PrimaryButton")
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_accept)

        footer.addWidget(self.btn_refresh)
        footer.addStretch(1)
        footer.addWidget(btn_cancel)
        footer.addWidget(btn_ok)
        lay.addLayout(footer)

        self.list_procs.currentItemChanged.connect(
            lambda cur, _p: self.edit_manual.setText(cur.text() if cur else "")
        )

    def refresh_processes(self) -> None:
        self.list_procs.clear()
        for exe in self._lister():
            self.list_procs.addItem(exe)

    def _on_browse_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn tệp thực thi ứng dụng",
            "",
            "Executable Files (*.exe)",
        )
        if path:
            self.edit_manual.setText(Path(path).name.lower())

    def _on_accept(self) -> None:
        exe = normalize_exe_name(self.edit_manual.text())
        if not exe or not exe.endswith(".exe"):
            QMessageBox.warning(self, "Tên không hợp lệ", "Vui lòng chọn hoặc nhập đúng tên tệp .exe.")
            return
        self._selected_exe = exe
        self.accept()

    @property
    def selected_exe(self) -> str:
        return self._selected_exe


class AppProfilesPage(QWidget):
    """Trang quản lý cấu hình riêng theo từng ứng dụng (Smart App Profiles)."""

    def __init__(
        self,
        controller: AppController,
        profile_service: AppProfileService,
        on_profiles_mutated: Optional[Callable[[], None]] = None,
        process_lister: Optional[Callable[[], List[str]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.service = profile_service
        self._on_profiles_mutated = on_profiles_mutated
        self._process_lister = process_lister
        self._selected_exe: Optional[str] = None
        self._loading_detail = False

        self._build_ui()
        self._connect_signals()
        self.reload_list()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # --- 1. Thanh điều khiển trên cùng ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.global_switch = FluentToggleSwitch(
            checked=self.controller.config.app_profiles_enabled,
            width=42,
            height=22,
        )
        self.global_switch.setToolTip("Bật / Tắt tự động chuyển cấu hình theo ứng dụng")

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Tìm tên ứng dụng hoặc .exe...")

        self.combo_filter = QComboBox()
        self.combo_filter.setFixedWidth(118)
        self.combo_filter.addItem("Tất cả", userData="all")
        self.combo_filter.addItem("Cấu hình riêng", userData="custom")
        self.combo_filter.addItem("Game Mode", userData="game")
        self.combo_filter.addItem("Loại trừ", userData="excluded")

        self.btn_pick_running = QPushButton("+ App đang mở")
        self.btn_pick_running.setObjectName("PrimaryButton")
        self.btn_pick_running.setCursor(Qt.CursorShape.PointingHandCursor)

        top_bar.addWidget(self.global_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top_bar.addWidget(self.search_edit, 1)
        top_bar.addWidget(self.combo_filter, 0)
        top_bar.addWidget(self.btn_pick_running, 0)
        layout.addLayout(top_bar)

        # --- 2. Khung 2 cột: Danh sách ứng dụng & Cấu hình chi tiết ---
        body = QHBoxLayout()
        body.setSpacing(8)

        self.list_widget = QListWidget()
        self.list_widget.setMinimumWidth(190)
        self.list_widget.setMaximumWidth(220)

        detail_card = QFrame()
        detail_card.setProperty("card", True)
        d_lay = QVBoxLayout(detail_card)
        d_lay.setContentsMargins(12, 10, 12, 10)
        d_lay.setSpacing(6)

        self.lbl_exe_header = QLabel("Chọn ứng dụng để cấu hình")
        self.lbl_exe_header.setProperty("sectionTitle", True)
        d_lay.addWidget(self.lbl_exe_header)

        form = QFormLayout()
        form.setSpacing(6)

        self.edit_display_name = QLineEdit()
        self.edit_display_name.setPlaceholderText("Tên hiển thị...")

        self.combo_ime = QComboBox()
        self.combo_ime.addItem("Theo trạng thái chung", userData="inherit")
        self.combo_ime.addItem("Luôn bật Tiếng Việt", userData="vi")
        self.combo_ime.addItem("Luôn chuyển Tiếng Anh", userData="en")

        self.combo_smart_text = QComboBox()
        self.combo_smart_text.addItem("Theo mặc định chung", userData="inherit")
        self.combo_smart_text.addItem("Bật gõ tắt", userData="on")
        self.combo_smart_text.addItem("Tắt gõ tắt", userData="off")

        self.combo_clipboard = QComboBox()
        self.combo_clipboard.addItem("Theo mặc định Opt-in", userData="inherit")
        self.combo_clipboard.addItem("Chặn lưu từ ứng dụng này", userData="block")

        form.addRow("Tên gọi:", self.edit_display_name)
        form.addRow("Chế độ gõ:", self.combo_ime)
        form.addRow("Smart Text:", self.combo_smart_text)
        form.addRow("Clipboard:", self.combo_clipboard)
        d_lay.addLayout(form)

        self.chk_game = QCheckBox("Game Mode (bảo toàn WASD, tạm ngưng tính năng mở rộng)")
        self.chk_excluded = QCheckBox("Ứng dụng loại trừ (tắt toàn bộ tự động & thu thập)")
        d_lay.addWidget(self.chk_game)
        d_lay.addWidget(self.chk_excluded)
        d_lay.addStretch(1)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(6)
        self.btn_save_profile = QPushButton("Lưu cấu hình")
        self.btn_save_profile.setObjectName("PrimaryButton")

        self.btn_toggle_profile = QPushButton("Tắt Profile")
        self.btn_toggle_profile.setObjectName("SecondaryButton")

        self.btn_delete_profile = QPushButton("Xóa")
        self.btn_delete_profile.setObjectName("DangerOutlineButton")

        actions_row.addWidget(self.btn_save_profile)
        actions_row.addWidget(self.btn_toggle_profile)
        actions_row.addWidget(self.btn_delete_profile)
        actions_row.addStretch(1)
        d_lay.addLayout(actions_row)

        body.addWidget(self.list_widget, 0)
        body.addWidget(detail_card, 1)
        layout.addLayout(body, 1)

        # --- 3. Thanh trạng thái dưới cùng ---
        footer = QHBoxLayout()
        footer.setSpacing(6)

        self.lbl_active_app = QLabel("Ứng dụng ngoài gần nhất: (đang theo dõi...)")
        self.lbl_active_app.setProperty("muted", True)

        self.btn_add_manual = QPushButton("+ Nhập tên .exe")
        self.btn_add_manual.setObjectName("SecondaryButton")

        self.btn_restore_defaults = QPushButton("Khôi phục mẫu gốc")
        self.btn_restore_defaults.setObjectName("SecondaryButton")

        footer.addWidget(self.lbl_active_app, 1)
        footer.addWidget(self.btn_add_manual, 0)
        footer.addWidget(self.btn_restore_defaults, 0)
        layout.addLayout(footer)

    def _connect_signals(self) -> None:
        self.global_switch.toggled.connect(self._on_global_toggled)
        self.controller.config_changed.connect(
            lambda cfg: self.global_switch.setCheckedSilent(cfg.app_profiles_enabled)
        )

        self.search_edit.textChanged.connect(lambda _t: self.reload_list(keep_selection=True))
        self.combo_filter.currentIndexChanged.connect(lambda _i: self.reload_list(keep_selection=False))
        self.list_widget.currentItemChanged.connect(self._on_selection_changed)

        self.btn_pick_running.clicked.connect(self._on_pick_running_clicked)
        self.btn_add_manual.clicked.connect(self._on_add_manual_clicked)
        self.btn_save_profile.clicked.connect(self._on_save_clicked)
        self.btn_toggle_profile.clicked.connect(self._on_toggle_profile_clicked)
        self.btn_delete_profile.clicked.connect(self._on_delete_clicked)
        self.btn_restore_defaults.clicked.connect(self._on_restore_defaults_clicked)

    def update_detected_foreground_label(self, exe_name: str, profile_name: str = "") -> None:
        if not exe_name:
            self.lbl_active_app.setText("Ứng dụng ngoài gần nhất: (chưa xác định)")
        elif profile_name:
            self.lbl_active_app.setText(f"Đang áp dụng: {profile_name} ({exe_name})")
        else:
            self.lbl_active_app.setText(f"Ứng dụng ngoài gần nhất: {exe_name} (mặc định)")

    def _on_global_toggled(self, checked: bool) -> None:
        cfg = self.controller.config
        if cfg.app_profiles_enabled != checked:
            cfg.app_profiles_enabled = bool(checked)
            self.controller.update_config(cfg)
            self._notify_mutation()

    @staticmethod
    def _badge_for(p: AppProfile) -> str:
        if not p.enabled:
            return "[TẮT] "
        if p.is_excluded:
            return "[LOẠI TRỪ] "
        if p.is_game:
            return "[GAME] "
        if p.ime_mode == "vi":
            return "[VI] "
        if p.ime_mode == "en":
            return "[EN] "
        return ""

    def reload_list(self, keep_selection: bool = True) -> None:
        prev_exe = self._selected_exe if keep_selection else None
        f_mode = self.combo_filter.currentData() or "all"
        profiles = self.service.list_profiles(
            query=self.search_edit.text(),
            filter_mode=f_mode,
        )

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        restore_row = 0
        for idx, p in enumerate(profiles):
            badge = self._badge_for(p)
            item = QListWidgetItem(f"{badge}{p.display_name} ({p.exe_name})")
            item.setData(Qt.ItemDataRole.UserRole, p.exe_name)
            self.list_widget.addItem(item)
            if prev_exe and p.exe_name == prev_exe:
                restore_row = idx
        self.list_widget.blockSignals(False)

        if profiles:
            self.list_widget.setCurrentRow(restore_row)
            self._on_selection_changed(self.list_widget.currentItem(), None)
        else:
            self._selected_exe = None
            self._populate_detail(None)

    def _on_selection_changed(self, current: Optional[QListWidgetItem], _prev) -> None:
        if current is None:
            self._selected_exe = None
            self._populate_detail(None)
            return
        exe = str(current.data(Qt.ItemDataRole.UserRole))
        self._selected_exe = exe
        self._populate_detail(self.service.get_profile(exe))

    def _populate_detail(self, prof: Optional[AppProfile]) -> None:
        self._loading_detail = True
        try:
            has_prof = prof is not None
            for w in (
                self.edit_display_name,
                self.combo_ime,
                self.combo_smart_text,
                self.combo_clipboard,
                self.chk_game,
                self.chk_excluded,
                self.btn_save_profile,
                self.btn_toggle_profile,
                self.btn_delete_profile,
            ):
                w.setEnabled(has_prof)

            if prof is None:
                self.lbl_exe_header.setText("Chưa chọn ứng dụng")
                self.edit_display_name.setText("")
                self.chk_game.setChecked(False)
                self.chk_excluded.setChecked(False)
                return

            self.lbl_exe_header.setText(f"{prof.display_name}  ·  {prof.exe_name}")
            self.edit_display_name.setText(prof.display_name)

            for combo, val in (
                (self.combo_ime, prof.ime_mode),
                (self.combo_smart_text, prof.smart_text_mode),
                (self.combo_clipboard, prof.clipboard_mode),
            ):
                idx = combo.findData(val)
                if idx >= 0:
                    combo.setCurrentIndex(idx)

            self.chk_game.setChecked(prof.is_game)
            self.chk_excluded.setChecked(prof.is_excluded)
            self.btn_toggle_profile.setText("Tắt Profile" if prof.enabled else "Bật Profile")
        finally:
            self._loading_detail = False

    def _on_pick_running_clicked(self) -> None:
        dlg = RunningProcessPickerDialog(process_lister=self._process_lister, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_exe:
            self._create_or_select_exe(dlg.selected_exe)

    def _on_add_manual_clicked(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Thêm ứng dụng theo tên .exe",
            "Nhập tên tiến trình (ví dụ: notepad.exe, game.exe):",
        )
        if ok and text.strip():
            exe = normalize_exe_name(text)
            if not exe.endswith(".exe"):
                QMessageBox.warning(self, "Không hợp lệ", "Tên tiến trình phải kết thúc bằng .exe.")
                return
            self._create_or_select_exe(exe)

    def _create_or_select_exe(self, exe_name: str) -> None:
        existing = self.service.get_profile(exe_name)
        if existing is None:
            stem = Path(exe_name).stem.capitalize()
            saved, err = self.service.upsert_profile(AppProfile(exe_name=exe_name, display_name=stem))
            if saved is None:
                QMessageBox.warning(self, "Lỗi", err)
                return
        self._selected_exe = exe_name
        self.reload_list(keep_selection=True)
        self._notify_mutation()

    def _on_save_clicked(self) -> None:
        if not self._selected_exe or self._loading_detail:
            return
        existing = self.service.get_profile(self._selected_exe)
        enabled_flag = existing.enabled if existing is not None else True

        updated = AppProfile(
            exe_name=self._selected_exe,
            display_name=self.edit_display_name.text().strip() or self._selected_exe,
            enabled=enabled_flag,
            ime_mode=self.combo_ime.currentData() or "inherit",
            smart_text_mode=self.combo_smart_text.currentData() or "inherit",
            clipboard_mode=self.combo_clipboard.currentData() or "inherit",
            is_game=self.chk_game.isChecked(),
            is_excluded=self.chk_excluded.isChecked(),
        )
        saved, err = self.service.upsert_profile(updated)
        if saved is None:
            QMessageBox.warning(self, "Lỗi lưu Profile", err)
            return
        self.reload_list(keep_selection=True)
        self._notify_mutation()
        self.controller.notification_requested.emit(
            "App Profiles",
            f"Đã lưu cấu hình cho '{saved.display_name}'.",
        )

    def _on_toggle_profile_clicked(self) -> None:
        if not self._selected_exe:
            return
        prof = self.service.get_profile(self._selected_exe)
        if prof is None:
            return
        self.service.set_profile_enabled(prof.exe_name, not prof.enabled)
        self.reload_list(keep_selection=True)
        self._notify_mutation()

    def _on_delete_clicked(self) -> None:
        if not self._selected_exe:
            return
        removed_name = self._selected_exe
        if self.service.delete_profile(removed_name):
            self._selected_exe = None
            self.reload_list(keep_selection=False)
            self._notify_mutation()
            self.controller.notification_requested.emit(
                "App Profiles",
                f"Đã xóa '{removed_name}' khỏi danh sách.",
            )

    def _on_restore_defaults_clicked(self) -> None:
        self.service.restore_default_profiles()
        self._selected_exe = None
        self.reload_list(keep_selection=False)
        self._notify_mutation()
        self.controller.notification_requested.emit(
            "App Profiles",
            "Đã khôi phục bộ cấu hình ứng dụng mặc định.",
        )

    def _notify_mutation(self) -> None:
        if self._on_profiles_mutated is not None:
            self._on_profiles_mutated()
