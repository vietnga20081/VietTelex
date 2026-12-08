# -*- coding: utf-8 -*-
"""
AppProfileService – Quản lý cấu hình thông minh theo từng ứng dụng Windows (Mốc 4 - Module C).

Đáp ứng đầy đủ Mục 4 (Module C) & Mục 5 (Game Mode) VIETTELEX_2_MASTER_PROMPT.md:
- Thêm, sửa, xóa, bật/tắt cấu hình theo tên tiến trình `.exe`.
- Nhận diện danh sách tiến trình ứng dụng đang mở trên Windows một cách an toàn
  (chỉ lấy `PID` -> tên tệp `.exe`, TUYỆT ĐỐI KHÔNG đọc tiêu đề hay nội dung văn bản cửa sổ).
- Gán chế độ Việt / Anh / Kế thừa, bật/tắt Smart Text, cho phép/chặn Clipboard,
  đánh dấu ứng dụng Game (bảo toàn WASD) và ứng dụng Loại trừ (Excluded).
- Khi rời khỏi ứng dụng có cấu hình riêng, tự động khôi phục nguyên trạng cấu hình gốc.
"""

from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass, replace
import os
from pathlib import Path
import sys
import threading
from typing import Dict, List, Optional, Set, Tuple

if sys.platform == "win32":
    from ctypes import wintypes

from core.linux_backend import linux_list_running_window_processes

from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.storage_service import StorageService

APP_PROFILES_FILENAME = "app_profiles.json"

VALID_IME_MODES = ("inherit", "vi", "en")
VALID_SMART_TEXT_MODES = ("inherit", "on", "off")
VALID_CLIPBOARD_MODES = ("inherit", "allow", "block")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def normalize_exe_name(raw_name: str) -> str:
    """Chuẩn hóa đường dẫn (Windows hoặc POSIX) hoặc tên tiến trình về khóa chuẩn `<tên>.exe` chữ thường."""
    cleaned = (raw_name or "").strip().strip('"').strip("'").replace("\\", "/")
    if not cleaned:
        return ""
    name = cleaned.split("/")[-1].lower()
    if name and not name.endswith(".exe"):
        name = f"{name}.exe"
    return name


def list_running_window_processes() -> List[str]:
    """
    Liệt kê tên các tiến trình ứng dụng đang chạy trên phiên hiện tại (Windows hoặc Linux).
    Hoàn toàn KHÔNG đọc tiêu đề hay nội dung văn bản bên trong cửa sổ.
    """
    if sys.platform.startswith("linux"):
        return linux_list_running_window_processes()
    if sys.platform != "win32":
        return []

    found_exes: Set[str] = set()
    seen_pids: Set[int] = set()
    my_pid = os.getpid()

    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        try:
            if not u32.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pval = int(pid.value)
            if not pval or pval == my_pid or pval in seen_pids:
                return True
            seen_pids.add(pval)

            hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pval)
            if not hproc:
                return True
            try:
                buf = ctypes.create_unicode_buffer(512)
                sz = wintypes.DWORD(512)
                if k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(sz)):
                    exe = normalize_exe_name(buf.value)
                    if exe and exe not in ("explorer.exe", "applicationframehost.exe", "textinputhost.exe"):
                        found_exes.add(exe)
            finally:
                k32.CloseHandle(hproc)
        except Exception:
            pass
        return True

    try:
        cb = WNDENUMPROC(_enum_cb)
        u32.EnumWindows(cb, 0)
    except Exception:
        pass

    return sorted(found_exes)


@dataclass
class AppProfile:
    exe_name: str
    display_name: str = ""
    enabled: bool = True
    ime_mode: str = "inherit"          # 'inherit' | 'vi' | 'en'
    input_method: str = "Telex"
    smart_text_mode: str = "inherit"   # 'inherit' | 'on' | 'off'
    clipboard_mode: str = "inherit"    # 'inherit' | 'allow' | 'block'
    is_game: bool = False
    is_excluded: bool = False

    def normalized(self) -> "AppProfile":
        exe = normalize_exe_name(self.exe_name)
        disp = (self.display_name or "").strip() or exe
        ime_m = self.ime_mode if self.ime_mode in VALID_IME_MODES else "inherit"
        st_m = self.smart_text_mode if self.smart_text_mode in VALID_SMART_TEXT_MODES else "inherit"
        cb_m = self.clipboard_mode if self.clipboard_mode in VALID_CLIPBOARD_MODES else "inherit"
        return AppProfile(
            exe_name=exe,
            display_name=disp,
            enabled=bool(self.enabled),
            ime_mode=ime_m,
            input_method="Telex",
            smart_text_mode=st_m,
            clipboard_mode=cb_m,
            is_game=bool(self.is_game),
            is_excluded=bool(self.is_excluded),
        )


