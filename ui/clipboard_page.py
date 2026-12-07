# -*- coding: utf-8 -*-
"""
Giao diện Clipboard Intelligence (Mốc 3 - Module B):
- Banner Opt-in rõ ràng khi người dùng chưa bật lưu lịch sử Clipboard.
- Tìm kiếm tức thì, lọc theo phân loại / mục đã ghim, tạm dừng thu thập (Pause History).
- Ghim/bỏ ghim, đổi phân loại, sao chép an toàn (không tự bắt lặp), chèn trực tiếp vào cửa sổ đang dùng,
  xóa từng mục và xóa sạch toàn bộ dữ liệu ngay lập tức.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from services.clipboard_service import (
    CLIPBOARD_CATEGORIES,
    ClipboardEntry,
    ClipboardService,
)
from services.config_service import AppConfig
from ui.widgets import FluentToggleSwitch
from viettelex_app.controller import AppController

CATEGORY_LABELS = dict(CLIPBOARD_CATEGORIES)
CATEGORY_BADGES = {
    "url": "[URL]",
    "email": "[Email]",
    "code": "[Code]",
    "number": "[Số]",
    "general": "",
}


class ClipboardPage(QWidget):
    """Trang quản lý lịch sử Clipboard thông minh cục bộ."""

    def __init__(
        self,
        controller: AppController,
        clipboard_service: ClipboardService,
        on_paste_requested: Optional[Callable[[ClipboardEntry], bool]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.service = clipboard_service
        self._on_paste_requested = on_paste_requested
        self._selected_id: Optional[int] = None

        self._build_ui()
        self._connect_signals()
        self._sync_config_ui(self.controller.config)
        self.reload_items()

    def focus_search_box(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # --- 0. Banner Opt-in Quyền riêng tư (chỉ hiện khi đang TẮT) ---
        self.opt_in_banner = QFrame()
        self.opt_in_banner.setObjectName("HeroCard")
        b_lay = QHBoxLayout(self.opt_in_banner)
        b_lay.setContentsMargins(12, 8, 12, 8)
        b_lay.setSpacing(10)

        b_text = QLabel(
            "Quyền riêng tư (Opt-in): Lịch sử Clipboard mặc định TẮT. "
            "Bật để lưu văn bản sao chép cục bộ trên máy (tự lọc mật khẩu, không gửi Internet)."
        )
        b_text.setProperty("muted", True)
        b_text.setWordWrap(True)

        self.btn_opt_in_enable = QPushButton("Bật Clipboard")
        self.btn_opt_in_enable.setObjectName("PrimaryButton")
        self.btn_opt_in_enable.setCursor(Qt.CursorShape.PointingHandCursor)

        b_lay.addWidget(b_text, 1)
        b_lay.addWidget(self.btn_opt_in_enable, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.opt_in_banner)

        # --- 1. Thanh điều khiển: Bật/Tắt + Pause + Tìm kiếm + Phân loại ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.opt_in_switch = FluentToggleSwitch(
            checked=self.controller.config.clipboard_enabled,
            width=42,
            height=22,
        )
        self.opt_in_switch.setToolTip("Bật / Tắt lưu lịch sử Clipboard (Opt-in)")

        self.btn_pause = QPushButton("Tạm dừng")
        self.btn_pause.setObjectName("SecondaryButton")
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Tìm nội dung đã sao chép (Enter để chèn)...")

        self.combo_filter = QComboBox()
        self.combo_filter.setFixedWidth(115)
        for key, label in CLIPBOARD_CATEGORIES:
            self.combo_filter.addItem(label, userData=key)

        top_bar.addWidget(self.opt_in_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top_bar.addWidget(self.btn_pause, 0)
        top_bar.addWidget(self.search_edit, 1)
        top_bar.addWidget(self.combo_filter, 0)
        layout.addLayout(top_bar)

        # --- 2. Thân chính 2 cột: Danh sách & Chi tiết ---
        body = QHBoxLayout()
        body.setSpacing(8)

        self.list_widget = QListWidget()
        self.list_widget.setMinimumWidth(195)
        self.list_widget.setMaximumWidth(225)

        detail_card = QFrame()
        detail_card.setProperty("card", True)
        d_lay = QVBoxLayout(detail_card)
        d_lay.setContentsMargins(12, 10, 12, 10)
        d_lay.setSpacing(6)

        meta_row = QHBoxLayout()
        self.lbl_meta = QLabel("Chưa chọn mục nào")
        self.lbl_meta.setProperty("muted", True)
        self.lbl_meta.setWordWrap(True)

        self.combo_item_cat = QComboBox()
        self.combo_item_cat.setFixedWidth(100)
        for key, label in CLIPBOARD_CATEGORIES:
            if key not in ("all", "pinned"):
                self.combo_item_cat.addItem(label, userData=key)

        meta_row.addWidget(self.lbl_meta, 1)
        meta_row.addWidget(self.combo_item_cat, 0)

        self.content_viewer = QPlainTextEdit()
        self.content_viewer.setObjectName("LogViewer")
        self.content_viewer.setReadOnly(True)
        self.content_viewer.setPlaceholderText("Nội dung chi tiết của mục Clipboard...")

        actions_row = QHBoxLayout()
        actions_row.setSpacing(6)

        self.btn_paste = QPushButton("Chèn vào ứng dụng")
        self.btn_paste.setObjectName("PrimaryButton")
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_copy = QPushButton("Sao chép")
        self.btn_copy.setObjectName("SecondaryButton")

        self.btn_pin = QPushButton("Ghim")
        self.btn_pin.setObjectName("SecondaryButton")

        self.btn_delete = QPushButton("Xóa")
        self.btn_delete.setObjectName("DangerOutlineButton")

        actions_row.addWidget(self.btn_paste)
        actions_row.addWidget(self.btn_copy)
        actions_row.addWidget(self.btn_pin)
        actions_row.addWidget(self.btn_delete)
        actions_row.addStretch(1)

        d_lay.addLayout(meta_row)
        d_lay.addWidget(self.content_viewer, 1)
        d_lay.addLayout(actions_row)

        body.addWidget(self.list_widget, 0)
        body.addWidget(detail_card, 1)
        layout.addLayout(body, 1)

        # --- 3. Thanh trạng thái & Dọn dẹp dưới cùng ---
        footer = QHBoxLayout()
        footer.setSpacing(6)

        self.lbl_summary = QLabel("Đã lưu: 0 mục")
        self.lbl_summary.setProperty("muted", True)

        self.btn_clear_unpinned = QPushButton("Xóa mục thường")
        self.btn_clear_unpinned.setObjectName("SecondaryButton")

        self.btn_clear_all = QPushButton("Xóa toàn bộ")
        self.btn_clear_all.setObjectName("DangerOutlineButton")

        footer.addWidget(self.lbl_summary, 1)
        footer.addWidget(self.btn_clear_unpinned, 0)
        footer.addWidget(self.btn_clear_all, 0)
        layout.addLayout(footer)

    def _connect_signals(self) -> None:
        self.btn_opt_in_enable.clicked.connect(lambda: self._set_opt_in(True))
        self.opt_in_switch.toggled.connect(self._set_opt_in)
        self.btn_pause.clicked.connect(self._toggle_pause)
        self.controller.config_changed.connect(self._sync_config_ui)

        self.search_edit.textChanged.connect(lambda _t: self.reload_items(keep_selection=True))
        self.search_edit.returnPressed.connect(self._on_paste_clicked)
        self.combo_filter.currentIndexChanged.connect(lambda _i: self.reload_items(keep_selection=False))

        self.list_widget.currentItemChanged.connect(self._on_selection_changed)
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._on_paste_clicked())
        self.combo_item_cat.currentIndexChanged.connect(self._on_change_item_category)

        self.btn_paste.clicked.connect(self._on_paste_clicked)
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        self.btn_pin.clicked.connect(self._on_pin_clicked)
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        self.btn_clear_unpinned.clicked.connect(lambda: self._clear_history(keep_pinned=True))
        self.btn_clear_all.clicked.connect(lambda: self._clear_history(keep_pinned=False))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._selected_id is not None:
            self._on_paste_clicked()
            event.accept()
            return
        super().keyPressEvent(event)

    def _sync_config_ui(self, cfg: AppConfig) -> None:
        self.opt_in_switch.setCheckedSilent(cfg.clipboard_enabled)
        self.opt_in_banner.setVisible(not cfg.clipboard_enabled)
        self.btn_pause.setEnabled(cfg.clipboard_enabled)
        if cfg.clipboard_paused:
            self.btn_pause.setText("Tiếp tục lưu")
            self.btn_pause.setObjectName("DangerOutlineButton")
        else:
            self.btn_pause.setText("Tạm dừng")
            self.btn_pause.setObjectName("SecondaryButton")
        self.btn_pause.style().unpolish(self.btn_pause)
        self.btn_pause.style().polish(self.btn_pause)
        self._update_summary_label()

    def _set_opt_in(self, enabled: bool) -> None:
        cfg = self.controller.config
        if cfg.clipboard_enabled != enabled:
            cfg.clipboard_enabled = bool(enabled)
            if not enabled:
                cfg.clipboard_paused = False
            self.controller.update_config(cfg)

    def _toggle_pause(self) -> None:
        cfg = self.controller.config
        cfg.clipboard_paused = not cfg.clipboard_paused
        self.controller.update_config(cfg)

    def _update_summary_label(self) -> None:
        cfg = self.controller.config
        total = self.service.count_items()
        state = (
            "Đang tạm dừng"
            if (cfg.clipboard_enabled and cfg.clipboard_paused)
            else ("Đang bật" if cfg.clipboard_enabled else "Đang tắt (Opt-in)")
        )
        self.lbl_summary.setText(
            f"{state} · Đã lưu: {total}/{cfg.clipboard_max_items} mục · Hạn: {cfg.clipboard_retention_days} ngày"
        )

    def reload_items(self, keep_selection: bool = True) -> None:
        prev_id = self._selected_id if keep_selection else None
        cat_filter = self.combo_filter.currentData() or "all"
        items = self.service.list_items(
            query=self.search_edit.text(),
            category_filter=cat_filter,
        )

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        restore_row = 0
        for idx, entry in enumerate(items):
            one_line = " ".join(entry.content.splitlines()).strip()
            if len(one_line) > 42:
                one_line = one_line[:40] + "…"
            pin_tag = "[GHIM] " if entry.pinned else ""
            cat_tag = f"{CATEGORY_BADGES.get(entry.category, '')} " if CATEGORY_BADGES.get(entry.category) else ""
            item_w = QListWidgetItem(f"{pin_tag}{cat_tag}{one_line}")
            item_w.setData(Qt.ItemDataRole.UserRole, entry.id)
            self.list_widget.addItem(item_w)
            if prev_id is not None and entry.id == prev_id:
                restore_row = idx
        self.list_widget.blockSignals(False)

        if items:
            self.list_widget.setCurrentRow(restore_row)
            self._on_selection_changed(self.list_widget.currentItem(), None)
        else:
            self._selected_id = None
            self._render_detail(None)
        self._update_summary_label()

    def _on_selection_changed(self, current: Optional[QListWidgetItem], _prev) -> None:
        if current is None:
            self._selected_id = None
            self._render_detail(None)
            return
        entry_id = int(current.data(Qt.ItemDataRole.UserRole))
        self._selected_id = entry_id
        self._render_detail(self.service.get_item(entry_id))

    def _render_detail(self, entry: Optional[ClipboardEntry]) -> None:
        has_entry = entry is not None
        self.btn_paste.setEnabled(has_entry)
        self.btn_copy.setEnabled(has_entry)
        self.btn_pin.setEnabled(has_entry)
        self.btn_delete.setEnabled(has_entry)
        self.combo_item_cat.setEnabled(has_entry)

        if entry is None:
            self.lbl_meta.setText("Chưa có mục Clipboard nào được chọn.")
            self.content_viewer.setPlainText("")
            return

        src_lbl = f" · Nguồn: {entry.source_app}" if entry.source_app else ""
        pin_lbl = "Đã ghim · " if entry.pinned else ""
        self.lbl_meta.setText(
            f"{pin_lbl}{entry.char_count} ký tự{src_lbl} · {entry.updated_at[:19].replace('T', ' ')}"
        )
        self.content_viewer.setPlainText(entry.content)
        self.btn_pin.setText("Bỏ ghim" if entry.pinned else "Ghim")

        self.combo_item_cat.blockSignals(True)
        c_idx = self.combo_item_cat.findData(entry.category)
        if c_idx >= 0:
            self.combo_item_cat.setCurrentIndex(c_idx)
        self.combo_item_cat.blockSignals(False)

    def _on_change_item_category(self) -> None:
        if self._selected_id is None:
            return
        new_cat = self.combo_item_cat.currentData() or "general"
        if self.service.set_category(self._selected_id, new_cat):
            self.reload_items(keep_selection=True)

    def _on_paste_clicked(self) -> None:
        if self._selected_id is None:
            return
        entry = self.service.get_item(self._selected_id)
        if entry is None:
            return
        if self._on_paste_requested is not None and self._on_paste_requested(entry):
            return
        self._copy_entry_safely(entry)

    def _on_copy_clicked(self) -> None:
        if self._selected_id is None:
            return
        entry = self.service.get_item(self._selected_id)
        if entry is not None:
            self._copy_entry_safely(entry)
            self.controller.notification_requested.emit(
                "Clipboard",
                "Đã sao chép mục đã chọn vào Clipboard hệ thống.",
            )

    def _copy_entry_safely(self, entry: ClipboardEntry) -> None:
        clip = QGuiApplication.clipboard()
        if clip is not None:
            with self.service.internal_operation_guard():
                clip.setText(entry.content)

    def _on_pin_clicked(self) -> None:
        if self._selected_id is None:
            return
        self.service.toggle_pinned(self._selected_id)
        self.reload_items(keep_selection=True)

    def _on_delete_clicked(self) -> None:
        if self._selected_id is None:
            return
        if self.service.delete_item(self._selected_id):
            self._selected_id = None
            self.reload_items(keep_selection=False)

    def _clear_history(self, keep_pinned: bool) -> None:
        removed = self.service.clear_all(keep_pinned=keep_pinned)
        self._selected_id = None
        self.reload_items(keep_selection=False)
        self.controller.notification_requested.emit(
            "Đã xóa Clipboard",
            f"Đã xóa {removed} mục lịch sử Clipboard.",
        )
