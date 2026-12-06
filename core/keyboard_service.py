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
from ctypes import wintypes
import queue
import sys
import threading
from typing import Callable, FrozenSet, Optional, Set, Tuple

from pynput import keyboard

from core.engine_loader import resolve_telex_buffer_class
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
        # Mã hóa UTF-16LE để hỗ trợ cả ký tự BMP lẫn surrogate pairs
        utf16_bytes = text.encode("utf-16-le")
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
    ):
        self._log = logging_service
        self._enabled = bool(enabled)
        self._on_toggle_requested = on_toggle_requested
        self._on_quit_requested = on_quit_requested
        self._on_status_changed = on_status_changed

        self._text_sender = text_sender or win32_send_backspaces_and_unicode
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

    def update_hotkeys(self, toggle_hotkey: str, quit_hotkey: str) -> None:
        with self._state_lock:
            self._toggle_spec = parse_hotkey_to_vk(toggle_hotkey)
            self._quit_spec = parse_hotkey_to_vk(quit_hotkey)
            self._latched_hotkey_vk = None

    def reset_buffer(self) -> None:
        with self._state_lock:
            if self._buffer is not None:
                self._buffer.reset()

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

                self._listener = keyboard.Listener(
                    on_press=self._noop_callback,
                    on_release=self._noop_callback,
                    suppress=False,
                    win32_event_filter=self._win32_event_filter,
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
            return set(), False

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

        # 2. Kiểm tra Phím tắt Bật/Tắt và Thoát (hoạt động cả khi bộ gõ đang tắt)
        with self._state_lock:
            toggle_spec = self._toggle_spec
            quit_spec = self._quit_spec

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

        # 3. Khi bộ gõ đang TẮT hoặc chưa nạp được TelexBuffer -> không can thiệp bất kỳ phím nào
        with self._state_lock:
            if not self._enabled or self._buffer is None:
                return False

            # Đồng bộ ngữ cảnh cửa sổ: nếu chuyển từ cửa sổ cũ sang cửa sổ mới thì xóa buffer
            cur_hwnd = self._read_foreground_hwnd()
            if cur_hwnd:
                if self._last_hwnd and cur_hwnd != self._last_hwnd:
                    self._buffer.reset()
                self._last_hwnd = cur_hwnd

            # 4. Đang giữ Ctrl / Alt / Win (Ctrl+C, Ctrl+V, Alt+Tab, Win+R...) -> reset buffer & cho đi qua
            if "ctrl" in active_mods or "alt" in active_mods or "win" in active_mods:
                self._buffer.reset()
                return False

            # 5. Phím Backspace -> đồng bộ buffer và cho Backspace gốc đi qua
            if vk_code == VK_BACK:
                self._buffer.backspace()
                return False

            # 6. Phím ranh giới từ, chữ số và dấu câu -> reset buffer và cho đi qua
            if vk_code in BOUNDARY_VKS or vk_code in NON_ALPHA_RESET_VKS:
                self._buffer.reset()
                return False

            # 7. Chữ cái ASCII a-z / A-Z -> đưa qua TelexBuffer
            ch = self._vk_to_ascii_letter(vk_code, shift_held=("shift" in active_mods), caps_on=caps_on)
            if ch is None:
                return False

            backspaces, insert_text, _is_boundary = self._buffer.feed(ch)
            if backspaces == 0 and insert_text == ch:
                # Không có biến đổi Telex -> để phím vật lý đi thẳng qua, độ trễ = 0
                return False

            # Có biến đổi Telex -> đẩy sang hàng đợi gửi nguyên tử và chặn phím gốc!
            self._send_queue.put((backspaces, insert_text))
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
