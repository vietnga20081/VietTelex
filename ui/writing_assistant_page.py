# -*- coding: utf-8 -*-
"""
Giao diện Vietnamese Writing Assistant (Mốc 5 - Module D):
- Vùng nhập Văn bản gốc (Trước) và Vùng Xem trước kết quả (Sau) đặt song song trực quan.
- Bộ công cụ chuẩn hóa 1 chạm: Định dạng sạch, Unicode NFC, Khoảng trắng, Dấu câu,
  CHỮ HOA, chữ thường, Title Case, Bỏ dấu tiếng Việt.
- Kiểm tra chính tả & lỗi gõ tiếng Việt offline: liệt kê từng đề xuất kèm hộp kiểm (checkbox)
  cho phép người dùng chọn chấp nhận hoặc từ chối từng đề xuất; bản xem trước cập nhật tức thì.
- Khi người dùng bấm 'Từ chối', dữ liệu gốc được giữ nguyên vẹn 100%.
- Hỗ trợ 'Áp dụng', 'Sao chép kết quả' và 'Chèn vào ứng dụng' ngoài luồng nhập liệu.
"""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from services.text_processing_service import TextProcessingService, TextSuggestion
from viettelex_app.controller import AppController


class AsyncAITaskThread(QThread):
    """Luồng chạy AI bất đồng bộ tách biệt hoàn toàn khỏi luồng UI và luồng Keyboard Hook."""

    completed = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        service: TextProcessingService,
        source_text: str,
        ai_enabled: bool,
        user_consent: bool,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._service = service
        self._source_text = source_text
        self._ai_enabled = ai_enabled
        self._user_consent = user_consent

    def run(self) -> None:
        try:
            out = self._service.run_ai_enhancement(
                self._source_text,
                ai_feature_enabled=self._ai_enabled,
                explicit_user_consent=self._user_consent,
            )
            self.completed.emit(out)
        except Exception as exc:
            self.failed.emit(str(exc))


