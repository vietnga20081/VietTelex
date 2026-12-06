# -*- coding: utf-8 -*-
"""
Bộ kiểm thử tự động toàn diện cho `KeyboardService` (Mốc 3 - Mục 8 Master Prompt):
- Bật / Tắt bộ gõ.
- Toggle bằng phím tắt (Ctrl+Shift+V qua vkCode=0x56 trên Win32) & chống lặp khi giữ phím.
- Thoát bằng phím tắt (Ctrl+Shift+Q qua vkCode=0x51).
- Ctrl+C, Ctrl+V, Alt+Tab, Windows key (không chặn, đồng bộ reset buffer).
- Chống vòng lặp tái nhập phím giả lập (LLKHF_INJECTED & VIETTELEX_EXTRA_INFO).
- Tự động reset buffer khi chuyển cửa sổ (HWND thay đổi).
- Listener bị lỗi, Listener dừng (kể cả kịch bản kẹt quá timeout), Khởi động lại Listener,
  và đảm bảo không tạo nhiều tiến trình/luồng Listener khi bật/tắt hoặc gọi start() lặp.
"""

from pathlib import Path
import time
from typing import List, Set, Tuple
from unittest.mock import MagicMock, patch

import pytest

from core.keyboard_service import (
    KeyboardService,
    LLKHF_INJECTED,
    VIETTELEX_EXTRA_INFO,
    VK_BACK,
    VK_LWIN,
    VK_SPACE,
    VK_TAB,
    WM_KEYDOWN,
    WM_KEYUP,
    WM_SYSKEYDOWN,
    parse_hotkey_to_vk,
)
from services.logging_service import LoggingService


class _DeterministicTestHarness:
    def __init__(self, tmp_path: Path):
        self.log_svc = LoggingService(log_dir=tmp_path / "logs")
        self.mods: Set[str] = set()
        self.caps_on: bool = False
        self.hwnd: int = 1001
        self.sent_batches: List[Tuple[int, str]] = []
        self.sender_should_succeed: bool = True
        self.toggle_calls: int = 0
        self.quit_calls: int = 0

        self.mock_buffer = MagicMock(name="TelexBufferStub")
        self.mock_buffer.feed.side_effect = lambda ch: (1, "á", False) if ch == "s" else (0, ch, False)

        self.service = KeyboardService(
            logging_service=self.log_svc,
            toggle_hotkey="Ctrl+Shift+V",
            quit_hotkey="Ctrl+Shift+Q",
            enabled=True,
            on_toggle_requested=self._on_toggle,
            on_quit_requested=self._on_quit,
            text_sender=self._send_text,
            modifier_query=lambda: (set(self.mods), self.caps_on),
            foreground_hwnd_query=lambda: self.hwnd,
            buffer_factory=lambda: self.mock_buffer,
        )

    def _on_toggle(self) -> None:
        self.toggle_calls += 1
        self.service.set_enabled(not self.service._enabled)

    def _on_quit(self) -> None:
        self.quit_calls += 1

    def _send_text(self, backspaces: int, text: str) -> bool:
        self.sent_batches.append((backspaces, text))
        return self.sender_should_succeed

    def close(self) -> None:
        self.service.stop()
        self.log_svc.close()


@pytest.fixture
def harness(tmp_path: Path):
    h = _DeterministicTestHarness(tmp_path)
    yield h
    h.close()


def test_parse_hotkey_to_vk():
    assert parse_hotkey_to_vk("Ctrl+Shift+V") == (frozenset({"ctrl", "shift"}), 0x56)
    assert parse_hotkey_to_vk("ctrl + shift + q") == (frozenset({"ctrl", "shift"}), 0x51)
    assert parse_hotkey_to_vk("Alt+F12") == (frozenset({"alt"}), 0x7B)
    assert parse_hotkey_to_vk("InvalidSingleKey") is None


def test_enable_and_disable_ime(harness: _DeterministicTestHarness):
    svc = harness.service
    # Đang BẬT: gõ 'a' không đổi -> cho đi qua (False), gõ 's' đổi -> chặn (True)
    assert svc.handle_vk_event(WM_KEYDOWN, ord("A")) is False
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S")) is True
    assert svc._send_queue.get_nowait() == (1, "á")

    # TẮT bộ gõ: gõ 's' đi thẳng qua, không gọi buffer.feed
    svc.set_enabled(False)
    harness.mock_buffer.reset_mock()
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S")) is False
    harness.mock_buffer.feed.assert_not_called()

    # BẬT lại bộ gõ
    svc.set_enabled(True)
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S")) is True


def test_toggle_and_quit_hotkeys_via_vkcode(harness: _DeterministicTestHarness):
    svc = harness.service
    harness.mods = {"ctrl", "shift"}

    # Nhấn Ctrl+Shift+V -> bật sang tắt, chặn phím gốc
    assert svc.handle_vk_event(WM_KEYDOWN, 0x56) is True
    assert harness.toggle_calls == 1
    assert svc._enabled is False

    # Giữ đè phím V (auto-repeat WM_KEYDOWN) không được nhảy bật/tắt liên tục
    assert svc.handle_vk_event(WM_KEYDOWN, 0x56) is True
    assert harness.toggle_calls == 1

    # Nhả phím V rồi nhấn lại -> bật lại thành công (ngay cả khi bộ gõ đang tắt!)
    assert svc.handle_vk_event(WM_KEYUP, 0x56) is False
    assert svc.handle_vk_event(WM_KEYDOWN, 0x56) is True
    assert harness.toggle_calls == 2
    assert svc._enabled is True

    # Nhấn Ctrl+Shift+Q -> yêu cầu thoát ứng dụng
    assert svc.handle_vk_event(WM_KEYDOWN, 0x51) is True
    assert harness.quit_calls == 1


