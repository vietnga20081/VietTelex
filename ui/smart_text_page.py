# -*- coding: utf-8 -*-
"""
Giao diện Smart Text Studio (Mốc 2 - Module A):
- SmartTextPage: Quản lý danh sách mẫu, tìm kiếm, lọc theo nhóm, xem trước kết quả thay biến,
  tạo/sửa/xóa/bật-tắt mẫu, quản lý biến mặc định, hoàn tác lần bung cuối, Import/Export JSON, Sao lưu/Phục hồi.
- SnippetEditorDialog: Hộp thoại tạo và chỉnh sửa mẫu nhiều dòng kèm nút chèn nhanh biến `{{...}}`.
- VariablesManagerDialog: Quản lý giá trị mặc định cho biến động và thêm biến tùy chỉnh.
- VariablePromptDialog: Hộp thoại nổi gọn nhẹ hỏi giá trị biến khi kích hoạt mẫu có biến động.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from services.smart_text_service import SnippetItem, SmartTextService
from ui.widgets import FluentToggleSwitch
from viettelex_app.controller import AppController


class SnippetEditorDialog(QDialog):
    """Hộp thoại tạo mới hoặc chỉnh sửa mẫu gõ tắt Smart Text."""

    QUICK_VARS = ("date", "time", "name", "company", "department", "phone")

    def __init__(
        self,
        categories: List[str],
        existing: Optional[SnippetItem] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Chỉnh sửa mẫu gõ tắt" if existing else "Tạo mẫu gõ tắt mới")
        self.setMinimumSize(460, 410)
        self._existing = existing
        self._build_ui(categories)
        if existing is not None:
            self._populate(existing)

    def _build_ui(self, categories: List[str]) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.edit_trigger = QLineEdit()
        self.edit_trigger.setPlaceholderText("Ví dụ: ;email, ;sign, ;baocao")

        self.edit_title = QLineEdit()
        self.edit_title.setPlaceholderText("Tên gợi nhớ của mẫu")

        self.combo_category = QComboBox()
        self.combo_category.setEditable(True)
        for cat in categories:
            self.combo_category.addItem(cat)

        self.combo_scope = QComboBox()
        self.combo_scope.addItem("Cả Tiếng Việt & Tiếng Anh", userData="both")
        self.combo_scope.addItem("Chỉ khi bật Tiếng Việt", userData="vi_only")

        self.edit_apps = QLineEdit()
        self.edit_apps.setPlaceholderText("Để trống = mọi ứng dụng (vd: WINWORD.EXE, chrome.exe)")

        form.addRow("Từ khóa tắt:", self.edit_trigger)
        form.addRow("Tiêu đề:", self.edit_title)
        form.addRow("Nhóm:", self.combo_category)
        form.addRow("Phạm vi gõ:", self.combo_scope)
        form.addRow("Ứng dụng (.exe):", self.edit_apps)
        lay.addLayout(form)

        # Hàng nút chèn nhanh biến động
        var_bar = QHBoxLayout()
        var_bar.setSpacing(4)
        var_lbl = QLabel("Chèn biến:")
        var_lbl.setProperty("muted", True)
        var_bar.addWidget(var_lbl)
        for vname in self.QUICK_VARS:
            btn = QPushButton(f"{{{{{vname}}}}}")
            btn.setObjectName("SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, vn=vname: self._insert_var_tag(vn))
            var_bar.addWidget(btn)
        var_bar.addStretch(1)
        lay.addLayout(var_bar)

        self.edit_content = QPlainTextEdit()
        self.edit_content.setPlaceholderText(
            "Nhập nội dung văn bản (hỗ trợ nhiều dòng, tiếng Việt Unicode và biến {{custom_field}})..."
        )
        lay.addWidget(self.edit_content, 1)

        opts_row = QHBoxLayout()
        self.chk_enabled = QCheckBox("Kích hoạt mẫu này")
        self.chk_enabled.setChecked(True)
        self.chk_prompt = QCheckBox("Hỏi nhập biến mỗi khi bung")
        opts_row.addWidget(self.chk_enabled)
        opts_row.addWidget(self.chk_prompt)
        opts_row.addStretch(1)
        lay.addLayout(opts_row)

        self.err_label = QLabel("")
        self.err_label.setStyleSheet("color: #DC2626; font-size: 11px; font-weight: 600;")
        self.err_label.setVisible(False)
        lay.addWidget(self.err_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Hủy")
        self.btn_cancel.setObjectName("SecondaryButton")
        self.btn_save = QPushButton("Lưu mẫu")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self._on_accept)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        lay.addLayout(btn_row)

    def _insert_var_tag(self, var_name: str) -> None:
        self.edit_content.insertPlainText(f"{{{{{var_name}}}}}")
        self.edit_content.setFocus()

    def _populate(self, item: SnippetItem) -> None:
        self.edit_trigger.setText(item.trigger)
        self.edit_title.setText(item.title)
        self.combo_category.setCurrentText(item.category)
        idx = self.combo_scope.findData(item.ime_scope)
        if idx >= 0:
            self.combo_scope.setCurrentIndex(idx)
        self.edit_apps.setText(", ".join(item.allowed_apps))
        self.edit_content.setPlainText(item.content)
        self.chk_enabled.setChecked(item.enabled)
        self.chk_prompt.setChecked(item.prompt_on_expand)

    def _on_accept(self) -> None:
        trig = self.edit_trigger.text().strip()
        body = self.edit_content.toPlainText()
        if len(trig) < 2 or any(c.isspace() for c in trig):
            self.err_label.setText("Từ khóa phải từ 2–32 ký tự và không chứa khoảng trắng.")
            self.err_label.setVisible(True)
            return
        if not body.strip():
            self.err_label.setText("Nội dung mẫu văn bản không được để trống.")
            self.err_label.setVisible(True)
            return
        self.accept()

    def get_form_values(self) -> dict:
        apps_raw = self.edit_apps.text().strip()
        apps = [a.strip() for a in apps_raw.split(",") if a.strip()] if apps_raw else []
        return {
            "trigger": self.edit_trigger.text().strip(),
            "title": self.edit_title.text().strip() or self.edit_trigger.text().strip(),
            "category": self.combo_category.currentText().strip() or "Chung",
            "ime_scope": self.combo_scope.currentData() or "both",
            "allowed_apps": apps,
            "content": self.edit_content.toPlainText(),
            "enabled": self.chk_enabled.isChecked(),
            "prompt_on_expand": self.chk_prompt.isChecked(),
        }


class VariablesManagerDialog(QDialog):
    """Hộp thoại quản lý giá trị mặc định cho các biến động `{{name}}`, `{{company}}`, `{{custom}}`."""

    def __init__(self, initial_vars: Dict[str, str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Quản lý Biến động Mặc định")
        self.setMinimumSize(430, 350)
        self._rows: List[tuple[QLineEdit, QLineEdit, QWidget]] = []
        self._build_ui(initial_vars)

    def _build_ui(self, initial_vars: Dict[str, str]) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        hint = QLabel(
            "Các biến hệ thống {{date}}, {{time}}, {{datetime}}, {{year}} được tính tự động. "
            "Thiết lập giá trị mặc định cho các biến cá nhân bên dưới:"
        )
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        lay.addWidget(hint)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        self.rows_lay = QVBoxLayout(container)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(6)
        self.rows_lay.addStretch(1)
        scroll.setWidget(container)
        lay.addWidget(scroll, 1)

        for k, v in initial_vars.items():
            self._add_var_row(k, v)

        footer = QHBoxLayout()
        self.btn_add = QPushButton("+ Thêm biến")
        self.btn_add.setObjectName("SecondaryButton")
        self.btn_add.clicked.connect(lambda: self._add_var_row("", ""))

        self.btn_cancel = QPushButton("Hủy")
        self.btn_cancel.setObjectName("SecondaryButton")
        self.btn_save = QPushButton("Lưu biến")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self.accept)

        footer.addWidget(self.btn_add)
        footer.addStretch(1)
        footer.addWidget(self.btn_cancel)
        footer.addWidget(self.btn_save)
        lay.addLayout(footer)

    def _add_var_row(self, key_text: str, val_text: str) -> None:
        row_w = QWidget()
        rl = QHBoxLayout(row_w)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)

        k_edit = QLineEdit(key_text)
        k_edit.setPlaceholderText("tên_biến")
        k_edit.setFixedWidth(120)
        v_edit = QLineEdit(val_text)
        v_edit.setPlaceholderText("Giá trị mặc định...")
        del_btn = QPushButton("✕")
        del_btn.setObjectName("DangerOutlineButton")
        del_btn.setFixedWidth(30)

        def _remove():
            self._rows = [r for r in self._rows if r[2] is not row_w]
            row_w.setParent(None)
            row_w.deleteLater()

        del_btn.clicked.connect(_remove)
        rl.addWidget(k_edit)
        rl.addWidget(v_edit, 1)
        rl.addWidget(del_btn)

        insert_pos = max(0, self.rows_lay.count() - 1)
        self.rows_lay.insertWidget(insert_pos, row_w)
        self._rows.append((k_edit, v_edit, row_w))

    def get_variables(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for k_edit, v_edit, _w in self._rows:
            k = k_edit.text().strip().strip("{}").strip()
            if k:
                result[k] = v_edit.text()
        return result


class VariablePromptDialog(QDialog):
    """Hộp thoại nổi gọn nhẹ yêu cầu nhập thông tin biến khi kích hoạt mẫu có biến động."""

    def __init__(
        self,
        snippet_title: str,
        var_names: List[str],
        defaults: Dict[str, str],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Điền thông tin mẫu: {snippet_title}")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(360)
        self._inputs: Dict[str, QLineEdit] = {}
        self._build_ui(var_names, defaults)

    def _build_ui(self, var_names: List[str], defaults: Dict[str, str]) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        first_input: Optional[QLineEdit] = None
        for name in var_names:
            inp = QLineEdit(defaults.get(name, ""))
            inp.setPlaceholderText(f"Nhập {name}...")
            form.addRow(f"{name}:", inp)
            self._inputs[name] = inp
            if first_input is None:
                first_input = inp
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy (Esc)")
        btn_cancel.setObjectName("SecondaryButton")
        btn_ok = QPushButton("Chèn văn bản (Enter)")
        btn_ok.setObjectName("PrimaryButton")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)

        if first_input is not None:
            first_input.selectAll()
            first_input.setFocus()

    def get_values(self) -> Dict[str, str]:
        return {k: w.text() for k, w in self._inputs.items()}


class SmartTextPage(QWidget):
    """Trang quản lý Smart Text Studio tích hợp trong cửa sổ chính VietTelex."""

    def __init__(
        self,
        controller: AppController,
        smart_text_service: SmartTextService,
        on_undo_requested: Optional[Callable[[], bool]] = None,
        on_backup_requested: Optional[Callable[[Path], bool]] = None,
        on_restore_requested: Optional[Callable[[Path], bool]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.service = smart_text_service
        self._on_undo_requested = on_undo_requested
        self._on_backup_requested = on_backup_requested
        self._on_restore_requested = on_restore_requested
        self._selected_id: Optional[str] = None

        self._build_ui()
        self._connect_signals()
        self.reload_list()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # --- 1. Thanh đầu trang: Bật/Tắt + Tìm kiếm + Lọc nhóm + Tạo mẫu ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.global_switch = FluentToggleSwitch(
            checked=self.controller.config.smart_text_enabled,
            width=42,
            height=22,
        )
        self.global_switch.setToolTip("Bật / Tắt tính năng gõ tắt Smart Text")

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Tìm từ khóa, tiêu đề, nội dung...")

        self.combo_group = QComboBox()
        self.combo_group.setFixedWidth(128)

        self.btn_create = QPushButton("+ Tạo mẫu")
        self.btn_create.setObjectName("PrimaryButton")
        self.btn_create.setCursor(Qt.CursorShape.PointingHandCursor)

        top_bar.addWidget(self.global_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top_bar.addWidget(self.search_edit, 1)
        top_bar.addWidget(self.combo_group, 0)
        top_bar.addWidget(self.btn_create, 0)
        layout.addLayout(top_bar)

        # --- 2. Khung Master-Detail 2 cột ---
        body = QHBoxLayout()
        body.setSpacing(8)

        self.list_widget = QListWidget()
        self.list_widget.setMinimumWidth(185)
        self.list_widget.setMaximumWidth(215)

        detail_card = QFrame()
        detail_card.setProperty("card", True)
        d_lay = QVBoxLayout(detail_card)
        d_lay.setContentsMargins(12, 10, 12, 10)
        d_lay.setSpacing(6)

        self.lbl_detail_title = QLabel("Chọn một mẫu để xem chi tiết")
        self.lbl_detail_title.setProperty("sectionTitle", True)
        self.lbl_detail_title.setWordWrap(True)

        self.lbl_detail_meta = QLabel("")
        self.lbl_detail_meta.setProperty("muted", True)
        self.lbl_detail_meta.setWordWrap(True)

        self.preview_box = QPlainTextEdit()
        self.preview_box.setObjectName("LogViewer")
        self.preview_box.setReadOnly(True)
        self.preview_box.setPlaceholderText("Xem trước nội dung mẫu sau khi thay thế biến...")

        item_actions = QHBoxLayout()
        item_actions.setSpacing(6)
        self.btn_edit = QPushButton("Sửa")
        self.btn_edit.setObjectName("SecondaryButton")
        self.btn_toggle_item = QPushButton("Tắt mẫu")
        self.btn_toggle_item.setObjectName("SecondaryButton")
        self.btn_delete = QPushButton("Xóa")
        self.btn_delete.setObjectName("DangerOutlineButton")

        item_actions.addWidget(self.btn_edit)
        item_actions.addWidget(self.btn_toggle_item)
        item_actions.addWidget(self.btn_delete)
        item_actions.addStretch(1)

        d_lay.addWidget(self.lbl_detail_title)
        d_lay.addWidget(self.lbl_detail_meta)
        d_lay.addWidget(self.preview_box, 1)
        d_lay.addLayout(item_actions)

        body.addWidget(self.list_widget, 0)
        body.addWidget(detail_card, 1)
        layout.addLayout(body, 1)

        # --- 3. Thanh công cụ dưới cùng ---
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(6)

        self.btn_vars = QPushButton("Biến {{...}}")
        self.btn_vars.setObjectName("SecondaryButton")

        self.btn_undo = QPushButton("Hoàn tác")
        self.btn_undo.setObjectName("SecondaryButton")
        self.btn_undo.setToolTip("Hoàn tác lần bung mẫu gần nhất")

        self.btn_import = QPushButton("Nhập JSON")
        self.btn_import.setObjectName("SecondaryButton")

        self.btn_export = QPushButton("Xuất JSON")
        self.btn_export.setObjectName("SecondaryButton")

        self.btn_backup = QPushButton("Sao lưu")
        self.btn_backup.setObjectName("SecondaryButton")

        self.btn_restore = QPushButton("Phục hồi")
        self.btn_restore.setObjectName("SecondaryButton")

        bottom_bar.addWidget(self.btn_vars)
        bottom_bar.addWidget(self.btn_undo)
        bottom_bar.addStretch(1)
        bottom_bar.addWidget(self.btn_import)
        bottom_bar.addWidget(self.btn_export)
        bottom_bar.addWidget(self.btn_backup)
        bottom_bar.addWidget(self.btn_restore)
        layout.addLayout(bottom_bar)

    def _connect_signals(self) -> None:
        self.global_switch.toggled.connect(self._on_global_toggle)
        self.controller.config_changed.connect(
            lambda cfg: self.global_switch.setCheckedSilent(cfg.smart_text_enabled)
        )

        self.search_edit.textChanged.connect(lambda _t: self.reload_list(keep_selection=True))
        self.combo_group.currentIndexChanged.connect(lambda _i: self.reload_list(keep_selection=True))
        self.list_widget.currentItemChanged.connect(self._on_selection_changed)
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._on_edit_clicked())

        self.btn_create.clicked.connect(self._on_create_clicked)
        self.btn_edit.clicked.connect(self._on_edit_clicked)
        self.btn_toggle_item.clicked.connect(self._on_toggle_item_clicked)
        self.btn_delete.clicked.connect(self._on_delete_clicked)

        self.btn_vars.clicked.connect(self._on_manage_variables)
        self.btn_undo.clicked.connect(self._on_undo_clicked)
        self.btn_import.clicked.connect(self._on_import_clicked)
        self.btn_export.clicked.connect(self._on_export_clicked)
        self.btn_backup.clicked.connect(self._on_backup_clicked)
        self.btn_restore.clicked.connect(self._on_restore_clicked)

    def _on_global_toggle(self, checked: bool) -> None:
        cfg = self.controller.config
        if cfg.smart_text_enabled != checked:
            cfg.smart_text_enabled = checked
            self.controller.update_config(cfg)

    def _refresh_category_combo(self) -> None:
        current = self.combo_group.currentText() or "Tất cả"
        self.combo_group.blockSignals(True)
        self.combo_group.clear()
        self.combo_group.addItem("Tất cả")
        for cat in self.service.list_categories():
            self.combo_group.addItem(cat)
        idx = self.combo_group.findText(current)
        self.combo_group.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_group.blockSignals(False)

    def reload_list(self, keep_selection: bool = False) -> None:
        prev_id = self._selected_id if keep_selection else None
        self._refresh_category_combo()

        cat = self.combo_group.currentText()
        query = self.search_edit.text()
        items = self.service.list_snippets(category=cat, query=query)

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        restore_row = 0
        for row_idx, item in enumerate(items):
            prefix = "" if item.enabled else "[TẮT] "
            list_item = QListWidgetItem(f"{prefix}{item.trigger}  —  {item.title}")
            list_item.setData(Qt.ItemDataRole.UserRole, item.id)
            self.list_widget.addItem(list_item)
            if prev_id and item.id == prev_id:
                restore_row = row_idx
        self.list_widget.blockSignals(False)

        if items:
            self.list_widget.setCurrentRow(restore_row)
            self._on_selection_changed(self.list_widget.currentItem(), None)
        else:
            self._selected_id = None
            self._render_detail(None)

    def _on_selection_changed(self, current: Optional[QListWidgetItem], _prev) -> None:
        if current is None:
            self._selected_id = None
            self._render_detail(None)
            return
        sid = current.data(Qt.ItemDataRole.UserRole)
        self._selected_id = sid
        self._render_detail(self.service.get_snippet(sid))

    def _render_detail(self, item: Optional[SnippetItem]) -> None:
        has_item = item is not None
        self.btn_edit.setEnabled(has_item)
        self.btn_toggle_item.setEnabled(has_item)
        self.btn_delete.setEnabled(has_item)

        if item is None:
            self.lbl_detail_title.setText("Chưa chọn mẫu văn bản")
            self.lbl_detail_meta.setText("Nhấn '+ Tạo mẫu' để thêm từ khóa gõ tắt mới.")
            self.preview_box.setPlainText("")
            return

        scope_lbl = "Chỉ Tiếng Việt" if item.ime_scope == "vi_only" else "Việt & Anh"
        apps_lbl = ", ".join(item.allowed_apps) if item.allowed_apps else "Mọi ứng dụng"
        state_lbl = "Đang bật" if item.enabled else "Đang tắt"

        self.lbl_detail_title.setText(f"{item.trigger}  ·  {item.title}")
        self.lbl_detail_meta.setText(
            f"Nhóm: {item.category} | {state_lbl} | Phạm vi: {scope_lbl} | Ứng dụng: {apps_lbl} | Đã dùng: {item.usage_count}"
        )
        self.preview_box.setPlainText(self.service.render_template(item.content))
        self.btn_toggle_item.setText("Tắt mẫu" if item.enabled else "Bật mẫu")

    # ------------------------------------------------------------------
    # Thao tác Nút bấm thật 100%
    # ------------------------------------------------------------------

    def _on_create_clicked(self) -> None:
        dlg = SnippetEditorDialog(self.service.list_categories(), existing=None, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.get_form_values()
            created, err = self.service.create_snippet(**vals)
            if created is None:
                QMessageBox.warning(self, "Không thể tạo mẫu", err)
                return
            self._selected_id = created.id
            self.reload_list(keep_selection=True)
            self.controller.notification_requested.emit("Smart Text", f"Đã tạo mẫu '{created.trigger}'.")

    def _on_edit_clicked(self) -> None:
        if not self._selected_id:
            return
        existing = self.service.get_snippet(self._selected_id)
        if existing is None:
            return
        dlg = SnippetEditorDialog(self.service.list_categories(), existing=existing, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.get_form_values()
            updated, err = self.service.update_snippet(existing.id, **vals)
            if updated is None:
                QMessageBox.warning(self, "Không thể lưu mẫu", err)
                return
            self.reload_list(keep_selection=True)
            self.controller.notification_requested.emit("Smart Text", f"Đã cập nhật '{updated.trigger}'.")

    def _on_toggle_item_clicked(self) -> None:
        if not self._selected_id:
            return
        item = self.service.get_snippet(self._selected_id)
        if item is None:
            return
        self.service.set_snippet_enabled(item.id, not item.enabled)
        self.reload_list(keep_selection=True)

    def _on_delete_clicked(self) -> None:
        if not self._selected_id:
            return
        item = self.service.get_snippet(self._selected_id)
        if item is None:
            return
        if self.service.delete_snippet(item.id):
            self._selected_id = None
            self.reload_list(keep_selection=False)
            self.controller.notification_requested.emit("Smart Text", f"Đã xóa mẫu '{item.trigger}'.")

    def _on_manage_variables(self) -> None:
        dlg = VariablesManagerDialog(self.service.get_variables(), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.service.update_variables(dlg.get_variables())
            self.reload_list(keep_selection=True)
            self.controller.notification_requested.emit("Biến động", "Đã lưu giá trị biến mặc định.")

    def _on_undo_clicked(self) -> None:
        if self._on_undo_requested is not None and self._on_undo_requested():
            self.controller.notification_requested.emit("Hoàn tác", "Đã hoàn tác lần bung mẫu gần nhất.")
        else:
            self.controller.notification_requested.emit("Hoàn tác", "Chưa có lần bung mẫu nào để hoàn tác.")

    def _on_export_clicked(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Xuất mẫu gõ tắt ra JSON",
            "viettelex_snippets.json",
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        ok, msg = self.service.export_to_json(Path(file_path))
        self.controller.notification_requested.emit("Xuất JSON" if ok else "Lỗi Xuất JSON", msg)

    def _on_import_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Nhập mẫu gõ tắt từ JSON",
            "",
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        ok, msg, _cnt = self.service.import_from_json(Path(file_path), merge=True)
        if ok:
            self.reload_list(keep_selection=False)
        self.controller.notification_requested.emit("Nhập JSON" if ok else "Lỗi Nhập JSON", msg)

    def _on_backup_clicked(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Sao lưu dữ liệu VietTelex",
            "viettelex_backup.zip",
            "ZIP Archive (*.zip)",
        )
        if not file_path or self._on_backup_requested is None:
            return
        if self._on_backup_requested(Path(file_path)):
            self.controller.notification_requested.emit("Sao lưu", "Đã tạo gói sao lưu ZIP thành công.")

    def _on_restore_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Phục hồi dữ liệu từ bản sao lưu",
            "",
            "ZIP Archive (*.zip)",
        )
        if not file_path or self._on_restore_requested is None:
            return
        if self._on_restore_requested(Path(file_path)):
            self.service.load()
            self.reload_list(keep_selection=False)
            self.controller.notification_requested.emit("Phục hồi", "Đã khôi phục dữ liệu từ bản sao lưu.")
