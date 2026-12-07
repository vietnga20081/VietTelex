# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho Mốc 5 – Vietnamese Writing Assistant (Module D):
- Chuẩn hóa Unicode NFC từ chuỗi tổ hợp rời NFD.
- Chuyển CHỮ HOA, chữ thường, Title Case, Bỏ dấu tiếng Việt.
- Chuẩn hóa khoảng trắng và dấu câu chuẩn văn bản tiếng Việt.
- Kiểm tra chính tả, quy tắc ghép phụ âm đầu (ng/ngh, g/gh, c/k), từ viết tắt và khôi phục gõ quên bật Telex.
- Cổng bảo vệ AIProviderAdapter (chặn tuyệt đối khi chưa bật AI hoặc chưa có sự đồng ý rõ ràng).
- Giao diện `WritingAssistantPage`: xem trước Trước/Sau, chọn từng đề xuất, và đảm bảo không làm
  thay đổi dữ liệu gốc khi người dùng bấm 'Từ chối'.
"""

import os
from pathlib import Path
import unicodedata

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.startup_service import StartupService
from services.text_processing_service import (
    ConsentRequiredError,
    TextProcessingService,
)
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_unicode_nfc_casing_diacritics_and_whitespace_punctuation():
    svc = TextProcessingService()

    # 1. NFD (tổ hợp dấu rời) -> NFC dựng sẵn
    nfd_input = unicodedata.normalize("NFD", "Tiếng Việt Đậm Đà")
    assert not unicodedata.is_normalized("NFC", nfd_input)
    nfc_out = svc.normalize_unicode_nfc(nfd_input)
    assert unicodedata.is_normalized("NFC", nfc_out)
    assert nfc_out == "Tiếng Việt Đậm Đà"
    assert len(nfc_out) == len("Tiếng Việt Đậm Đà")

    # 2. Chuyển Hoa / Thường / Title Case
    assert svc.to_uppercase("tiếng việt đắk lắk") == "TIẾNG VIỆT ĐẮK LẮK"
    assert svc.to_lowercase("TIẾNG VIỆT ĐẮK LẮK") == "tiếng việt đắk lắk"
    assert svc.to_title_case("nguyễn văn đặng hoàng") == "Nguyễn Văn Đặng Hoàng"

    # 3. Bỏ dấu tiếng Việt (giữ nguyên hoa/thường và Đ/đ -> D/d)
    assert svc.remove_vietnamese_diacritics("Đường Đến Ngày Vinh Quang") == "Duong Den Ngay Vinh Quang"

    # 4. Chuẩn hóa khoảng trắng & dấu câu + viết hoa đầu câu
    messy = "   xin   chào ,việt nam !hôm nay   trời đẹp ( nắng ấm ) .\n\n\n\ncảm ơn   bạn .  "
    cleaned = svc.clean_and_format_document(messy)
    assert cleaned == "Xin chào, việt nam! Hôm nay trời đẹp (nắng ấm).\n\nCảm ơn bạn."


def test_offline_vietnamese_spelling_orthography_and_telex_recovery():
    svc = TextProcessingService()
    sample = "Chúng tôi cần sử lý và bổ xung tài liệu ko chậm trễ để ngỉ ngơi tại vieetj nam,nhé."
    suggestions = svc.analyze_text(sample)

    by_orig = {s.original: s.replacement for s in suggestions}
    assert by_orig["sử lý"] == "xử lý"
    assert by_orig["bổ xung"] == "bổ sung"
    assert by_orig["ko"] == "không"
    assert by_orig["ngỉ"] == "nghỉ"
    assert by_orig["vieetj"] == "việt"
    assert by_orig[",n"] == ", n"

    # Áp dụng toàn bộ đề xuất
    fixed = svc.apply_selected_suggestions(sample, suggestions)
    assert fixed == "Chúng tôi cần xử lý và bổ sung tài liệu không chậm trễ để nghỉ ngơi tại việt nam, nhé."

    # Các từ tiếng Anh chuẩn không bị nhận diện nhầm
    en_suggestions = svc.analyze_text("Windows status error focus telex tools")
    assert en_suggestions == []


def test_ai_provider_consent_gate():
    calls = []

    class _MockProvider:
        provider_name = "MockAI"

        def suggest_improvements(self, text: str) -> str:
            calls.append(text)
            return f"[AI] {text}"

    svc = TextProcessingService(ai_provider=_MockProvider())

    # Tắt AI -> chặn tuyệt đối
    with pytest.raises(ConsentRequiredError):
        svc.run_ai_enhancement("Nội dung mật", ai_feature_enabled=False, explicit_user_consent=True)
    assert calls == []

    # Bật AI nhưng chưa có sự đồng ý rõ ràng của người dùng -> chặn tuyệt đối
    with pytest.raises(ConsentRequiredError):
        svc.run_ai_enhancement("Nội dung mật", ai_feature_enabled=True, explicit_user_consent=False)
    assert calls == []

    # Chỉ khi cả hai đều True mới thực thi
    out = svc.run_ai_enhancement("Xin chào", ai_feature_enabled=True, explicit_user_consent=True)
    assert out == "[AI] Xin chào"
    assert calls == ["Xin chào"]


def test_writing_assistant_ui_reject_preserves_original_and_selective_accept(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        base_data_dir=tmp_path / "data",
        attach_system_clipboard=False,
        enable_foreground_monitor=False,
    )

    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    idx = win.register_lazy_page(
        "writing_assistant",
        "Biên tập",
        "assistant",
        lambda: coord.create_writing_assistant_page(win),
    )
    win.switch_to_key("writing_assistant")
    qapp.processEvents()

    page = win.get_realized_page(idx)
    assert page is not None

    original_text = "Cần sử lý và bổ xung ngay."
    page.input_editor.setPlainText(original_text)
    qapp.processEvents()

    # 1. Bấm 'Bỏ dấu' -> xem trước hiện bản không dấu, nhưng bản gốc CHƯA đổi;
    #    khi người dùng bấm 'Từ chối', bản gốc phải giữ nguyên 100%!
    page.btn_no_accent.click()
    qapp.processEvents()
    assert page.preview_editor.toPlainText() == "Can su ly va bo xung ngay."
    assert page.input_editor.toPlainText() == original_text

    page.btn_reject.click()
    qapp.processEvents()
    assert page.input_editor.toPlainText() == original_text
    assert page.preview_editor.toPlainText() == ""

    # 2. Chạy 'Kiểm tra lỗi' -> có 2 đề xuất ('sử lý' và 'bổ xung'); bỏ chọn đề xuất thứ 2 -> chỉ sửa mục 1!
    page.btn_check_spell.click()
    qapp.processEvents()
    assert page.suggestions_list.count() == 2

    second_item = page.suggestions_list.item(1)
    second_item.setCheckState(Qt.CheckState.Unchecked)
    qapp.processEvents()
    assert page.preview_editor.toPlainText() == "Cần xử lý và bổ xung ngay."

    # Bấm 'Chấp nhận thay đổi' -> cập nhật chính xác sang ô văn bản gốc
    page.btn_accept.click()
    qapp.processEvents()
    assert page.input_editor.toPlainText() == "Cần xử lý và bổ xung ngay."

    win.request_force_quit()
    coord.shutdown()
    qapp.processEvents()
