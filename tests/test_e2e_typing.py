# -*- coding: utf-8 -*-
"""
Kiểm thử tích hợp đầu-cuối (End-to-End):
Kết nối trực tiếp `KeyboardService` + `TelexBuffer` thật (`telex_engine.py`)
để mô phỏng gõ văn bản tiếng Việt xen kẽ tiếng Anh, phím Backspace, phím tắt
Ctrl+Shift+V và tổ hợp phím hệ thống trên trình soạn thảo đích.
"""

from pathlib import Path
import time
from typing import Set

from core.keyboard_service import (
    KeyboardService,
    VK_BACK,
    VK_RETURN,
    VK_SPACE,
    WM_KEYDOWN,
    WM_KEYUP,
)
from services.logging_service import LoggingService


class _VirtualEditorTarget:
    """Mô phỏng vùng nhập liệu của Notepad / VS Code / Trình duyệt."""

    def __init__(self) -> None:
        self.text = ""

    def apply_send_input(self, backspaces: int, insert_text: str) -> bool:
        if backspaces > 0:
            self.text = self.text[:-backspaces]
        self.text += insert_text
        return True

    def pass_through_char(self, ch: str) -> None:
        self.text += ch

    def pass_through_backspace(self) -> None:
        self.text = self.text[:-1]


def _type_sequence_through_service(svc: KeyboardService, editor: _VirtualEditorTarget, mods_ref: Set[str], text: str):
    for ch in text:
        if ch == " ":
            suppressed = svc.handle_vk_event(WM_KEYDOWN, VK_SPACE)
            assert suppressed is False
            editor.pass_through_char(" ")
            continue
        if ch == "\n":
            suppressed = svc.handle_vk_event(WM_KEYDOWN, VK_RETURN)
            assert suppressed is False
            editor.pass_through_char("\n")
            continue
        if not ch.isalpha():
            # Ký tự số / dấu câu
            vk = ord(ch.upper()) if ch.isdigit() else 0xBE
            suppressed = svc.handle_vk_event(WM_KEYDOWN, vk)
            assert suppressed is False
            editor.pass_through_char(ch)
            continue

        is_upper = ch.isupper()
        if is_upper:
            mods_ref.add("shift")
        else:
            mods_ref.discard("shift")

        vk = ord(ch.upper())
        suppressed = svc.handle_vk_event(WM_KEYDOWN, vk)
        mods_ref.discard("shift")

        if not suppressed:
            editor.pass_through_char(ch)
        else:
            # Chờ worker đẩy lô SendInput sang editor
            while not svc._send_queue.empty():
                time.sleep(0.005)
            time.sleep(0.01)


def test_end_to_end_vietnamese_and_english_typing(tmp_path: Path):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    editor = _VirtualEditorTarget()
    active_mods: Set[str] = set()

    svc = KeyboardService(
        logging_service=log_svc,
        toggle_hotkey="Ctrl+Shift+V",
        quit_hotkey="Ctrl+Shift+Q",
        enabled=True,
        text_sender=editor.apply_send_input,
        modifier_query=lambda: (set(active_mods), False),
        foreground_hwnd_query=lambda: 5001,
    )
    assert svc.has_engine is True
    assert svc.start() is True

    try:
        # 1. Gõ câu tiếng Việt đầy đủ chữ hoa, chữ thường, dấu mũ/móc, đ/Đ, số
        _type_sequence_through_service(
            svc,
            editor,
            active_mods,
            "Xin chaof Vieetj Nam 2026! DDuwowngf ddi.",
        )
        assert editor.text == "Xin chào Việt Nam 2026! Đường đi."

        # 2. Nhấn Ctrl+Shift+V để chuyển sang chế độ gõ tiếng Anh
        editor.pass_through_char(" ")
        svc.handle_vk_event(WM_KEYDOWN, VK_SPACE)

        active_mods.update({"ctrl", "shift"})
        assert svc.handle_vk_event(WM_KEYDOWN, 0x56) is True
        svc.handle_vk_event(WM_KEYUP, 0x56)
        active_mods.clear()

        # Gõ các từ tiếng Anh có chứa s, f, r, w, aa, ee -> giữ nguyên 100%
        _type_sequence_through_service(svc, editor, active_mods, "Software Windows Express")
        assert editor.text.endswith("Software Windows Express")

        # 3. Nhấn lại Ctrl+Shift+V để bật lại tiếng Việt và kiểm tra xóa Backspace sửa từ
        editor.pass_through_char(" ")
        svc.handle_vk_event(WM_KEYDOWN, VK_SPACE)

        active_mods.update({"ctrl", "shift"})
        assert svc.handle_vk_event(WM_KEYDOWN, 0x56) is True
        svc.handle_vk_event(WM_KEYUP, 0x56)
        active_mods.clear()

        _type_sequence_through_service(svc, editor, active_mods, "tieen")
        # Nhấn Backspace xóa chữ 'n' cuối ("tiê") rồi gõ tiếp "ngs" -> "tiếng"
        assert svc.handle_vk_event(WM_KEYDOWN, VK_BACK) is False
        editor.pass_through_backspace()
        _type_sequence_through_service(svc, editor, active_mods, "ngs")

        assert editor.text.endswith("tiếng")
    finally:
        assert svc.stop() is True
        log_svc.close()
