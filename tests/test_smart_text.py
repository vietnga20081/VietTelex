# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho Mốc 2 – Smart Text Studio (Module A):
- Tạo, sửa, xóa, bật/tắt, tìm kiếm và phân nhóm mẫu văn bản.
- Gõ tắt thực tế đầu-cuối (1 dòng & nhiều dòng) dưới cả chế độ Tiếng Việt và Tiếng Anh,
  đặc biệt kiểm chứng `;report` (hiển thị `;rẻpot` 6 ký tự) không bao giờ xóa lẹm ký tự trước đó!
- Chế độ kích hoạt `space` và `instant`, giới hạn `allowed_apps`, phạm vi `vi_only` / `both`,
  chặn tuyệt đối trong ô mật khẩu (`ES_PASSWORD`) và ứng dụng loại trừ.
- Biến động (`{{date}}`, `{{time}}`, `{{name}}`, `{{custom}}`), hộp thoại nhập biến & hủy hộp thoại.
- Hoàn tác lần bung gần nhất (`undo_last_smart_text_expansion`).
- Import / Export JSON & kiểm thử giao diện `SmartTextPage`.
"""

from datetime import datetime
import os
from pathlib import Path
import time
from typing import Dict, Optional, Set

import pytest
from PySide6.QtWidgets import QApplication

from core.keyboard_service import KeyboardService, VK_SPACE, WM_KEYDOWN
from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.smart_text_service import ExpansionPlan, SmartTextService
from services.startup_service import StartupService
from services.storage_service import StorageService
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


class _SimulatedEditor:
    def __init__(self) -> None:
        self.text = ""

    def apply_send(self, backspaces: int, insert_text: str) -> bool:
        if backspaces > 0:
            self.text = self.text[:-backspaces]
        self.text += insert_text
        return True


def _type_into_hook(svc: KeyboardService, editor: _SimulatedEditor, mods: Set[str], raw_seq: str) -> None:
    char_to_vk = {
        ";": (0xBA, False),
        ":": (0xBA, True),
        "/": (0xBF, False),
        "-": (0xBD, False),
        ".": (0xBE, False),
    }
    for ch in raw_seq:
        if ch == " ":
            suppressed = svc.handle_vk_event(WM_KEYDOWN, VK_SPACE)
            if not suppressed:
                editor.text += " "
            else:
                _drain_worker(svc)
            continue

        if ch in char_to_vk:
            vk, need_shift = char_to_vk[ch]
            if need_shift:
                mods.add("shift")
            else:
                mods.discard("shift")
            suppressed = svc.handle_vk_event(WM_KEYDOWN, vk)
            mods.discard("shift")
            if not suppressed:
                editor.text += ch
            else:
                _drain_worker(svc)
            continue

        if ch.isdigit():
            mods.discard("shift")
            suppressed = svc.handle_vk_event(WM_KEYDOWN, ord(ch))
            if not suppressed:
                editor.text += ch
            else:
                _drain_worker(svc)
            continue

        if ch.isupper():
            mods.add("shift")
        else:
            mods.discard("shift")
        suppressed = svc.handle_vk_event(WM_KEYDOWN, ord(ch.upper()))
        mods.discard("shift")
        if not suppressed:
            editor.text += ch
        else:
            _drain_worker(svc)


def _drain_worker(svc: KeyboardService) -> None:
    deadline = time.time() + 0.5
    while not svc._send_queue.empty() and time.time() < deadline:
        time.sleep(0.005)
    time.sleep(0.015)


def test_crud_search_category_and_import_export_json(tmp_path: Path):
    storage = StorageService(base_dir=tmp_path / "data")
    privacy = PrivacyService(password_focus_detector=lambda: False)
    fixed_now = datetime(2026, 12, 7, 9, 30, 0)
    svc = SmartTextService(storage=storage, privacy=privacy, now_provider=lambda: fixed_now)

    # Bộ mẫu khởi đầu đã có sẵn (;date, ;email, ;sign, ;addr, ;phone, ;report)
    assert len(svc.list_snippets()) >= 6

    # Tạo mẫu mới
    created, err = svc.create_snippet(
        trigger=";chao",
        title="Lời chào khách hàng",
        content="Xin chào {{name}},\nHôm nay là {{date}} ({{time}}).",
        category="Khách hàng",
    )
    assert created is not None and err == ""

    # Chặn tạo từ khóa trùng
    dup, dup_err = svc.create_snippet(trigger=";chao", title="Trùng", content="Nội dung")
    assert dup is None and "đã được sử dụng" in dup_err

    # Tìm kiếm và lọc nhóm
    found = svc.list_snippets(category="Khách hàng", query="khách")
    assert len(found) == 1 and found[0].id == created.id

    # Sửa mẫu
    svc.update_variables({"name": "Nguyễn Văn A"})
    updated, u_err = svc.update_snippet(
        created.id,
        trigger=";chaokh",
        title="Lời chào VIP",
        content="Kính chào {{name}} - Ngày {{date}}",
        category="Khách hàng",
    )
    assert updated is not None and u_err == ""
    assert svc.render_template(updated.content) == "Kính chào Nguyễn Văn A - Ngày 07/12/2026"

    # Xuất ra JSON, xóa mẫu rồi nhập lại
    export_file = tmp_path / "exported_snippets.json"
    ok_exp, _ = svc.export_to_json(export_file)
    assert ok_exp is True and export_file.exists()

    assert svc.delete_snippet(created.id) is True
    assert svc.get_snippet(created.id) is None

    ok_imp, _msg, count = svc.import_from_json(export_file, merge=True)
    assert ok_imp is True and count >= 6
    re_found = svc.list_snippets(query=";chaokh")
    assert len(re_found) == 1 and re_found[0].title == "Lời chào VIP"

    storage.close()


def test_e2e_smart_text_expansion_telex_multiline_guards_and_undo(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    is_pwd = [False]
    cur_exe = ["winword.exe"]
    prompt_reply: list[Optional[Dict[str, str]]] = [{"client": "Tập đoàn Sao Việt"}]

    storage = StorageService(base_dir=tmp_path / "data", logging_service=log_svc)
    privacy = PrivacyService(
        user_excluded_apps=["keepass.exe"],
        password_focus_detector=lambda: is_pwd[0],
    )
    fixed_now = datetime(2026, 12, 7, 14, 15, 0)
    smart_svc = SmartTextService(
        storage=storage,
        privacy=privacy,
        logging_service=log_svc,
        now_provider=lambda: fixed_now,
    )
    smart_svc.update_variables({"name": "Minh Quân", "company": "VietPR", "department": "R&D", "phone": "0912345678"})

    def _fake_prompt(_plan: ExpansionPlan, _defaults: Dict[str, str]) -> Optional[Dict[str, str]]:
        return prompt_reply[0]

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        storage_service=storage,
        privacy_service=privacy,
        smart_text_service=smart_svc,
        variable_prompt_handler=_fake_prompt,
        foreground_exe_resolver=lambda: cur_exe[0],
    )

    editor = _SimulatedEditor()
    mods: Set[str] = set()
    kb = KeyboardService(
        logging_service=log_svc,
        enabled=True,
        text_sender=editor.apply_send,
        modifier_query=lambda: (set(mods), False),
        foreground_hwnd_query=lambda: 7777,
        input_state_manager=coord.input_state,
        on_word_boundary_committed=coord.on_hook_word_boundary,
        on_instant_token_updated=coord.on_hook_instant_token,
    )
    coord.bind_keyboard_service(kb)
    assert kb.start() is True

    try:
        # 1. Gõ tiếng Việt kết hợp bung mẫu `;report` (nhiều dòng + biến hệ thống + biến người dùng)
        #    Lưu ý: trước ';report' có chữ 'Mục: ' — tuyệt đối KHÔNG ĐƯỢC xóa lẹm dấu cách hay dấu ':'!
        _type_into_hook(kb, editor, mods, "Mujc: ;report ")
        assert editor.text.startswith("Mục: BÁO CÁO CÔNG VIỆC NGÀY 07/12/2026\n- Người thực hiện: Minh Quân")
        assert editor.text.endswith(" ")

        # 2. Hoàn tác lần bung cuối -> xóa sạch nội dung báo cáo vừa chèn và trả lại từ khóa trước khi bung!
        assert coord.undo_last_smart_text_expansion() is True
        _drain_worker(kb)
        assert editor.text == "Mục: ;rẻpot"

        # 3. Kiểm tra chặn bung trong ô mật khẩu (ES_PASSWORD = True) -> giữ thô ';date '
        editor.text = ""
        kb.reset_buffer()
        is_pwd[0] = True
        _type_into_hook(kb, editor, mods, ";date ")
        assert editor.text == ";date "
        is_pwd[0] = False

        # 4. Kiểm tra mẫu giới hạn theo ứng dụng (`allowed_apps=['excel.exe']`) và `vi_only`
        smart_svc.create_snippet(
            trigger=";xl",
            title="Mẫu riêng Excel",
            content="TỔNG KẾT BẢNG TÍNH",
            allowed_apps=["excel.exe"],
            ime_scope="vi_only",
        )
        editor.text = ""
        cur_exe[0] = "notepad.exe"
        _type_into_hook(kb, editor, mods, ";xl ")
        assert editor.text == ";xl "  # Không bung trong notepad.exe

        editor.text = ""
        cur_exe[0] = "excel.exe"
        _type_into_hook(kb, editor, mods, ";xl ")
        assert editor.text == "TỔNG KẾT BẢNG TÍNH "

        # 5. Kiểm tra mẫu có biến động tùy chỉnh kích hoạt hộp thoại bất đồng bộ (Đồng ý & Hủy)
        smart_svc.create_snippet(
            trigger=";hd",
            title="Hợp đồng khách hàng",
            content="Đối tác: {{client}}",
            prompt_on_expand=True,
        )
        editor.text = ""
        _type_into_hook(kb, editor, mods, ";hd ")
        # Xử lý tín hiệu QueuedConnection và QTimer 35ms trên luồng UI
        deadline = time.time() + 0.4
        while "Sao Việt" not in editor.text and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        _drain_worker(kb)
        assert editor.text == "Đối tác: Tập đoàn Sao Việt "

        # Trường hợp người dùng nhấn Hủy (Esc) trên hộp thoại biến -> khôi phục nguyên văn ';hd'
        prompt_reply[0] = None
        editor.text = ""
        _type_into_hook(kb, editor, mods, ";hd ")
        deadline = time.time() + 0.4
        while editor.text != ";hd" and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        _drain_worker(kb)
        assert editor.text == ";hd"

        # 6. Kiểm tra chế độ bung tức thì (`smart_text_trigger = 'instant'`)
        cfg = controller.config
        cfg.smart_text_trigger = "instant"
        controller.update_config(cfg)
        editor.text = ""
        _type_into_hook(kb, editor, mods, ";date")
        assert editor.text == "07/12/2026"
    finally:
        kb.stop()
        coord.shutdown()
        controller.shutdown()


def test_smart_text_studio_ui_page_lazy_load_and_interactions(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)
    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        base_data_dir=tmp_path / "data",
    )

    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    idx = win.register_lazy_page(
        "smart_text",
        "Gõ tắt",
        "smart_text",
        lambda: coord.create_smart_text_page(win),
    )
    assert win.is_page_realized(idx) is False

    # Chuyển sang trang Gõ tắt -> nạp trang thực tế
    assert win.switch_to_key("smart_text") is True
    qapp.processEvents()
    page = win.get_realized_page(idx)
    assert page is not None
    assert page.list_widget.count() >= 6

    # Tìm kiếm lọc trực tiếp trên UI
    page.search_edit.setText(";report")
    qapp.processEvents()
    assert page.list_widget.count() == 1
    assert "BÁO CÁO CÔNG VIỆC" in page.preview_box.toPlainText()

    # Tắt rồi bật lại mẫu đang chọn bằng nút trên UI
    page.btn_toggle_item.click()
    qapp.processEvents()
    assert "[TẮT]" in page.list_widget.item(0).text()
    page.btn_toggle_item.click()
    qapp.processEvents()
    assert "[TẮT]" not in page.list_widget.item(0).text()

    win.request_force_quit()
    coord.shutdown()
    qapp.processEvents()
