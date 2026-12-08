# -*- coding: utf-8 -*-
"""
Hạ tầng Tương thích Hệ điều hành Linux cho VietTelex 2.0 (`core/linux_backend.py`).

Cung cấp đầy đủ các thành phần tương đương Win32 trên môi trường Linux Desktop (X11 / Wayland):
1. Ánh xạ sự kiện phím `pynput` (`Key` / `KeyCode` / X11 keysym) sang mã `VK_*` chuẩn của `KeyboardService`.
2. Bộ theo dõi trạng thái phím bổ trợ (`Ctrl`, `Alt`, `Shift`, `Super/Win`, `CapsLock`) và chốt chống tự lặp
   (`InjectionGuard`) khi phát phím tổng hợp trên X11 XRecord / Wayland.
3. Chuỗi phát phím Unicode & `Backspace` đa tầng trên Linux:
   - Ưu tiên `xdotool` trên phiên X11 (`$DISPLAY`).
   - Hỗ trợ `wtype` trên phiên Wayland (`$WAYLAND_DISPLAY`).
   - Tự động fallback sang `pynput.keyboard.Controller` thuần Python nếu máy chưa cài công cụ phụ trợ.
4. Nhận diện cửa sổ đang hoạt động & tên tiến trình qua `xdotool`/`xprop` + `/proc/<pid>/comm` và `psutil`
   (tuyệt đối KHÔNG đọc tiêu đề hay nội dung văn bản bên trong cửa sổ).
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import List, Optional, Set, Tuple

from pynput import keyboard

# Đồng bộ mã phím VK chuẩn với core/keyboard_service.py
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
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

_CHAR_TO_OEM_VK = {
    ";": 0xBA,
    ":": 0xBA,
    "=": 0xBB,
    "+": 0xBB,
    ",": 0xBC,
    "<": 0xBC,
    "-": 0xBD,
    "_": 0xBD,
    ".": 0xBE,
    ">": 0xBE,
    "/": 0xBF,
    "?": 0xBF,
    "`": 0xC0,
    "~": 0xC0,
    "[": 0xDB,
    "{": 0xDB,
    "\\": 0xDC,
    "|": 0xDC,
    "]": 0xDD,
    "}": 0xDD,
    "'": 0xDE,
    '"': 0xDE,
}

_SHIFTED_DIGIT_TO_VK = {
    ")": 0x30,
    "!": 0x31,
    "@": 0x32,
    "#": 0x33,
    "$": 0x34,
    "%": 0x35,
    "^": 0x36,
    "&": 0x37,
    "*": 0x38,
    "(": 0x39,
}

_LINUX_SYSTEM_DAEMONS = frozenset(
    {
        "systemd",
        "dbus-daemon",
        "gnome-shell",
        "plasmashell",
        "kwin_x11",
        "kwin_wayland",
        "xfwm4",
        "xfdesktop",
        "mutter",
        "xorg",
        "xwayland",
        "pipewire",
        "wireplumber",
        "pulseaudio",
        "ibus-daemon",
        "fcitx5",
        "viettelex",
        "python",
        "python3",
    }
)


def _build_special_key_map() -> dict:
    mapping = {
        keyboard.Key.backspace: VK_BACK,
        keyboard.Key.tab: VK_TAB,
        keyboard.Key.enter: VK_RETURN,
        keyboard.Key.shift: VK_SHIFT,
        keyboard.Key.ctrl: VK_CONTROL,
        keyboard.Key.alt: VK_MENU,
        keyboard.Key.caps_lock: VK_CAPITAL,
        keyboard.Key.esc: VK_ESCAPE,
        keyboard.Key.space: VK_SPACE,
        keyboard.Key.page_up: VK_PRIOR,
        keyboard.Key.page_down: VK_NEXT,
        keyboard.Key.end: VK_END,
        keyboard.Key.home: VK_HOME,
        keyboard.Key.left: VK_LEFT,
        keyboard.Key.up: VK_UP,
        keyboard.Key.right: VK_RIGHT,
        keyboard.Key.down: VK_DOWN,
        keyboard.Key.delete: VK_DELETE,
    }
    optional_attrs = (
        ("shift_l", VK_LSHIFT),
        ("shift_r", VK_RSHIFT),
        ("ctrl_l", VK_LCONTROL),
        ("ctrl_r", VK_RCONTROL),
        ("alt_l", VK_LMENU),
        ("alt_r", VK_RMENU),
        ("alt_gr", VK_RMENU),
        ("cmd", VK_LWIN),
        ("cmd_l", VK_LWIN),
        ("cmd_r", VK_RWIN),
    )
    for attr_name, vk_val in optional_attrs:
        key_obj = getattr(keyboard.Key, attr_name, None)
        if key_obj is not None:
            mapping[key_obj] = vk_val

    for idx in range(1, 13):
        fk = getattr(keyboard.Key, f"f{idx}", None)
        if fk is not None:
            mapping[fk] = 0x6F + idx
    return mapping


_SPECIAL_KEY_TO_VK = _build_special_key_map()


def pynput_key_to_vk(key: object) -> Optional[int]:
    """Chuyển đối tượng `Key` hoặc `KeyCode` của `pynput` trên Linux sang mã `VK_*` chuẩn."""
    if key in _SPECIAL_KEY_TO_VK:
        return _SPECIAL_KEY_TO_VK[key]

    char = getattr(key, "char", None)
    if isinstance(char, str) and len(char) == 1:
        # Ký tự điều khiển ASCII khi giữ Ctrl+A..Z (\x01..\x1a)
        code = ord(char)
        if 1 <= code <= 26:
            return 0x40 + code
        if "a" <= char <= "z" or "A" <= char <= "Z":
            return ord(char.upper())
        if "0" <= char <= "9":
            return ord(char)
        if char in _SHIFTED_DIGIT_TO_VK:
            return _SHIFTED_DIGIT_TO_VK[char]
        if char in _CHAR_TO_OEM_VK:
            return _CHAR_TO_OEM_VK[char]

    vk = getattr(key, "vk", None)
    if isinstance(vk, int):
        # X11 KeySym cho chữ cái Latin thường (0x61..0x7a) hoặc hoa (0x41..0x5a)
        if 0x61 <= vk <= 0x7A:
            return vk - 32
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
            return vk
        # X11 KeySym F1..F12 (0xFFBE..0xFFC9)
        if 0xFFBE <= vk <= 0xFFC9:
            return 0x70 + (vk - 0xFFBE)

    return None


class LinuxKeyStateTracker:
    """
    Theo dõi trạng thái phím bổ trợ (`ctrl`, `alt`, `shift`, `win`), `CapsLock`
    và cửa sổ chống tự hook (`is_injecting`) cho phiên Linux.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mods: Set[str] = set()
        self._caps_on: bool = False
        self._inject_depth: int = 0
        self._ignore_until_monotonic: float = 0.0

    def update_from_vk(self, vk_code: int, is_press: bool) -> None:
        mod_name: Optional[str] = None
        if vk_code in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
            mod_name = "ctrl"
        elif vk_code in (VK_MENU, VK_LMENU, VK_RMENU):
            mod_name = "alt"
        elif vk_code in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
            mod_name = "shift"
        elif vk_code in (VK_LWIN, VK_RWIN):
            mod_name = "win"

        with self._lock:
            if mod_name is not None:
                if is_press:
                    self._mods.add(mod_name)
                else:
                    self._mods.discard(mod_name)
            elif vk_code == VK_CAPITAL and is_press:
                self._caps_on = not self._caps_on

    def query_modifiers(self) -> Tuple[Set[str], bool]:
        with self._lock:
            return set(self._mods), self._caps_on

    def reset_modifiers(self) -> None:
        with self._lock:
            self._mods.clear()

    def begin_injection(self) -> None:
        with self._lock:
            self._inject_depth += 1

    def end_injection(self, cooldown_sec: float = 0.035) -> None:
        with self._lock:
            self._inject_depth = max(0, self._inject_depth - 1)
            self._ignore_until_monotonic = max(
                self._ignore_until_monotonic,
                time.monotonic() + max(0.0, cooldown_sec),
            )

    @property
    def is_injecting(self) -> bool:
        with self._lock:
            if self._inject_depth > 0:
                return True
            return time.monotonic() < self._ignore_until_monotonic


