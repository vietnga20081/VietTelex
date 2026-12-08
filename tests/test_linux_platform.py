# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho nền tảng Linux của VietTelex 2.0 (`tests/test_linux_platform.py`):
- Ánh xạ phím `pynput` -> `VK_*`, theo dõi phím bổ trợ `LinuxKeyStateTracker` & chống tự hook `is_injecting`.
- Mô phỏng trọn vẹn luồng gõ tiếng Việt (`Vieetj Nam -> Việt Nam`) và bung gõ tắt (`;hello`) qua chế độ
  passive XRecord `_linux_on_press` / `_linux_on_release` (bù chính xác `+1 Backspace` cho phím vật lý chưa chặn).
- Kiểm tra chuỗi phát lệnh `xdotool` (X11) và `wtype` (Wayland) kèm xuống dòng mềm `Shift+Return`.
- Kiểm tra chuẩn thư mục XDG (`~/.config/VietTelex`), tự khởi động Freedesktop (`~/.config/autostart/viettelex.desktop`)
  và chuẩn hóa đường dẫn tiến trình POSIX (`/usr/bin/keepassxc`, `/usr/bin/code`).
"""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import List, Tuple
from unittest.mock import MagicMock, patch

from pynput import keyboard
from pynput.keyboard import Key, KeyCode

from core.input_state_manager import InputStateManager
from core.keyboard_service import (
    KeyboardService,
    VK_BACK,
    VK_CAPITAL,
    VK_CONTROL,
    VK_LSHIFT,
    VK_RETURN,
    VK_SPACE,
    VK_TAB,
)
from core.linux_backend import (
    LinuxKeyStateTracker,
    linux_send_backspaces_and_unicode,
    linux_send_ctrl_v,
    pynput_key_to_vk,
)
from services.app_profile_service import normalize_exe_name
from services.logging_service import get_default_app_data_dir
from services.privacy_service import PrivacyService
from services.startup_service import StartupService


def test_pynput_key_to_vk_mapping():
    assert pynput_key_to_vk(Key.backspace) == VK_BACK
    assert pynput_key_to_vk(Key.space) == VK_SPACE
    assert pynput_key_to_vk(Key.enter) == VK_RETURN
    assert pynput_key_to_vk(Key.tab) == VK_TAB
    assert pynput_key_to_vk(Key.caps_lock) == VK_CAPITAL
    assert pynput_key_to_vk(KeyCode.from_char("v")) == ord("V")
    assert pynput_key_to_vk(KeyCode.from_char("A")) == ord("A")
    # Ký tự control khi giữ Ctrl+V (\x16) vẫn ánh xạ chuẩn về VK 'V' (0x56)
    assert pynput_key_to_vk(KeyCode.from_char("\x16")) == ord("V")
    assert pynput_key_to_vk(KeyCode.from_char("9")) == ord("9")
    assert pynput_key_to_vk(KeyCode.from_char(";")) == 0xBA
    assert pynput_key_to_vk(KeyCode.from_char("/")) == 0xBF


def test_linux_tracker_modifiers_capslock_and_injection_guard():
    tracker = LinuxKeyStateTracker()
    assert tracker.query_modifiers() == (set(), False)

    tracker.update_from_vk(VK_CONTROL, is_press=True)
    tracker.update_from_vk(VK_LSHIFT, is_press=True)
    tracker.update_from_vk(VK_CAPITAL, is_press=True)
    mods, caps = tracker.query_modifiers()
    assert mods == {"ctrl", "shift"}
    assert caps is True

    tracker.update_from_vk(VK_LSHIFT, is_press=False)
    tracker.update_from_vk(VK_CAPITAL, is_press=True)
    mods2, caps2 = tracker.query_modifiers()
    assert mods2 == {"ctrl"}
    assert caps2 is False

    assert tracker.is_injecting is False
    tracker.begin_injection()
    assert tracker.is_injecting is True
    tracker.end_injection(cooldown_sec=0.0)
    assert tracker.is_injecting is False


def test_linux_passive_xrecord_end_to_end_typing_and_snippet_expansion(monkeypatch):
    """
    Mô phỏng chính xác cơ chế X11 XRecord (`suppress=False`) trên Linux:
    Mọi phím vật lý người dùng gõ ĐỀU đi thẳng vào trình soạn thảo trước, sau đó `KeyboardService`
    gửi `(backspaces + 1, insert_text)` để xóa cả phím kích hoạt vừa lọt qua lẫn phần gốc cần thay thế.
    """
    monkeypatch.setattr("sys.platform", "linux")

    editor_screen: List[str] = []
    input_mgr = InputStateManager()

    def _immediate_sender(bs: int, txt: str) -> bool:
        for _ in range(bs):
            if editor_screen:
                editor_screen.pop()
        for ch in txt:
            editor_screen.append(ch)
        return True

    kb: KeyboardService | None = None

    def _on_boundary(raw_tok: str, _disp_txt: str, disp_len: int, vk_code: int) -> bool:
        if raw_tok == ";mail" and vk_code == VK_SPACE and kb is not None:
            kb.enqueue_replacement(disp_len, "hello@viettelex.vn ")
            return True
        return False

    kb = KeyboardService(
        enabled=True,
        text_sender=_immediate_sender,
        foreground_hwnd_query=lambda: 42,
        input_state_manager=input_mgr,
        on_word_boundary_committed=_on_boundary,
    )
    # Chạy gửi đồng bộ ngay trên luồng test để kiểm chứng trạng thái màn hình từng phím một
    kb._send_queue = MagicMock()
    kb._send_queue.put.side_effect = lambda item: _immediate_sender(*item) if item else None

    def _simulate_linux_user_typing(sequence: str) -> None:
        for ch in sequence:
            if ch.isupper():
                kb._linux_on_press(Key.shift)
                editor_screen.append(ch)
                kb._linux_on_press(KeyCode.from_char(ch))
                kb._linux_on_release(KeyCode.from_char(ch))
                kb._linux_on_release(Key.shift)
            elif ch == " ":
                editor_screen.append(" ")
                kb._linux_on_press(Key.space)
                kb._linux_on_release(Key.space)
            else:
                editor_screen.append(ch)
                kb._linux_on_press(KeyCode.from_char(ch))
                kb._linux_on_release(KeyCode.from_char(ch))

    _simulate_linux_user_typing("Vieetj Nam ")
    assert "".join(editor_screen) == "Việt Nam "

    # Gõ tiếp từ khóa tắt ';mail ' khi đang bật Telex -> phải bung chuẩn xác không ăn lẹm dấu cách trước đó!
    _simulate_linux_user_typing(";mail ")
    assert "".join(editor_screen) == "Việt Nam hello@viettelex.vn "

    # Xác nhận chốt chống tự lặp: khi đang phát phím giả lập, sự kiện phản hồi bị bỏ qua 100%
    before = "".join(editor_screen)
    kb._linux_tracker.begin_injection()
    kb._linux_on_press(KeyCode.from_char("s"))
    kb._linux_tracker.end_injection(cooldown_sec=0.0)
    assert "".join(editor_screen) == before


def test_linux_xdotool_and_wtype_senders(monkeypatch):
    tracker = LinuxKeyStateTracker()
    calls: List[List[str]] = []

    def _fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        res = subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return res

    # 1. Kiểm tra nhánh X11 (xdotool) với văn bản nhiều dòng (dùng shift+Return an toàn)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    with patch("shutil.which", side_effect=lambda name: "/usr/bin/xdotool" if name == "xdotool" else None), patch(
        "subprocess.run", side_effect=_fake_run
    ):
        assert linux_send_backspaces_and_unicode(2, "Dòng 1\nDòng 2", tracker=tracker) is True
        assert linux_send_ctrl_v(tracker=tracker) is True

    assert any("BackSpace" in c for c in calls)
    assert any("shift+Return" in c for c in calls)
    assert any("ctrl+v" in c for c in calls)

    # 2. Kiểm tra nhánh Wayland (wtype)
    calls.clear()
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    with patch("shutil.which", side_effect=lambda name: "/usr/bin/wtype" if name == "wtype" else None), patch(
        "subprocess.run", side_effect=_fake_run
    ):
        assert linux_send_backspaces_and_unicode(1, "Xin chào", tracker=tracker) is True
        assert linux_send_ctrl_v(tracker=tracker) is True

    assert any("-k" in c and "BackSpace" in c for c in calls)
    assert any("Xin chào" in c for c in calls)


def test_linux_xdg_dirs_autostart_and_posix_process_normalization(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    xdg_home = tmp_path / "xdg_config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_home))

    data_dir = get_default_app_data_dir(force_portable=False)
    assert data_dir == xdg_home / "VietTelex"

    # Kiểm tra tạo và gỡ tệp Freedesktop Autostart (.desktop)
    autostart_dir = xdg_home / "autostart"
    startup = StartupService(dry_run=False, linux_autostart_dir=autostart_dir)
    assert startup.is_enabled() is False

    ok, err = startup.set_enabled(True, start_minimized=True)
    assert ok is True and err == ""
    assert startup.is_enabled() is True
    desktop_file = autostart_dir / "viettelex.desktop"
    assert desktop_file.is_file()
    content = desktop_file.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in content and "--minimized" in content

    ok2, _ = startup.set_enabled(False)
    assert ok2 is True
    assert startup.is_enabled() is False
    assert not desktop_file.exists()

    # Kiểm tra chuẩn hóa đường dẫn tiến trình POSIX cho App Profiles & PrivacyService
    assert normalize_exe_name("/usr/bin/code") == "code.exe"
    assert normalize_exe_name("/usr/lib/firefox/firefox") == "firefox.exe"

    privacy = PrivacyService(user_excluded_apps=["/opt/banking/mybank"])
    assert privacy.is_app_excluded("/usr/bin/keepassxc") is True
    assert privacy.is_app_excluded("bitwarden") is True
    assert privacy.is_app_excluded("mybank") is True
    assert privacy.is_app_excluded("/usr/bin/gedit") is False
