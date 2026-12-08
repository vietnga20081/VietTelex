# -*- coding: utf-8 -*-
"""
Keyboard Hook Service cấp độ người dùng trên Windows cho VietTelex.

Giải quyết triệt để các rủi ro kỹ thuật đã phân tích ở Mốc 1:
1. Sử dụng `suppress=False` kết hợp `win32_event_filter` để CHỈ chặn đúng phím gốc
   khi `TelexBuffer.feed(ch)` thực sự có biến đổi, thay vì chặn toàn cục bàn phím.
2. Lọc bỏ 100% sự kiện phím giả lập (`LLKHF_INJECTED`, `LLKHF_LOWER_IL_INJECTED` và
   nhãn `VIETTELEX_EXTRA_INFO`) để chống vòng lặp tự hook (self-reentrancy).
3. Đối chiếu phím tắt (`Ctrl+Shift+V`, `Ctrl+Shift+Q`, ...) bằng mã phím vật lý `vkCode`
   thay vì `key.char` (vốn bị biến thành '\x16' / '\x11' khi giữ Ctrl trên Windows).
4. Kiểm tra trạng thái phím bổ trợ thực tế qua `GetAsyncKeyState` tránh kẹt Ctrl/Alt
   sau khi nhấn Alt+Tab, Win+L hoặc chuyển sang cửa sổ quyền cao hơn.
5. Tự động reset `TelexBuffer` khi người dùng chuyển cửa sổ (`GetForegroundWindow`)
   hoặc nhấn click chuột (tùy chọn an toàn ngữ cảnh).
6. Gửi tổ hợp Backspace + chuỗi UTF-16 Unicode trong một lô `SendInput` nguyên tử
   trên luồng worker tách biệt, không giữ luồng `WH_KEYBOARD_LL`.
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
from typing import Callable, Dict, FrozenSet, Optional, Set, Tuple

if sys.platform == "win32":
    from ctypes import wintypes

from pynput import keyboard

from core.engine_loader import resolve_telex_buffer_class
from core.input_state_manager import InputStateManager
from core.linux_backend import (
    LinuxKeyStateTracker,
    linux_get_external_foreground_window,
    linux_send_backspaces_and_unicode,
    linux_send_ctrl_v,
    pynput_key_to_vk,
)
from services.config_service import normalize_hotkey
from services.logging_service import LoggingService

# Nhãn nhận diện riêng cho sự kiện SendInput phát ra từ VietTelex ("VTLX")
VIETTELEX_EXTRA_INFO = 0x56544C58

# Hằng số Win32 Keyboard Hook & SendInput
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

LLKHF_LOWER_IL_INJECTED = 0x00000002
LLKHF_INJECTED = 0x00000010

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12      # Alt
VK_CAPITAL = 0x14   # CapsLock
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21     # PageUp
VK_NEXT = 0x22      # PageDown
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_PACKET = 0xE7

MODIFIER_VKS = {
    VK_SHIFT, VK_LSHIFT, VK_RSHIFT,
    VK_CONTROL, VK_LCONTROL, VK_RCONTROL,
    VK_MENU, VK_LMENU, VK_RMENU,
    VK_LWIN, VK_RWIN,
    VK_CAPITAL,
}

BOUNDARY_VKS = {
    VK_SPACE, VK_RETURN, VK_TAB, VK_ESCAPE,
    VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN,
    VK_HOME, VK_END, VK_PRIOR, VK_NEXT,
    VK_DELETE,
}

# Các dãy phím số / dấu câu trên bàn phím chuẩn cần reset buffer khi gõ
NON_ALPHA_RESET_VKS = (
    set(range(0x30, 0x3A))   # 0-9 hàng trên
    | set(range(0x60, 0x70)) # Numpad 0-9 & phép tính
    | set(range(0xBA, 0xC1)) # ; = , - . / `
    | set(range(0xDB, 0xE0)) # [ \ ] '
)

SPECIAL_NAME_TO_VK = {
    "Space": VK_SPACE,
    "Tab": VK_TAB,
    "Enter": VK_RETURN,
    "Return": VK_RETURN,
    "Esc": VK_ESCAPE,
    "Escape": VK_ESCAPE,
    "Backspace": VK_BACK,
    "Delete": VK_DELETE,
    "Home": VK_HOME,
    "End": VK_END,
    "Pgup": VK_PRIOR,
    "Pageup": VK_PRIOR,
    "Pgdown": VK_NEXT,
    "Pagedown": VK_NEXT,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


def parse_hotkey_to_vk(hotkey: str) -> Optional[Tuple[FrozenSet[str], int]]:
    """
    Chuyển chuỗi phím tắt (vd 'Ctrl+Shift+V') thành `(frozenset({'ctrl', 'shift'}), 0x56)`.
    Trả về `None` nếu không phân tích được.
    """
    norm = normalize_hotkey(hotkey)
    if not norm:
        return None

    parts = norm.split("+")
    mods = set()
    key_part = parts[-1]
    for m in parts[:-1]:
        ml = m.lower()
        if ml in ("ctrl", "alt", "shift", "win"):
            mods.add(ml)

    if len(key_part) == 1 and key_part.isascii() and key_part.isalnum():
        vk = ord(key_part.upper())
        return frozenset(mods), vk

    vk_special = SPECIAL_NAME_TO_VK.get(key_part)
    if vk_special is not None:
        return frozenset(mods), vk_special

    return None


# ---------------------------------------------------------------------------
# Cấu trúc ctypes chuẩn Win32 cho SendInput 64-bit / 32-bit
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    ULONG_PTR = wintypes.WPARAM

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("ki", _KEYBDINPUT),
            ("mi", _MOUSEINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("union", _INPUT_UNION),
        ]


def win32_send_backspaces_and_unicode(backspaces: int, text: str) -> bool:
    """
    Phát nguyên tử `backspaces` phím Backspace và chuỗi UTF-16 `text` bằng 1 lệnh
    `user32.SendInput` duy nhất, gắn nhãn `VIETTELEX_EXTRA_INFO`.
    Trả về `True` nếu gửi đủ toàn bộ sự kiện, `False` nếu bị chặn (ví dụ UIPI).
    """
    if sys.platform != "win32":
        return False

    events = []
    for _ in range(max(0, backspaces)):
        events.append(
            _INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(
                    ki=_KEYBDINPUT(
                        wVk=VK_BACK,
                        wScan=0,
                        dwFlags=0,
                        time=0,
                        dwExtraInfo=VIETTELEX_EXTRA_INFO,
                    )
                ),
            )
        )
        events.append(
            _INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(
                    ki=_KEYBDINPUT(
                        wVk=VK_BACK,
                        wScan=0,
                        dwFlags=KEYEVENTF_KEYUP,
                        time=0,
                        dwExtraInfo=VIETTELEX_EXTRA_INFO,
                    )
                ),
            )
        )

    if text:
        normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
        segments = normalized_text.split("\n")
        for seg_idx, segment in enumerate(segments):
            if seg_idx > 0:
                # Dùng Shift+Enter cho xuống dòng nhiều dòng để không vô tình nhấn Gửi trong ứng dụng chat
                for vk, flg in (
                    (VK_SHIFT, 0),
                    (VK_RETURN, 0),
                    (VK_RETURN, KEYEVENTF_KEYUP),
                    (VK_SHIFT, KEYEVENTF_KEYUP),
                ):
                    events.append(
                        _INPUT(
                            type=INPUT_KEYBOARD,
                            union=_INPUT_UNION(
                                ki=_KEYBDINPUT(
                                    wVk=vk,
                                    wScan=0,
                                    dwFlags=flg,
                                    time=0,
                                    dwExtraInfo=VIETTELEX_EXTRA_INFO,
                                )
                            ),
                        )
                    )

            if segment:
                utf16_bytes = segment.encode("utf-16-le")
                code_units = [
                    int.from_bytes(utf16_bytes[i : i + 2], "little")
                    for i in range(0, len(utf16_bytes), 2)
                ]
                for unit in code_units:
                    events.append(
                        _INPUT(
                            type=INPUT_KEYBOARD,
                            union=_INPUT_UNION(
                                ki=_KEYBDINPUT(
                                    wVk=0,
                                    wScan=unit,
                                    dwFlags=KEYEVENTF_UNICODE,
                                    time=0,
                                    dwExtraInfo=VIETTELEX_EXTRA_INFO,
                                )
                            ),
                        )
                    )
                    events.append(
                        _INPUT(
                            type=INPUT_KEYBOARD,
                            union=_INPUT_UNION(
                                ki=_KEYBDINPUT(
                                    wVk=0,
                                    wScan=unit,
                                    dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                                    time=0,
                                    dwExtraInfo=VIETTELEX_EXTRA_INFO,
                                )
                            ),
                        )
                    )

    if not events:
        return True

    arr_type = _INPUT * len(events)
    input_array = arr_type(*events)
    sent = ctypes.windll.user32.SendInput(
        len(events),
        ctypes.byref(input_array),
        ctypes.sizeof(_INPUT),
    )
    return int(sent) == len(events)


def win32_send_ctrl_v() -> bool:
    """Phát tổ hợp `Ctrl+V` nguyên tử có gắn nhãn `VIETTELEX_EXTRA_INFO` để dán nhanh văn bản dài."""
    if sys.platform != "win32":
        return False

    seq = (
        (VK_CONTROL, 0),
        (ord("V"), 0),
        (ord("V"), KEYEVENTF_KEYUP),
        (VK_CONTROL, KEYEVENTF_KEYUP),
    )
    events = [
        _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(
                    wVk=vk,
                    wScan=0,
                    dwFlags=flg,
                    time=0,
                    dwExtraInfo=VIETTELEX_EXTRA_INFO,
                )
            ),
        )
        for vk, flg in seq
    ]
    arr_type = _INPUT * len(events)
    input_array = arr_type(*events)
    sent = ctypes.windll.user32.SendInput(
        len(events),
        ctypes.byref(input_array),
        ctypes.sizeof(_INPUT),
    )
    return int(sent) == len(events)


class KeyboardService:
    """
    Dịch vụ quản lý Keyboard Hook nền cho VietTelex.

    Hỗ trợ tiêm (inject) `text_sender`, `modifier_query`, `foreground_hwnd_query`
    và `buffer_factory` để kiểm thử tự động 100% mà không cần chiếm bàn phím thật.
    """

    def __init__(
        self,
        logging_service: Optional[LoggingService] = None,
        toggle_hotkey: str = "Ctrl+Shift+V",
        quit_hotkey: str = "Ctrl+Shift+Q",
        enabled: bool = True,
        on_toggle_requested: Optional[Callable[[], None]] = None,
        on_quit_requested: Optional[Callable[[], None]] = None,
        on_status_changed: Optional[Callable[[], None]] = None,
        text_sender: Optional[Callable[[int, str], bool]] = None,
        modifier_query: Optional[Callable[[], Tuple[Set[str], bool]]] = None,
        foreground_hwnd_query: Optional[Callable[[], int]] = None,
        buffer_factory: Optional[Callable[[], object]] = None,
        input_state_manager: Optional[InputStateManager] = None,
        on_word_boundary_committed: Optional[Callable[[str, str, int, int], bool]] = None,
        on_instant_token_updated: Optional[Callable[[str, str, int], bool]] = None,
        on_ime_transform: Optional[Callable[[], None]] = None,
    ):
        self._log = logging_service
        self._enabled = bool(enabled)
        self._profile_ime_override: Optional[bool] = None
        self._game_mode_active: bool = False

        self._on_toggle_requested = on_toggle_requested
        self._on_quit_requested = on_quit_requested
        self._on_status_changed = on_status_changed
        self._input_state = input_state_manager
        self._on_word_boundary_committed = on_word_boundary_committed
        self._on_instant_token_updated = on_instant_token_updated
        self._on_ime_transform = on_ime_transform

        self._linux_tracker = LinuxKeyStateTracker()
        self._passive_unsuppressed_key: bool = False

        if text_sender is not None:
            self._text_sender = text_sender
        elif sys.platform == "win32":
            self._text_sender = win32_send_backspaces_and_unicode
        else:
            self._text_sender = self._linux_default_text_sender
        self._modifier_query = modifier_query
        self._foreground_hwnd_query = foreground_hwnd_query
        self._custom_buffer_factory = buffer_factory

        self._lifecycle_lock = threading.Lock()
        self._state_lock = threading.Lock()

        self._listener: Optional[keyboard.Listener] = None
        self._send_queue: "queue.Queue[Optional[Tuple[int, str]]]" = queue.Queue()
        self._sender_thread: Optional[threading.Thread] = None

        self._buffer = None
        self._engine_note = ""
        self._reload_engine_buffer()

        self._toggle_spec = parse_hotkey_to_vk(toggle_hotkey)
        self._quit_spec = parse_hotkey_to_vk(quit_hotkey)
        self._extra_hotkeys: Dict[str, Tuple[FrozenSet[str], int, Callable[[], None]]] = {}
        self._latched_hotkey_vk: Optional[int] = None
        self._last_hwnd: int = 0
        self._last_error: str = ""
        self._stop_failed: bool = False

    # ------------------------------------------------------------------
    # Trạng thái & Cấu hình động
    # ------------------------------------------------------------------

    def _reload_engine_buffer(self) -> bool:
        if self._custom_buffer_factory is not None:
            self._buffer = self._custom_buffer_factory()
            self._engine_note = "Đã nạp (Custom Buffer)"
            return True

        cls, msg = resolve_telex_buffer_class()
        self._engine_note = msg
        if cls is not None:
            try:
                self._buffer = cls()
                return True
            except Exception as exc:
                self._buffer = None
                self._engine_note = f"Lỗi khởi tạo TelexBuffer: {exc}"
                if self._log:
                    self._log.record_hook_error(self._engine_note)
                return False

        self._buffer = None
        return False

    @property
    def is_running(self) -> bool:
        listener = self._listener
        return bool(listener is not None and listener.running and listener.is_alive() and not self._stop_failed)

    @property
    def has_engine(self) -> bool:
        return self._buffer is not None

    @property
    def status_text(self) -> str:
        if self._stop_failed:
            return "Cảnh báo: Listener không dừng đúng hạn"
        if self._last_error and not self.is_running:
            return f"Lỗi Listener: {self._last_error}"
        if self.is_running:
            if self._buffer is None:
                return "Đang chạy Hotkey (thiếu telex_engine.py)"
            return "Đang hoạt động"
        return "Đã dừng"

    def set_enabled(self, enabled: bool) -> None:
        with self._state_lock:
            self._enabled = bool(enabled)
            if self._buffer is not None:
                self._buffer.reset()
            if self._input_state is not None:
                self._input_state.reset_token()

    def set_profile_ime_override(self, override: Optional[bool]) -> None:
        """Ghi đè tạm thời trạng thái bộ gõ theo App Profile trong RAM mà không đổi cấu hình gốc."""
        with self._state_lock:
            new_val = None if override is None else bool(override)
            if self._profile_ime_override != new_val:
                self._profile_ime_override = new_val
                if self._buffer is not None:
                    self._buffer.reset()
                if self._input_state is not None:
                    self._input_state.reset_token()

    def set_game_mode(self, active: bool) -> None:
        """Bật/tắt Game Mode (tạm ngưng các bộ theo dõi mở rộng, bảo toàn tuyệt đối WASD)."""
        with self._state_lock:
            self._game_mode_active = bool(active)
            if self._input_state is not None:
                self._input_state.reset_token()

    def register_extra_hotkey(self, action_id: str, hotkey: str, callback: Callable[[], None]) -> bool:
        """Đăng ký phím tắt mở rộng (Clipboard, Command Palette, Game Mode...) trên cùng Listener."""
        with self._state_lock:
            if not hotkey or not hotkey.strip():
                self._extra_hotkeys.pop(action_id, None)
                return True
            spec = parse_hotkey_to_vk(hotkey)
            if spec is None:
                return False
            self._extra_hotkeys[action_id] = (spec[0], spec[1], callback)
            return True

    def clear_extra_hotkeys(self) -> None:
        with self._state_lock:
            self._extra_hotkeys.clear()

    def _linux_default_text_sender(self, backspaces: int, text: str) -> bool:
        return linux_send_backspaces_and_unicode(
            backspaces=backspaces,
            text=text,
            tracker=self._linux_tracker,
        )

    def send_ctrl_v(self) -> bool:
        """Phát tổ hợp `Ctrl+V` đa nền tảng (Win32 `SendInput` hoặc Linux `xdotool`/`wtype`/Controller)."""
        if sys.platform == "win32":
            return win32_send_ctrl_v()
        return linux_send_ctrl_v(tracker=self._linux_tracker)

    def enqueue_replacement(self, backspaces: int, insert_text: str) -> None:
        """Đẩy yêu cầu xóa + chèn chuỗi Unicode sang luồng SendWorker tách biệt."""
        extra_bs = 1 if self._passive_unsuppressed_key else 0
        self._send_queue.put((max(0, int(backspaces)) + extra_bs, insert_text))

    def update_hotkeys(self, toggle_hotkey: str, quit_hotkey: str) -> None:
        with self._state_lock:
            self._toggle_spec = parse_hotkey_to_vk(toggle_hotkey)
            self._quit_spec = parse_hotkey_to_vk(quit_hotkey)
            self._latched_hotkey_vk = None

    def reset_buffer(self) -> None:
        with self._state_lock:
            if self._buffer is not None:
                self._buffer.reset()
            if self._input_state is not None:
                self._input_state.reset_token()

    # ------------------------------------------------------------------
    # Quản lý Vòng đời (Start / Stop / Restart) - Đảm bảo 1 Listener duy nhất
    # ------------------------------------------------------------------

    def start(self) -> bool:
        with self._lifecycle_lock:
            if self.is_running:
                return True

            # Thử nạp lại engine phòng trường hợp người dùng vừa bổ sung telex_engine.py
            if self._buffer is None:
                self._reload_engine_buffer()

            self._last_error = ""
            self._stop_failed = False

            try:
                self._send_queue = queue.Queue()
                self._sender_thread = threading.Thread(
                    target=self._send_worker_loop,
                    name="VietTelex-SendWorker",
                    daemon=True,
                )
                self._sender_thread.start()

                if sys.platform == "win32":
                    self._listener = keyboard.Listener(
                        on_press=self._noop_callback,
                        on_release=self._noop_callback,
                        suppress=False,
                        win32_event_filter=self._win32_event_filter,
                    )
                else:
                    self._linux_tracker.reset_modifiers()
                    self._listener = keyboard.Listener(
                        on_press=self._linux_on_press,
                        on_release=self._linux_on_release,
                        suppress=False,
                    )
                self._listener.start()
                self._listener.wait()

                if self._log:
                    mode_desc = "đầy đủ Telex + Hotkey" if self._buffer is not None else "chỉ Hotkey (chưa có telex_engine.py)"
                    self._log.info(f"Đã khởi chạy Keyboard Hook Service ({mode_desc}).")
                self._notify_status()
                return True
            except Exception as exc:
                self._last_error = str(exc)
                if self._log:
                    self._log.record_hook_error(f"Không thể khởi chạy Listener: {exc}")
                self._cleanup_worker()
                self._listener = None
                self._notify_status()
                return False

    def stop(self, timeout: float = 2.0) -> bool:
        with self._lifecycle_lock:
            listener = self._listener
            self._cleanup_worker()

            if listener is None:
                self._notify_status()
                return True

            try:
                listener.stop()
                if sys.platform.startswith("linux"):
                    disp_stop = getattr(listener, "_display_stop", None)
                    ctx = getattr(listener, "_context", None)
                    if disp_stop is not None and ctx is not None:
                        try:
                            disp_stop.record_disable_context(ctx)
                            disp_stop.flush()
                        except Exception:
                            pass
                listener.join(timeout=timeout)
                if listener.is_alive():
                    self._stop_failed = True
                    if self._log:
                        self._log.record_hook_error(
                            f"Listener chưa kết thúc sau {timeout:.1f}s — không giả lập trạng thái đã dừng."
                        )
                    self._notify_status()
                    return False

                self._listener = None
                self._stop_failed = False
                if self._log:
                    self._log.info("Đã dừng Keyboard Hook Service và giải phóng hook an toàn.")
                self._notify_status()
                return True
            except Exception as exc:
                self._last_error = str(exc)
                if self._log:
                    self._log.record_hook_error(f"Lỗi khi dừng Listener: {exc}")
                self._notify_status()
                return False

    def restart(self) -> bool:
        stopped = self.stop(timeout=2.0)
        if not stopped:
            return False
        return self.start()

    def _cleanup_worker(self) -> None:
        worker = self._sender_thread
        if worker is not None and worker.is_alive():
            self._send_queue.put(None)
            worker.join(timeout=1.5)
        self._sender_thread = None

    def _notify_status(self) -> None:
        if self._on_status_changed is not None:
            try:
                self._on_status_changed()
            except Exception:
                pass

    @staticmethod
    def _noop_callback(*_args) -> bool:
        # Mọi xử lý đã thực hiện đồng bộ và chọn lọc trong `_win32_event_filter`
        return True

    # ------------------------------------------------------------------
    # Luồng Worker phát phím giả lập tách biệt khỏi WH_KEYBOARD_LL
    # ------------------------------------------------------------------

    def _send_worker_loop(self) -> None:
        while True:
            item = self._send_queue.get()
            if item is None:
                break
            backspaces, insert_text = item
            try:
                ok = self._text_sender(backspaces, insert_text)
                if not ok and self._log:
                    self._log.record_unicode_error(
                        "SendInput không gửi đủ sự kiện (có thể cửa sổ đích đang chạy quyền Administrator cao hơn)."
                    )
            except Exception as exc:
                if self._log:
                    self._log.record_unicode_error(f"Ngoại lệ khi gửi chuỗi thay thế: {exc}")

    # ------------------------------------------------------------------
    # Xử lý sự kiện bàn phím tầng thấp Win32 & Logic quyết định cốt lõi
    # ------------------------------------------------------------------

    def _read_win32_modifiers(self) -> Tuple[Set[str], bool]:
        if self._modifier_query is not None:
            return self._modifier_query()

        if sys.platform != "win32":
            return self._linux_tracker.query_modifiers()

        u32 = ctypes.windll.user32
        mods: Set[str] = set()
        if u32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
            mods.add("ctrl")
        if u32.GetAsyncKeyState(VK_MENU) & 0x8000:
            mods.add("alt")
        if u32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
            mods.add("shift")
        if (u32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (u32.GetAsyncKeyState(VK_RWIN) & 0x8000):
            mods.add("win")

        caps_on = bool(u32.GetKeyState(VK_CAPITAL) & 0x0001)
        return mods, caps_on

    def _read_foreground_hwnd(self) -> int:
        if self._foreground_hwnd_query is not None:
            return self._foreground_hwnd_query()
        if sys.platform == "win32":
            return int(ctypes.windll.user32.GetForegroundWindow())
        if sys.platform.startswith("linux"):
            return linux_get_external_foreground_window()
        return 0

    @staticmethod
    def _vk_to_ascii_letter(vk_code: int, shift_held: bool, caps_on: bool) -> Optional[str]:
        """Chuyển mã phím chữ cái sang ký tự a-z / A-Z theo bố cục bàn phím hiện tại."""
        base_char: Optional[str] = None
        if sys.platform == "win32":
            mapped = ctypes.windll.user32.MapVirtualKeyW(vk_code, 2) & 0xFFFF
            if 0x41 <= mapped <= 0x5A or 0x61 <= mapped <= 0x7A:
                base_char = chr(mapped).lower()
        if base_char is None and 0x41 <= vk_code <= 0x5A:
            base_char = chr(vk_code + 32)

        if base_char is None:
            return None

        is_upper = bool(shift_held) ^ bool(caps_on)
        return base_char.upper() if is_upper else base_char

    @staticmethod
    def _vk_to_token_symbol(vk_code: int, shift_held: bool) -> Optional[str]:
        """Ánh xạ nhanh các phím tiền tố/số dùng trong từ khóa Smart Text (;email, /sign, ;phone1)."""
        if 0x30 <= vk_code <= 0x39:
            if shift_held:
                shift_digits = ")!@#$%^&*("
                return shift_digits[vk_code - 0x30]
            return chr(vk_code)
        if 0x60 <= vk_code <= 0x69:
            return chr(ord("0") + (vk_code - 0x60))
        oem_map = {
            0xBA: (":", ";"),
            0xBD: ("_", "-"),
            0xBE: (">", "."),
            0xBF: ("?", "/"),
        }
        if vk_code in oem_map:
            shifted, plain = oem_map[vk_code]
            return shifted if shift_held else plain
        return None

    def handle_vk_event(
        self,
        msg: int,
        vk_code: int,
        flags: int = 0,
        extra_info: int = 0,
    ) -> bool:
        """
        Xử lý một sự kiện phím.
        Trả về `True` nếu cần CHẶN (suppress) phím vật lý gốc,
        Trả về `False` nếu cho phép phím vật lý đi qua bình thường (`CallNextHookEx`).
        """
        # 1. Tuyệt đối bỏ qua mọi sự kiện phím giả lập (chống vòng lặp tái nhập)
        if (flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED)) != 0 or extra_info == VIETTELEX_EXTRA_INFO:
            return False

        if vk_code == VK_PACKET:
            return False

        # Giải phóng chốt chống lặp phím nóng khi nhả phím
        if msg in (WM_KEYUP, WM_SYSKEYUP):
            if self._latched_hotkey_vk == vk_code:
                self._latched_hotkey_vk = None
            return False

        if msg not in (WM_KEYDOWN, WM_SYSKEYDOWN):
            return False

        # Không chặn riêng các phím bổ trợ đơn lẻ
        if vk_code in MODIFIER_VKS:
            return False

        active_mods, caps_on = self._read_win32_modifiers()
        frozen_mods = frozenset(active_mods)

        # 2. Kiểm tra Phím tắt Bật/Tắt, Thoát và các Phím tắt mở rộng (Clipboard, Command Palette, Game Mode)
        with self._state_lock:
            toggle_spec = self._toggle_spec
            quit_spec = self._quit_spec
            extra_hotkeys = list(self._extra_hotkeys.items())
            game_mode = self._game_mode_active

        if toggle_spec is not None and (frozen_mods, vk_code) == toggle_spec:
            if self._latched_hotkey_vk != vk_code:
                self._latched_hotkey_vk = vk_code
                self.reset_buffer()
                if self._on_toggle_requested is not None:
                    self._on_toggle_requested()
                else:
                    self.set_enabled(not self._enabled)
            return True

        if quit_spec is not None and (frozen_mods, vk_code) == quit_spec:
            if self._latched_hotkey_vk != vk_code:
                self._latched_hotkey_vk = vk_code
                self.reset_buffer()
                if self._on_quit_requested is not None:
                    self._on_quit_requested()
            return True

        for action_id, (hk_mods, hk_vk, hk_cb) in extra_hotkeys:
            if (frozen_mods, vk_code) == (hk_mods, hk_vk):
                # Trong Game Mode, chỉ cho phép phím tắt bật/tắt Game Mode hoạt động để không mở nhầm popup
                if game_mode and action_id != "game_mode":
                    break
                if self._latched_hotkey_vk != vk_code:
                    self._latched_hotkey_vk = vk_code
                    self.reset_buffer()
                    hk_cb()
                return True

        # 3. Xác định trạng thái hiệu lực thực tế (có tính tới ghi đè tạm thời từ App Profile)
        with self._state_lock:
            effective_ime = (
                self._profile_ime_override
                if self._profile_ime_override is not None
                else self._enabled
            )
            track_smart_tokens = (self._input_state is not None) and (not self._game_mode_active)

            if (not effective_ime or self._buffer is None) and not track_smart_tokens:
                return False

            # Đồng bộ ngữ cảnh cửa sổ: nếu chuyển từ cửa sổ cũ sang cửa sổ mới thì xóa buffer & token
            cur_hwnd = self._read_foreground_hwnd()
            if cur_hwnd:
                if self._last_hwnd and cur_hwnd != self._last_hwnd:
                    if self._buffer is not None:
                        self._buffer.reset()
                    if self._input_state is not None:
                        self._input_state.reset_token()
                self._last_hwnd = cur_hwnd

            # 4. Đang giữ Ctrl / Alt / Win (Ctrl+C, Ctrl+V, Alt+Tab, Win+R...) -> reset buffer & cho đi qua
            if "ctrl" in active_mods or "alt" in active_mods or "win" in active_mods:
                if self._buffer is not None:
                    self._buffer.reset()
                if self._input_state is not None:
                    self._input_state.reset_token()
                return False

            # 5. Phím Backspace -> đồng bộ buffer & token, cho Backspace gốc đi qua
            if vk_code == VK_BACK:
                if effective_ime and self._buffer is not None:
                    self._buffer.backspace()
                if track_smart_tokens and self._input_state is not None:
                    self._input_state.record_backspace()
                return False

            # 6. Phím ranh giới từ (Space, Tab, Enter, điều hướng...)
            if vk_code in BOUNDARY_VKS:
                if effective_ime and self._buffer is not None:
                    self._buffer.reset()
                if track_smart_tokens and self._input_state is not None:
                    if (
                        vk_code in (VK_SPACE, VK_TAB, VK_RETURN)
                        and self._on_word_boundary_committed is not None
                    ):
                        raw_tok, disp_txt, disp_len = self._input_state.commit_word_boundary()
                        if raw_tok and self._on_word_boundary_committed(
                            raw_tok, disp_txt, disp_len, vk_code
                        ):
                            return True
                    else:
                        self._input_state.reset_token()
                return False

            # 6b. Chữ số và dấu câu -> reset TelexBuffer, nhưng vẫn ghi nhận tiền tố/ký hiệu cho Smart Text
            if vk_code in NON_ALPHA_RESET_VKS:
                if effective_ime and self._buffer is not None:
                    self._buffer.reset()
                if track_smart_tokens and self._input_state is not None:
                    sym = self._vk_to_token_symbol(vk_code, shift_held=("shift" in active_mods))
                    if sym is not None:
                        self._input_state.record_prefix_or_symbol(sym)
                        if self._on_instant_token_updated is not None:
                            r_tok, d_txt, d_len = self._input_state.get_current_token()
                            if self._on_instant_token_updated(r_tok, d_txt, d_len):
                                self._input_state.reset_token()
                                return True
                    else:
                        self._input_state.reset_token()
                return False

            # 7. Chữ cái ASCII a-z / A-Z
            ch = self._vk_to_ascii_letter(vk_code, shift_held=("shift" in active_mods), caps_on=caps_on)
            if ch is None:
                return False

            if not effective_ime or self._buffer is None:
                if track_smart_tokens and self._input_state is not None:
                    self._input_state.record_alpha_step(ch, 0, ch)
                    if self._on_instant_token_updated is not None:
                        r_tok, d_txt, d_len = self._input_state.get_current_token()
                        if self._on_instant_token_updated(r_tok, d_txt, d_len):
                            self._input_state.reset_token()
                            return True
                return False

            backspaces, insert_text, _is_boundary = self._buffer.feed(ch)
            if track_smart_tokens and self._input_state is not None:
                self._input_state.record_alpha_step(ch, backspaces, insert_text)

            if backspaces == 0 and insert_text == ch:
                if track_smart_tokens and self._on_instant_token_updated is not None and self._input_state is not None:
                    r_tok, d_txt, d_len = self._input_state.get_current_token()
                    if self._on_instant_token_updated(r_tok, d_txt, d_len):
                        self._buffer.reset()
                        self._input_state.reset_token()
                        return True
                return False

            # Có biến đổi Telex -> đẩy sang hàng đợi gửi nguyên tử và chặn phím gốc!
            extra_bs = 1 if self._passive_unsuppressed_key else 0
            self._send_queue.put((backspaces + extra_bs, insert_text))
            if self._on_ime_transform is not None:
                self._on_ime_transform()
            return True

    def _linux_on_press(self, key: object) -> bool:
        """Bộ nhận sự kiện phím nhấn trên Linux (X11 XRecord / uinput)."""
        try:
            if self._linux_tracker.is_injecting:
                return True
            vk = pynput_key_to_vk(key)
            if vk is None:
                return True
            self._linux_tracker.update_from_vk(vk, is_press=True)
            self._passive_unsuppressed_key = True
            try:
                self.handle_vk_event(msg=WM_KEYDOWN, vk_code=vk)
            finally:
                self._passive_unsuppressed_key = False
            return True
        except Exception as exc:
            if self._log:
                self._log.record_hook_error(f"Ngoại lệ trong bộ nhận phím Linux (press): {exc}")
            return True

    def _linux_on_release(self, key: object) -> bool:
        """Bộ nhận sự kiện nhả phím trên Linux (X11 XRecord / uinput)."""
        try:
            if self._linux_tracker.is_injecting:
                return True
            vk = pynput_key_to_vk(key)
            if vk is None:
                return True
            self._linux_tracker.update_from_vk(vk, is_press=False)
            self.handle_vk_event(msg=WM_KEYUP, vk_code=vk)
            return True
        except Exception as exc:
            if self._log:
                self._log.record_hook_error(f"Ngoại lệ trong bộ nhận phím Linux (release): {exc}")
            return True

    def _win32_event_filter(self, msg: int, data) -> bool:
        """
        Bộ lọc sự kiện đồng bộ của `pynput` trên Windows (`WH_KEYBOARD_LL`).
        - Nếu cần chặn phím gốc: gọi `self._listener.suppress_event()` (ném `SuppressException`
          được `SystemHook` bắt để trả `1` về cho Windows).
        - Nếu cho phím đi qua: trả về `False` để `pynput` không đẩy lặp vào queue nội bộ,
          trong khi `SystemHook` gọi `CallNextHookEx` chuyển phím tới ứng dụng đích.
        """
        try:
            extra = int(data.dwExtraInfo) if data.dwExtraInfo is not None else 0
            should_suppress = self.handle_vk_event(
                msg=int(msg),
                vk_code=int(data.vkCode),
                flags=int(data.flags),
                extra_info=extra,
            )
            if should_suppress and self._listener is not None:
                self._listener.suppress_event()
            return False
        except Exception as exc:
            # Nếu là SuppressException nội bộ của pynput thì phải cho đi tiếp để chặn phím!
            if type(exc).__name__ == "SuppressException":
                raise
            if self._log:
                self._log.record_hook_error(f"Ngoại lệ trong bộ lọc phím: {exc}")
            return False
