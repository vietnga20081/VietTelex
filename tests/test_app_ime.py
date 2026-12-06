# -*- coding: utf-8 -*-
"""
Bộ kiểm thử cho lớp `TelexIME` trong `app.py` (Mốc 1).

Sử dụng mock có kiểm soát qua `monkeypatch` cho `telex_engine.TelexBuffer` và
`pynput.keyboard.Controller` để xác minh toàn bộ luồng điều khiển hiện có của
`app.py` mà KHÔNG thay đổi `app.py` và KHÔNG tạo file `telex_engine.py` giả.
"""

import importlib
from pathlib import Path
import sys
import types
from unittest.mock import MagicMock

import pytest
from pynput.keyboard import Key, KeyCode

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def ime_env(monkeypatch):
    """Nạp `app.TelexIME` với mock `TelexBuffer` và mock `Controller` cô lập."""
    mock_buffer_instance = MagicMock(name="TelexBufferInstance")
    mock_buffer_instance.feed.side_effect = lambda ch: (0, ch, False)

    fake_engine_mod = types.ModuleType("telex_engine")
    fake_engine_mod.TelexBuffer = MagicMock(return_value=mock_buffer_instance)

    monkeypatch.setitem(sys.modules, "telex_engine", fake_engine_mod)
    sys.modules.pop("app", None)
    app_mod = importlib.import_module("app")

    mock_controller = MagicMock(name="KeyboardController")
    monkeypatch.setattr(app_mod, "Controller", MagicMock(return_value=mock_controller))

    ime = app_mod.TelexIME()
    yield ime, mock_buffer_instance, mock_controller

    sys.modules.pop("app", None)


def test_initial_state(ime_env):
    ime, _buf, _ctrl = ime_env
    assert ime.enabled is True
    assert ime.pressed_modifiers == set()


def test_plain_char_passes_through_without_synthetic_send(ime_env):
    ime, buf, ctrl = ime_env
    buf.feed.side_effect = None
    buf.feed.return_value = (0, "b", False)

    result = ime.on_press(KeyCode.from_char("b"))

    assert result is True
    buf.feed.assert_called_once_with("b")
    ctrl.press.assert_not_called()
    ctrl.type.assert_not_called()


def test_transformed_char_sends_backspaces_and_unicode(ime_env):
    ime, buf, ctrl = ime_env
    buf.feed.side_effect = None
    buf.feed.return_value = (1, "á", False)

    result = ime.on_press(KeyCode.from_char("s"))

    assert result is False
    buf.feed.assert_called_once_with("s")
    ctrl.press.assert_called_once_with(Key.backspace)
    ctrl.release.assert_called_once_with(Key.backspace)
    ctrl.type.assert_called_once_with("á")


def test_backspace_synchronizes_buffer(ime_env):
    ime, buf, _ctrl = ime_env
    assert ime.on_press(Key.backspace) is True
    buf.backspace.assert_called_once()


@pytest.mark.parametrize(
    "boundary_key",
    [Key.space, Key.enter, Key.tab, Key.esc, Key.left, Key.right, Key.up, Key.down, Key.delete],
)
def test_boundary_keys_reset_buffer(ime_env, boundary_key):
    ime, buf, _ctrl = ime_env
    assert ime.on_press(boundary_key) is True
    buf.reset.assert_called_once()


@pytest.mark.parametrize("non_alpha", ["1", "9", ".", ",", "!", "@", "-"])
def test_digits_and_punctuation_reset_buffer(ime_env, non_alpha):
    ime, buf, _ctrl = ime_env
    assert ime.on_press(KeyCode.from_char(non_alpha)) is True
    buf.reset.assert_called_once()
    buf.feed.assert_not_called()


def test_disabled_mode_bypasses_all_processing(ime_env):
    ime, buf, ctrl = ime_env
    ime.enabled = False

    assert ime.on_press(KeyCode.from_char("a")) is True
    assert ime.on_press(Key.backspace) is True
    buf.feed.assert_not_called()
    buf.backspace.assert_not_called()
    ctrl.type.assert_not_called()


@pytest.mark.parametrize(
    "mod_key,combo_key",
    [
        (Key.ctrl_l, KeyCode.from_char("c")),  # Ctrl+C
        (Key.ctrl_r, KeyCode.from_char("v")),  # Ctrl+V
        (Key.alt_l, Key.tab),                  # Alt+Tab
        (Key.cmd, KeyCode.from_char("r")),     # Win+R
    ],
)
def test_system_shortcuts_bypass_and_reset_buffer(ime_env, mod_key, combo_key):
    ime, buf, ctrl = ime_env
    assert ime.on_press(mod_key) is True
    assert ime.on_press(combo_key) is True
    buf.reset.assert_called_once()
    buf.feed.assert_not_called()
    ctrl.type.assert_not_called()

    ime.on_release(mod_key)
    assert ime.pressed_modifiers == set()


def test_toggle_hotkey_ctrl_shift_v_with_plain_char(ime_env):
    ime, buf, _ctrl = ime_env
    ime.on_press(Key.ctrl_l)
    ime.on_press(Key.shift)

    assert ime.on_press(KeyCode.from_char("V")) is True
    assert ime.enabled is False
    buf.reset.assert_called_once()

    assert ime.on_press(KeyCode.from_char("v")) is True
    assert ime.enabled is True


def test_quit_hotkey_ctrl_shift_q_stops_listener(ime_env):
    ime, _buf, _ctrl = ime_env
    fake_listener = MagicMock()
    ime._listener = fake_listener

    ime.on_press(Key.ctrl_l)
    ime.on_press(Key.shift)
    assert ime.on_press(KeyCode.from_char("Q")) is True
    fake_listener.stop.assert_called_once()


def test_win32_ctrl_shift_v_control_char_issue_documented(ime_env):
    """
    Ghi nhận hành vi thực tế trên Windows: khi giữ Ctrl+Shift+V, `KeyTranslator`
    của pynput tạo ra KeyCode(char='\\x16', vk=86) thay vì char='v'.
    Bản `app.py` gốc chưa kiểm tra `vk == 86`, nên tổ hợp này bị rơi xuống nhánh
    bypass `ctrl_held` thay vì bật/tắt bộ gõ (sẽ được khắc phục ở Mốc 3).
    """
    ime, _buf, _ctrl = ime_env
    ime.on_press(Key.ctrl_l)
    ime.on_press(Key.shift)

    win32_ctrl_shift_v = KeyCode(vk=0x56, char="\x16")
    ime.on_press(win32_ctrl_shift_v)
    # Chứng minh đúng lỗi hiện hữu của bản gốc để Mốc 3 sửa triệt để bằng kiểm tra vk:
    assert ime.enabled is True