def _detect_display_server() -> str:
    session_type = os.environ.get("XDG_SESSION_TYPE", "").strip().lower()
    if session_type in ("wayland", "x11"):
        return session_type
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


def linux_send_backspaces_and_unicode(
    backspaces: int,
    text: str,
    tracker: Optional[LinuxKeyStateTracker] = None,
) -> bool:
    """
    Phát `backspaces` phím xóa lùi và chuỗi Unicode `text` trên Linux Desktop.
    Hỗ trợ đa dòng an toàn bằng `Shift+Enter` giống hệt hành vi trên Windows.
    """
    bs_count = max(0, int(backspaces))
    if bs_count == 0 and not text:
        return True

    normalized_text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    segments = normalized_text.split("\n") if normalized_text else []

    if tracker is not None:
        tracker.begin_injection()

    try:
        server = _detect_display_server()
        xdotool_bin = shutil.which("xdotool")
        wtype_bin = shutil.which("wtype")

        # 1. Wayland ưu tiên wtype nếu có
        if server == "wayland" and wtype_bin:
            cmd: List[str] = [wtype_bin]
            for _ in range(bs_count):
                cmd.extend(["-k", "BackSpace"])
            if not segments:
                res = subprocess.run(cmd, check=False, timeout=2.0)
                return res.returncode == 0

            if bs_count > 0:
                subprocess.run(cmd, check=False, timeout=2.0)
            for idx, seg in enumerate(segments):
                if idx > 0:
                    subprocess.run(
                        [wtype_bin, "-M", "shift", "-k", "Return", "-m", "shift"],
                        check=False,
                        timeout=2.0,
                    )
                if seg:
                    res = subprocess.run([wtype_bin, "--", seg], check=False, timeout=2.0)
                    if res.returncode != 0:
                        return False
            return True

        # 2. X11 (hoặc XWayland) ưu tiên xdotool tốc độ cao
        if xdotool_bin and os.environ.get("DISPLAY"):
            if bs_count > 0:
                bs_cmd = [xdotool_bin, "key", "--clearmodifiers", "--delay", "0"] + [
                    "BackSpace"
                ] * bs_count
                res = subprocess.run(bs_cmd, check=False, timeout=2.0)
                if res.returncode != 0:
                    return False

            for idx, seg in enumerate(segments):
                if idx > 0:
                    res = subprocess.run(
                        [xdotool_bin, "key", "--clearmodifiers", "shift+Return"],
                        check=False,
                        timeout=2.0,
                    )
                    if res.returncode != 0:
                        return False
                if seg:
                    res = subprocess.run(
                        [xdotool_bin, "type", "--clearmodifiers", "--delay", "0", "--", seg],
                        check=False,
                        timeout=2.0,
                    )
                    if res.returncode != 0:
                        return False
            return True

        # 3. Fallback thuần Python qua pynput.keyboard.Controller
        ctrl = keyboard.Controller()
        for _ in range(bs_count):
            ctrl.press(keyboard.Key.backspace)
            ctrl.release(keyboard.Key.backspace)

        for idx, seg in enumerate(segments):
            if idx > 0:
                with ctrl.pressed(keyboard.Key.shift):
                    ctrl.press(keyboard.Key.enter)
                    ctrl.release(keyboard.Key.enter)
            if seg:
                ctrl.type(seg)
        return True
    except Exception:
        return False
    finally:
        if tracker is not None:
            tracker.end_injection()