@pytest.mark.parametrize(
    "mods,msg,vk",
    [
        ({"ctrl"}, WM_KEYDOWN, ord("C")),      # Ctrl+C
        ({"ctrl"}, WM_KEYDOWN, ord("V")),      # Ctrl+V
        ({"alt"}, WM_SYSKEYDOWN, VK_TAB),      # Alt+Tab
        ({"win"}, WM_KEYDOWN, ord("R")),       # Win+R
        (set(), WM_KEYDOWN, VK_LWIN),          # Phím Windows đơn lẻ
    ],
)
def test_system_shortcuts_pass_through_untouched(harness: _DeterministicTestHarness, mods, msg, vk):
    svc = harness.service
    harness.mods = set(mods)
    harness.mock_buffer.reset_mock()

    assert svc.handle_vk_event(msg, vk) is False
    harness.mock_buffer.feed.assert_not_called()
    if mods:
        harness.mock_buffer.reset.assert_called_once()


def test_anti_reentrancy_ignores_injected_events(harness: _DeterministicTestHarness):
    svc = harness.service
    harness.mock_buffer.reset_mock()

    # Phím Backspace và chữ 's' giả lập từ SendInput (cờ LLKHF_INJECTED hoặc VIETTELEX_EXTRA_INFO)
    # KHÔNG ĐƯỢC gọi buffer.backspace() hay buffer.feed() và KHÔNG ĐƯỢC bị chặn!
    assert svc.handle_vk_event(WM_KEYDOWN, VK_BACK, flags=LLKHF_INJECTED) is False
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S"), flags=LLKHF_INJECTED) is False
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S"), extra_info=VIETTELEX_EXTRA_INFO) is False

    harness.mock_buffer.backspace.assert_not_called()
    harness.mock_buffer.feed.assert_not_called()


def test_window_focus_change_resets_buffer(harness: _DeterministicTestHarness):
    svc = harness.service
    svc.handle_vk_event(WM_KEYDOWN, ord("A"))
    harness.mock_buffer.reset_mock()

    # Người dùng chuyển sang cửa sổ khác (HWND thay đổi)
    harness.hwnd = 2002
    svc.handle_vk_event(WM_KEYDOWN, ord("A"))
    harness.mock_buffer.reset.assert_called_once()


def test_backspace_and_space_boundary(harness: _DeterministicTestHarness):
    svc = harness.service
    assert svc.handle_vk_event(WM_KEYDOWN, VK_BACK) is False
    harness.mock_buffer.backspace.assert_called_once()

    harness.mock_buffer.reset_mock()
    assert svc.handle_vk_event(WM_KEYDOWN, VK_SPACE) is False
    harness.mock_buffer.reset.assert_called_once()


def test_real_listener_start_single_instance_stop_and_restart(harness: _DeterministicTestHarness):
    """Kiểm thử khởi chạy, chống nhân đôi Listener, khởi động lại và dừng thật trên Windows."""
    svc = harness.service
    assert svc.start() is True
    assert svc.is_running is True
    first_listener = svc._listener

    # Gọi start() thêm lần nữa hoặc bật/tắt không được tạo Listener thứ hai
    assert svc.start() is True
    svc.set_enabled(False)
    svc.set_enabled(True)
    assert svc._listener is first_listener

    # Gửi thử 1 biến đổi qua worker thật (với text_sender mock) để xác minh luồng nền
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S")) is True
    deadline = time.time() + 1.0
    while not harness.sent_batches and time.time() < deadline:
        time.sleep(0.02)
    assert harness.sent_batches == [(1, "á")]

    # Giả lập lỗi gửi Unicode (UIPI block) -> tăng bộ đếm unicode_errors
    harness.sender_should_succeed = False
    assert svc.handle_vk_event(WM_KEYDOWN, ord("S")) is True
    time.sleep(0.05)
    assert harness.log_svc.get_counters().unicode_errors == 1

    # Khởi động lại Listener an toàn
    assert svc.restart() is True
    assert svc.is_running is True
    assert svc._listener is not first_listener

    # Dừng hoàn toàn Listener -> không còn chạy nền
    assert svc.stop() is True
    assert svc.is_running is False
    assert svc.status_text == "Đã dừng"


def test_listener_error_and_hung_stop_reported_honestly(tmp_path: Path):
    log_svc = LoggingService(log_dir=tmp_path / "logs")

    # 1. Listener lỗi ngay lúc start()
    with patch("core.keyboard_service.keyboard.Listener", side_effect=RuntimeError("Hook blocked")):
        svc = KeyboardService(logging_service=log_svc, buffer_factory=MagicMock)
        assert svc.start() is False
        assert svc.is_running is False
        assert "Lỗi Listener" in svc.status_text
        assert log_svc.get_counters().hook_errors == 1

    # 2. Listener bị treo không chịu thoát khi stop() -> phải báo False trung thực
    svc2 = KeyboardService(logging_service=log_svc, buffer_factory=MagicMock)
    hung_listener = MagicMock()
    hung_listener.is_alive.return_value = True
    hung_listener.running = True
    svc2._listener = hung_listener

    assert svc2.stop(timeout=0.05) is False
    assert "Cảnh báo" in svc2.status_text
    log_svc.close()