@dataclass(frozen=True)
class ResolvedAppDecision:
    exe_name: str
    matched_profile: Optional[AppProfile]
    ime_override: Optional[bool]
    smart_text_override: Optional[bool]
    clipboard_blocked: bool
    auto_game_mode: bool
    is_excluded: bool


def default_starter_profiles() -> List[AppProfile]:
    """Các profile mẫu hữu ích theo đúng đặc tả Mục 4 (Module C) Master Prompt."""
    return [
        AppProfile(
            exe_name="winword.exe",
            display_name="Microsoft Word",
            enabled=True,
            ime_mode="vi",
            smart_text_mode="on",
            clipboard_mode="inherit",
        ),
        AppProfile(
            exe_name="excel.exe",
            display_name="Microsoft Excel",
            enabled=True,
            ime_mode="vi",
            smart_text_mode="off",  # Tránh can thiệp công thức bảng tính
            clipboard_mode="inherit",
        ),
        AppProfile(
            exe_name="code.exe",
            display_name="Visual Studio Code",
            enabled=True,
            ime_mode="inherit",
            smart_text_mode="off",  # Không làm ảnh hưởng autocomplete / phím tắt lập trình
            clipboard_mode="inherit",
        ),
        AppProfile(
            exe_name="chrome.exe",
            display_name="Google Chrome",
            enabled=True,
            ime_mode="inherit",
            smart_text_mode="inherit",
            clipboard_mode="inherit",
        ),
        AppProfile(
            exe_name="msedge.exe",
            display_name="Microsoft Edge",
            enabled=True,
            ime_mode="inherit",
            smart_text_mode="inherit",
            clipboard_mode="inherit",
        ),
    ]