def linux_send_ctrl_v(tracker: Optional[LinuxKeyStateTracker] = None) -> bool:
    """Phát tổ hợp `Ctrl+V` trên Linux để dán nhanh nội dung từ Clipboard."""
    if tracker is not None:
        tracker.begin_injection()

    try:
        server = _detect_display_server()
        wtype_bin = shutil.which("wtype")
        xdotool_bin = shutil.which("xdotool")

        if server == "wayland" and wtype_bin:
            res = subprocess.run(
                [wtype_bin, "-M", "ctrl", "v", "-m", "ctrl"],
                check=False,
                timeout=2.0,
            )
            return res.returncode == 0

        if xdotool_bin and os.environ.get("DISPLAY"):
            res = subprocess.run(
                [xdotool_bin, "key", "--clearmodifiers", "ctrl+v"],
                check=False,
                timeout=2.0,
            )
            return res.returncode == 0

        ctrl = keyboard.Controller()
        with ctrl.pressed(keyboard.Key.ctrl):
            ctrl.press("v")
            ctrl.release("v")
        return True
    except Exception:
        return False
    finally:
        if tracker is not None:
            tracker.end_injection()


def _proc_name_from_pid(pid: int) -> str:
    """Đọc tên tiến trình trên Linux từ `/proc/<pid>/exe` hoặc `/proc/<pid>/comm` (không đọc cửa sổ)."""
    if pid <= 0:
        return ""
    exe_link = Path(f"/proc/{pid}/exe")
    try:
        if exe_link.exists():
            resolved = os.readlink(str(exe_link))
            name = Path(resolved).name.lower()
            if name:
                return name
    except OSError:
        pass

    comm_file = Path(f"/proc/{pid}/comm")
    try:
        if comm_file.exists():
            name = comm_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
            if name:
                return name
    except OSError:
        pass
    return ""