class WritingAssistantPage(QWidget):
    """Trang công cụ biên tập, chuẩn hóa Unicode và kiểm tra lỗi văn bản tiếng Việt."""

    def __init__(
        self,
        controller: AppController,
        text_service: TextProcessingService,
        on_copy_safe: Optional[Callable[[str], None]] = None,
        on_insert_to_app: Optional[Callable[[str], bool]] = None,
        on_operation_applied: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.service = text_service
        self._on_copy_safe = on_copy_safe
        self._on_insert_to_app = on_insert_to_app
        self._on_operation_applied = on_operation_applied

        self._current_suggestions: List[TextSuggestion] = []
        self._has_pending_preview: bool = False

        self._build_ui()
        self._connect_signals()
        self._update_stats()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(6)

        # --- 1. Thanh công cụ Hàng 1: Chuẩn hóa & Kiểm tra lỗi ---
        row1 = QHBoxLayout()
        row1.setSpacing(5)

        self.btn_check_spell = QPushButton("Kiểm tra lỗi")
        self.btn_check_spell.setObjectName("PrimaryButton")
        self.btn_check_spell.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_clean_all = QPushButton("Định dạng sạch")
        self.btn_clean_all.setObjectName("SecondaryButton")

        self.btn_nfc = QPushButton("Chuẩn NFC")
        self.btn_nfc.setObjectName("SecondaryButton")

        self.btn_whitespace = QPushButton("Khoảng trắng")
        self.btn_whitespace.setObjectName("SecondaryButton")

        self.btn_punct = QPushButton("Dấu câu")
        self.btn_punct.setObjectName("SecondaryButton")

        for b in (
            self.btn_check_spell,
            self.btn_clean_all,
            self.btn_nfc,
            self.btn_whitespace,
            self.btn_punct,
        ):
            row1.addWidget(b)
        row1.addStretch(1)
        layout.addLayout(row1)

        # --- 2. Thanh công cụ Hàng 2: Kiểu chữ & Bỏ dấu ---
        row2 = QHBoxLayout()
        row2.setSpacing(5)

        self.btn_upper = QPushButton("CHỮ HOA")
        self.btn_upper.setObjectName("SecondaryButton")

        self.btn_lower = QPushButton("chữ thường")
        self.btn_lower.setObjectName("SecondaryButton")

        self.btn_title = QPushButton("Title Case")
        self.btn_title.setObjectName("SecondaryButton")

        self.btn_no_accent = QPushButton("Bỏ dấu")
        self.btn_no_accent.setObjectName("SecondaryButton")

        self.btn_load_clip = QPushButton("Lấy từ Clipboard")
        self.btn_load_clip.setObjectName("SecondaryButton")

        for b in (
            self.btn_upper,
            self.btn_lower,
            self.btn_title,
            self.btn_no_accent,
        ):
            row2.addWidget(b)
        row2.addStretch(1)
        row2.addWidget(self.btn_load_clip)
        layout.addLayout(row2)

        # --- 3. Khung So sánh Trước / Sau (2 cột) ---
        compare_row = QHBoxLayout()
        compare_row.setSpacing(8)

        left_card = QFrame()
        left_card.setProperty("card", True)
        l_lay = QVBoxLayout(left_card)
        l_lay.setContentsMargins(10, 8, 10, 8)
        l_lay.setSpacing(4)
        lbl_before = QLabel("Văn bản gốc (Trước)")
        lbl_before.setProperty("cardValue", True)
        self.input_editor = QPlainTextEdit()
        self.input_editor.setPlaceholderText("Nhập hoặc dán đoạn văn bản tiếng Việt cần kiểm tra / xử lý...")
        l_lay.addWidget(lbl_before)
        l_lay.addWidget(self.input_editor, 1)

        right_card = QFrame()
        right_card.setProperty("card", True)
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(10, 8, 10, 8)
        r_lay.setSpacing(4)

        preview_hdr = QHBoxLayout()
        self.lbl_after = QLabel("Xem trước kết quả (Sau)")
        self.lbl_after.setProperty("cardValue", True)
        self.lbl_suggestion_count = QLabel("")
        self.lbl_suggestion_count.setProperty("muted", True)
        preview_hdr.addWidget(self.lbl_after, 1)
        preview_hdr.addWidget(self.lbl_suggestion_count, 0)

        self.preview_editor = QPlainTextEdit()
        self.preview_editor.setObjectName("LogViewer")
        self.preview_editor.setReadOnly(True)
        self.preview_editor.setPlaceholderText("Kết quả xem trước sẽ hiển thị tại đây (chưa làm đổi bản gốc)...")

        # Danh sách đề xuất sửa chính tả / lỗi gõ có thể tích chọn từng mục
        self.suggestions_list = QListWidget()
        self.suggestions_list.setMaximumHeight(92)
        self.suggestions_list.setVisible(False)

        r_lay.addLayout(preview_hdr)
        r_lay.addWidget(self.preview_editor, 1)
        r_lay.addWidget(self.suggestions_list, 0)

        compare_row.addWidget(left_card, 1)
        compare_row.addWidget(right_card, 1)
        layout.addLayout(compare_row, 1)

        # --- 4. Thanh hành động dưới cùng: Chấp nhận / Từ chối / Sao chép / Chèn ---
        footer = QHBoxLayout()
        footer.setSpacing(6)

        self.lbl_stats = QLabel("Gốc: 0 từ (0 ký tự)")
        self.lbl_stats.setProperty("muted", True)

        self.btn_reject = QPushButton("Từ chối")
        self.btn_reject.setObjectName("DangerOutlineButton")
        self.btn_reject.setEnabled(False)

        self.btn_accept = QPushButton("Chấp nhận thay đổi")
        self.btn_accept.setObjectName("PrimaryButton")
        self.btn_accept.setEnabled(False)

        self.btn_copy_result = QPushButton("Sao chép")
        self.btn_copy_result.setObjectName("SecondaryButton")

        self.btn_insert_app = QPushButton("Chèn vào App")
        self.btn_insert_app.setObjectName("SecondaryButton")

        footer.addWidget(self.lbl_stats, 1)
        footer.addWidget(self.btn_reject, 0)
        footer.addWidget(self.btn_accept, 0)
        footer.addWidget(self.btn_copy_result, 0)
        footer.addWidget(self.btn_insert_app, 0)
        layout.addLayout(footer)

    def _connect_signals(self) -> None:
        self.input_editor.textChanged.connect(self._update_stats)

        self.btn_check_spell.clicked.connect(self.run_spell_and_typo_check)
        self.btn_clean_all.clicked.connect(
            lambda: self._preview_transform("clean_all", self.service.clean_and_format_document)
        )
        self.btn_nfc.clicked.connect(
            lambda: self._preview_transform("nfc", self.service.normalize_unicode_nfc)
        )
        self.btn_whitespace.clicked.connect(
            lambda: self._preview_transform("whitespace", self.service.normalize_whitespace)
        )
        self.btn_punct.clicked.connect(
            lambda: self._preview_transform("punctuation", self.service.normalize_punctuation)
        )
        self.btn_upper.clicked.connect(
            lambda: self._preview_transform("uppercase", self.service.to_uppercase)
        )
        self.btn_lower.clicked.connect(
            lambda: self._preview_transform("lowercase", self.service.to_lowercase)
        )
        self.btn_title.clicked.connect(
            lambda: self._preview_transform("title_case", self.service.to_title_case)
        )
        self.btn_no_accent.clicked.connect(
            lambda: self._preview_transform("remove_diacritics", self.service.remove_vietnamese_diacritics)
        )

        self.suggestions_list.itemChanged.connect(lambda _it: self._recompute_suggestion_preview())
        self.btn_load_clip.clicked.connect(self._on_load_from_clipboard)
        self.btn_reject.clicked.connect(self.reject_changes)
        self.btn_accept.clicked.connect(self.accept_changes)
        self.btn_copy_result.clicked.connect(self._on_copy_clicked)
        self.btn_insert_app.clicked.connect(self._on_insert_clicked)

    # ------------------------------------------------------------------
    # Xử lý Xem trước, Chấp nhận & Từ chối thay đổi
    # ------------------------------------------------------------------

    def _preview_transform(self, op_name: str, fn: Callable[[str], str]) -> None:
        src = self.input_editor.toPlainText()
        self._current_suggestions = []
        self.suggestions_list.setVisible(False)
        self.lbl_suggestion_count.setText("")

        transformed = fn(src)
        self.preview_editor.setPlainText(transformed)
        self._has_pending_preview = True
        self.btn_accept.setEnabled(True)
        self.btn_reject.setEnabled(True)
        self._update_stats()
        if self._on_operation_applied is not None:
            self._on_operation_applied(op_name)

    def run_spell_and_typo_check(self) -> List[TextSuggestion]:
        src = self.input_editor.toPlainText()
        suggestions = self.service.analyze_text(src)
        self._current_suggestions = suggestions

        self.suggestions_list.blockSignals(True)
        self.suggestions_list.clear()
        for idx, sug in enumerate(suggestions):
            item = QListWidgetItem(f"'{sug.original}'  →  '{sug.replacement}'  ({sug.reason})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, idx)
            self.suggestions_list.addItem(item)
        self.suggestions_list.blockSignals(False)

        if suggestions:
            self.suggestions_list.setVisible(True)
            self.lbl_suggestion_count.setText(f"{len(suggestions)} đề xuất")
            self._recompute_suggestion_preview()
        else:
            self.suggestions_list.setVisible(False)
            self.lbl_suggestion_count.setText("Không phát hiện lỗi")
            self.preview_editor.setPlainText(self.service.normalize_unicode_nfc(src))

        self._has_pending_preview = True
        self.btn_accept.setEnabled(True)
        self.btn_reject.setEnabled(True)
        self._update_stats()
        return suggestions

    def _recompute_suggestion_preview(self) -> None:
        src = self.input_editor.toPlainText()
        accepted: List[TextSuggestion] = []
        for row in range(self.suggestions_list.count()):
            it = self.suggestions_list.item(row)
            if it is not None and it.checkState() == Qt.CheckState.Checked:
                idx = int(it.data(Qt.ItemDataRole.UserRole))
                if 0 <= idx < len(self._current_suggestions):
                    accepted.append(self._current_suggestions[idx])

        preview = self.service.apply_selected_suggestions(src, accepted)
        self.preview_editor.setPlainText(preview)
        self.lbl_suggestion_count.setText(f"Chọn {len(accepted)}/{len(self._current_suggestions)} đề xuất")
        self._update_stats()

    def accept_changes(self) -> None:
        """Áp dụng bản xem trước sang ô Văn bản gốc theo xác nhận của người dùng."""
        if not self._has_pending_preview:
            return
        new_text = self.preview_editor.toPlainText()
        self.input_editor.setPlainText(new_text)
        self._clear_preview_state()
        self.controller.notification_requested.emit(
            "Writing Assistant",
            "Đã áp dụng thay đổi vào văn bản.",
        )

    def reject_changes(self) -> None:
        """Từ chối thay đổi — cam kết giữ nguyên 100% nội dung trong ô Văn bản gốc."""
        self._clear_preview_state()

    def _clear_preview_state(self) -> None:
        self._current_suggestions = []
        self._has_pending_preview = False
        self.suggestions_list.clear()
        self.suggestions_list.setVisible(False)
        self.preview_editor.setPlainText("")
        self.lbl_suggestion_count.setText("")
        self.btn_accept.setEnabled(False)
        self.btn_reject.setEnabled(False)
        self._update_stats()

    def _effective_output_text(self) -> str:
        if self._has_pending_preview:
            return self.preview_editor.toPlainText()
        return self.input_editor.toPlainText()

    def _on_load_from_clipboard(self) -> None:
        clip = QGuiApplication.clipboard()
        if clip is not None and clip.text():
            self.input_editor.setPlainText(clip.text())

    def _on_copy_clicked(self) -> None:
        text = self._effective_output_text()
        if not text:
            return
        if self._on_copy_safe is not None:
            self._on_copy_safe(text)
        else:
            clip = QGuiApplication.clipboard()
            if clip is not None:
                clip.setText(text)
        self.controller.notification_requested.emit(
            "Writing Assistant",
            "Đã sao chép văn bản vào Clipboard.",
        )

    def _on_insert_clicked(self) -> None:
        text = self._effective_output_text()
        if not text:
            return
        if self._on_insert_to_app is not None and self._on_insert_to_app(text):
            return
        self._on_copy_clicked()

    def _update_stats(self) -> None:
        src = self.input_editor.toPlainText()
        src_words = len(src.split()) if src.strip() else 0
        if self._has_pending_preview:
            prv = self.preview_editor.toPlainText()
            prv_words = len(prv.split()) if prv.strip() else 0
            self.lbl_stats.setText(
                f"Gốc: {src_words} từ ({len(src)} kt)  →  Sau: {prv_words} từ ({len(prv)} kt)"
            )
        else:
            self.lbl_stats.setText(f"Gốc: {src_words} từ ({len(src)} ký tự)")