class AppProfileService:
    """Quản lý danh sách App Profiles, danh sách loại trừ và phân giải trạng thái theo `.exe`."""

    def __init__(
        self,
        storage: StorageService,
        privacy: PrivacyService,
        logging_service: Optional[LoggingService] = None,
    ):
        self._storage = storage
        self._privacy = privacy
        self._log = logging_service
        self._lock = threading.RLock()
        self._profiles: Dict[str, AppProfile] = {}

        self.load()

    def load(self) -> None:
        with self._lock:
            raw = self._storage.read_json_file(APP_PROFILES_FILENAME, None)
            if isinstance(raw, list):
                loaded: Dict[str, AppProfile] = {}
                allowed = set(AppProfile.__dataclass_fields__.keys())
                for entry in raw:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        filtered = {k: v for k, v in entry.items() if k in allowed}
                        prof = AppProfile(**filtered).normalized()
                        if prof.exe_name:
                            loaded[prof.exe_name] = prof
                    except Exception:
                        continue
                self._profiles = loaded
            else:
                starters = default_starter_profiles()
                self._profiles = {p.exe_name: p.normalized() for p in starters}
                self._persist_unlocked()

            self._sync_privacy_exclusions_unlocked()

    def _persist_unlocked(self) -> bool:
        payload = [asdict(p) for p in self._profiles.values()]
        return self._storage.write_json_file(APP_PROFILES_FILENAME, payload)

    def _sync_privacy_exclusions_unlocked(self) -> None:
        """Đồng bộ mọi ứng dụng bị đánh dấu loại trừ hoặc chặn Clipboard sang PrivacyService."""
        excluded: Set[str] = set()
        for p in self._profiles.values():
            if p.enabled and (p.is_excluded or p.clipboard_mode == "block"):
                excluded.add(p.exe_name)
        self._privacy.set_user_excluded_apps(excluded)

    # ------------------------------------------------------------------
    # CRUD & Truy vấn App Profiles
    # ------------------------------------------------------------------

    def list_profiles(self, query: str = "", filter_mode: str = "all") -> List[AppProfile]:
        q = (query or "").strip().lower()
        fm = (filter_mode or "all").strip().lower()
        with self._lock:
            items = [replace(p) for p in self._profiles.values()]

        out: List[AppProfile] = []
        for p in items:
            if fm == "game" and not p.is_game:
                continue
            if fm == "excluded" and not p.is_excluded:
                continue
            if fm == "custom" and (p.is_game or p.is_excluded):
                continue
            if q and (q not in p.exe_name.lower() and q not in p.display_name.lower()):
                continue
            out.append(p)

        out.sort(key=lambda x: (not x.enabled, x.display_name.lower()))
        return out

    def get_profile(self, exe_name: str) -> Optional[AppProfile]:
        norm = normalize_exe_name(exe_name)
        with self._lock:
            p = self._profiles.get(norm)
            return replace(p) if p is not None else None

    def upsert_profile(self, profile: AppProfile) -> Tuple[Optional[AppProfile], str]:
        norm_prof = profile.normalized()
        if not norm_prof.exe_name or not norm_prof.exe_name.endswith(".exe"):
            return None, "Tên tiến trình phải có định dạng hợp lệ (ví dụ: notepad.exe, code.exe)."

        with self._lock:
            self._profiles[norm_prof.exe_name] = norm_prof
            self._sync_privacy_exclusions_unlocked()
            self._persist_unlocked()

        if self._log:
            self._log.info(f"[AppProfiles] Đã lưu cấu hình cho ứng dụng '{norm_prof.exe_name}'.")
        return replace(norm_prof), ""

    def set_profile_enabled(self, exe_name: str, enabled: bool) -> bool:
        norm = normalize_exe_name(exe_name)
        with self._lock:
            p = self._profiles.get(norm)
            if p is None:
                return False
            p.enabled = bool(enabled)
            self._sync_privacy_exclusions_unlocked()
            return self._persist_unlocked()

    def delete_profile(self, exe_name: str) -> bool:
        norm = normalize_exe_name(exe_name)
        with self._lock:
            removed = self._profiles.pop(norm, None)
            if removed is None:
                return False
            self._sync_privacy_exclusions_unlocked()
            self._persist_unlocked()

        if self._log:
            self._log.info(f"[AppProfiles] Đã xóa cấu hình ứng dụng '{norm}'.")
        return True

    def restore_default_profiles(self) -> List[AppProfile]:
        with self._lock:
            starters = default_starter_profiles()
            self._profiles = {p.exe_name: p.normalized() for p in starters}
            self._sync_privacy_exclusions_unlocked()
            self._persist_unlocked()
        if self._log:
            self._log.info("[AppProfiles] Đã khôi phục danh sách App Profiles mặc định.")
        return self.list_profiles()

    # ------------------------------------------------------------------
    # Phân giải Quyết định Ngữ cảnh Thời gian thực (O(1))
    # ------------------------------------------------------------------

    def evaluate_foreground_app(
        self,
        exe_name: str,
        *,
        profiles_feature_enabled: bool = True,
    ) -> ResolvedAppDecision:
        norm = normalize_exe_name(exe_name)
        if not profiles_feature_enabled or not norm:
            return ResolvedAppDecision(
                exe_name=norm,
                matched_profile=None,
                ime_override=None,
                smart_text_override=None,
                clipboard_blocked=False,
                auto_game_mode=False,
                is_excluded=False,
            )

        with self._lock:
            prof = self._profiles.get(norm)
            prof_copy = replace(prof) if (prof is not None and prof.enabled) else None

        if prof_copy is None:
            return ResolvedAppDecision(
                exe_name=norm,
                matched_profile=None,
                ime_override=None,
                smart_text_override=None,
                clipboard_blocked=False,
                auto_game_mode=False,
                is_excluded=False,
            )

        # Nếu là ứng dụng bị loại trừ hoàn toàn: tắt các tính năng tự động mở rộng
        if prof_copy.is_excluded:
            ime_ov = (
                True
                if prof_copy.ime_mode == "vi"
                else (False if prof_copy.ime_mode == "en" else None)
            )
            return ResolvedAppDecision(
                exe_name=norm,
                matched_profile=prof_copy,
                ime_override=ime_ov,
                smart_text_override=False,
                clipboard_blocked=True,
                auto_game_mode=prof_copy.is_game,
                is_excluded=True,
            )

        ime_ov: Optional[bool] = None
        if prof_copy.ime_mode == "vi":
            ime_ov = True
        elif prof_copy.ime_mode == "en":
            ime_ov = False
        elif prof_copy.is_game:
            # Với ứng dụng Game để 'inherit', mặc định chuyển sang Tiếng Anh để bảo toàn WASD
            ime_ov = False

        st_ov: Optional[bool] = None
        if prof_copy.is_game or prof_copy.smart_text_mode == "off":
            st_ov = False
        elif prof_copy.smart_text_mode == "on":
            st_ov = True

        clip_blocked = prof_copy.clipboard_mode == "block"

        return ResolvedAppDecision(
            exe_name=norm,
            matched_profile=prof_copy,
            ime_override=ime_ov,
            smart_text_override=st_ov,
            clipboard_blocked=clip_blocked,
            auto_game_mode=prof_copy.is_game,
            is_excluded=False,
        )