def linux_get_external_foreground_window() -> int:
    """
    Trả về mã cửa sổ X11 đang active nếu không thuộc tiến trình VietTelex hiện tại;
    ngược lại trả về `0`.
    """
    xdotool_bin = shutil.which("xdotool")
    if not xdotool_bin or not os.environ.get("DISPLAY"):
        return 0
    try:
        win_res = subprocess.run(
            [xdotool_bin, "getactivewindow"],
            capture_output=True,
            text=True,
            check=False,
            timeout=0.4,
        )
        if win_res.returncode != 0 or not win_res.stdout.strip():
            return 0
        win_id = int(win_res.stdout.strip(), 0)
        if win_id <= 0:
            return 0

        pid_res = subprocess.run(
            [xdotool_bin, "getwindowpid", str(win_id)],
            capture_output=True,
            text=True,
            check=False,
            timeout=0.4,
        )
        if pid_res.returncode == 0 and pid_res.stdout.strip():
            if int(pid_res.stdout.strip()) == os.getpid():
                return 0
        return win_id
    except Exception:
        return 0


def linux_get_process_from_window(win_id: int) -> str:
    """Lấy tên tiến trình (chuẩn hóa dạng `<tên>.exe` để khớp chung bộ hồ sơ đa nền tảng) từ `win_id`."""
    if win_id <= 0:
        return ""
    xdotool_bin = shutil.which("xdotool")
    if not xdotool_bin or not os.environ.get("DISPLAY"):
        return ""
    try:
        pid_res = subprocess.run(
            [xdotool_bin, "getwindowpid", str(win_id)],
            capture_output=True,
            text=True,
            check=False,
            timeout=0.4,
        )
        if pid_res.returncode != 0 or not pid_res.stdout.strip():
            return ""
        pid = int(pid_res.stdout.strip())
        raw_name = _proc_name_from_pid(pid)
        if not raw_name:
            return ""
        return raw_name if raw_name.endswith(".exe") else f"{raw_name}.exe"
    except Exception:
        return ""


def linux_restore_window_focus(win_id: int) -> None:
    """Đưa tiêu điểm bàn phím trở lại cửa sổ `win_id` trước khi dán từ Clipboard / Command Palette."""
    if win_id <= 0 or not os.environ.get("DISPLAY"):
        return
    xdotool_bin = shutil.which("xdotool")
    if xdotool_bin:
        try:
            subprocess.run(
                [xdotool_bin, "windowactivate", "--sync", str(win_id)],
                check=False,
                timeout=0.8,
            )
            return
        except Exception:
            pass

    wmctrl_bin = shutil.which("wmctrl")
    if wmctrl_bin:
        try:
            subprocess.run([wmctrl_bin, "-i", "-a", hex(win_id)], check=False, timeout=0.8)
        except Exception:
            pass


def linux_list_running_window_processes() -> List[str]:
    """
    Liệt kê các tiến trình người dùng đang chạy trên phiên Linux (chuẩn hóa sang khóa hồ sơ `<name>.exe`).
    """
    found: Set[str] = set()
    my_uid = getattr(os, "getuid", lambda: -1)()
    my_pid = os.getpid()

    try:
        import psutil

        for proc in psutil.process_iter(["pid", "name", "uids"]):
            try:
                info = proc.info
                if info["pid"] == my_pid:
                    continue
                uids = info.get("uids")
                if my_uid >= 0 and uids is not None and getattr(uids, "real", my_uid) != my_uid:
                    continue
                name = (info.get("name") or "").strip().lower()
                if not name or name.startswith("kworker") or name in _LINUX_SYSTEM_DAEMONS:
                    continue
                norm = name if name.endswith(".exe") else f"{name}.exe"
                found.add(norm)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except ImportError:
        pass

    return sorted(found)
