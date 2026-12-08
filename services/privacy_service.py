# -*- coding: utf-8 -*-
"""
Dịch vụ Bảo mật & Quyền riêng tư (Privacy First Gate) cho VietTelex 2.0.

Đảm bảo tuân thủ nghiêm ngặt Mục 8 VIETTELEX_2_MASTER_PROMPT.md:
- Clipboard History bắt buộc là Opt-in (tắt mặc định cho tới khi người dùng bật).
- Không bung gõ tắt Smart Text trong ô mật khẩu (ES_PASSWORD) hoặc ứng dụng nhạy cảm.
- Không lưu mật khẩu từ các trình quản lý mật khẩu (tôn trọng cờ Clipboard bảo mật của Windows).
- Không gửi bất kỳ dữ liệu nào ra Internet mặc định.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Callable, FrozenSet, Iterable, Optional, Set

if sys.platform == "win32":
    from ctypes import wintypes

from services.storage_service import StorageService

# Danh sách tiến trình nhạy cảm mặc định luôn được bảo vệ (trình quản lý mật khẩu, UAC, RDP...)
DEFAULT_SENSITIVE_PROCESSES: FrozenSet[str] = frozenset(
    {
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
        "dashlane.exe",
        "roboform.exe",
        "enpass.exe",
        "credentialuibroker.exe",
        "consent.exe",
        "logonui.exe",
    }
)

# Các tên định dạng Clipboard chuẩn trên Windows 10/11 báo hiệu nội dung nhạy cảm / mật khẩu
SENSITIVE_CLIPBOARD_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "ClipboardViewerIgnore",
)

GWL_STYLE = -16
ES_PASSWORD = 0x0020

if sys.platform == "win32":

    class _RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class _GUITHREADINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hwndActive", wintypes.HWND),
            ("hwndFocus", wintypes.HWND),
            ("hwndCapture", wintypes.HWND),
            ("hwndMenuOwner", wintypes.HWND),
            ("hwndMoveSize", wintypes.HWND),
            ("hwndCaret", wintypes.HWND),
            ("rcCaret", _RECT),
        ]


def win32_is_password_control_focused() -> bool:
    """
    Kiểm tra siêu nhẹ (< 5 µs) xem ô nhập liệu đang nhận focus có cờ Win32 `ES_PASSWORD` hay không.
    Hoàn toàn KHÔNG đọc văn bản bên trong cửa sổ.
    """
    if sys.platform != "win32":
        return False
    try:
        u32 = ctypes.windll.user32
        fg_hwnd = u32.GetForegroundWindow()
        if not fg_hwnd:
            return False
        tid = u32.GetWindowThreadProcessId(fg_hwnd, None)
        if not tid:
            return False

        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(_GUITHREADINFO)
        if not u32.GetGUIThreadInfo(tid, ctypes.byref(info)):
            return False

        focus_hwnd = info.hwndFocus or fg_hwnd
        if not focus_hwnd:
            return False

        # Chỉ kiểm tra cờ ES_PASSWORD trên lớp điều khiển Edit / RichEdit (tránh trùng bit kiểu của Button/Static)
        cls_buf = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(focus_hwnd, cls_buf, 64)
        cls_name = cls_buf.value.lower()
        if "edit" not in cls_name:
            return False

        style = u32.GetWindowLongW(focus_hwnd, GWL_STYLE)
        return bool(style & ES_PASSWORD)
    except Exception:
        return False


def win32_clipboard_has_sensitive_marker() -> bool:
    """
    Kiểm tra xem dữ liệu hiện tại trong Clipboard có gắn cờ bảo mật của trình quản lý mật khẩu không.
    """
    if sys.platform != "win32":
        return False
    try:
        u32 = ctypes.windll.user32
        fmt_exclude = u32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
        if fmt_exclude and u32.IsClipboardFormatAvailable(fmt_exclude):
            return True

        fmt_ignore = u32.RegisterClipboardFormatW("ClipboardViewerIgnore")
        if fmt_ignore and u32.IsClipboardFormatAvailable(fmt_ignore):
            return True
        return False
    except Exception:
        return False


@dataclass(frozen=True)
class PrivacyFootprint:
    data_directory: str
    database_size_bytes: int
    clipboard_items_count: int
    daily_metrics_days: int
    excluded_apps_count: int


class PrivacyService:
    """Cổng kiểm tra tập trung về quyền riêng tư cho Smart Text, Clipboard, Analytics và AI."""

    def __init__(
        self,
        user_excluded_apps: Optional[Iterable[str]] = None,
        password_focus_detector: Optional[Callable[[], bool]] = None,
        sensitive_clipboard_detector: Optional[Callable[[], bool]] = None,
    ):
        self._user_excluded: Set[str] = {
            self._norm_exe(x) for x in (user_excluded_apps or []) if self._norm_exe(x)
        }
        self._password_detector = password_focus_detector or win32_is_password_control_focused
        self._sensitive_clip_detector = (
            sensitive_clipboard_detector or win32_clipboard_has_sensitive_marker
        )

    @staticmethod
    def _norm_exe(exe_name: str) -> str:
        if not exe_name:
            return ""
        cleaned = exe_name.strip().strip('"').strip("'").replace("\\", "/")
        base = cleaned.split("/")[-1].lower()
        return base

    def set_user_excluded_apps(self, apps: Iterable[str]) -> None:
        self._user_excluded = {self._norm_exe(x) for x in apps if self._norm_exe(x)}

    def get_user_excluded_apps(self) -> Set[str]:
        return set(self._user_excluded)

    def is_app_excluded(self, exe_name: str) -> bool:
        norm = self._norm_exe(exe_name)
        if not norm:
            return False
        candidates = {norm}
        if "." not in norm:
            candidates.add(f"{norm}.exe")
        elif norm.endswith(".exe"):
            candidates.add(norm[:-4])
        return bool(candidates & DEFAULT_SENSITIVE_PROCESSES) or bool(candidates & self._user_excluded)

    def is_password_field_active(self) -> bool:
        return bool(self._password_detector())

    def can_expand_smart_text(
        self,
        smart_text_enabled: bool,
        game_mode_active: bool = False,
        foreground_exe: str = "",
    ) -> bool:
        if not smart_text_enabled or game_mode_active:
            return False
        if self.is_app_excluded(foreground_exe):
            return False
        if self.is_password_field_active():
            return False
        return True

    def can_capture_clipboard(
        self,
        clipboard_opt_in_enabled: bool,
        clipboard_paused: bool = False,
        foreground_exe: str = "",
    ) -> bool:
        # Bắt buộc Opt-in rõ ràng từ người dùng
        if not clipboard_opt_in_enabled or clipboard_paused:
            return False
        if self.is_app_excluded(foreground_exe):
            return False
        if self._sensitive_clip_detector():
            return False
        return True

    def get_footprint(self, storage: StorageService) -> PrivacyFootprint:
        db_size = storage.db_path.stat().st_size if storage.db_path.exists() else 0
        clip_row = storage.query_one("SELECT COUNT(*) AS cnt FROM clipboard_items;")
        met_row = storage.query_one("SELECT COUNT(*) AS cnt FROM daily_metrics;")
        return PrivacyFootprint(
            data_directory=str(storage.base_dir),
            database_size_bytes=db_size,
            clipboard_items_count=int(clip_row["cnt"]) if clip_row else 0,
            daily_metrics_days=int(met_row["cnt"]) if met_row else 0,
            excluded_apps_count=len(DEFAULT_SENSITIVE_PROCESSES | self._user_excluded),
        )
