# -*- coding: utf-8 -*-
"""
Dịch vụ quản lý khởi động cùng Windows ở cấp độ người dùng hiện tại (User-mode).

Tuân thủ Mục 7 & Mục 11 Master Prompt:
- Chỉ tác động khóa HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run khi người dùng bật/tắt.
- Không yêu cầu quyền Administrator.
- Không cài đặt Windows Service.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Optional, Tuple

from services.logging_service import LoggingService

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_NAME = "VietTelex"


def build_launch_command(start_minimized: bool = True) -> str:
    """Tạo chuỗi lệnh khởi chạy chuẩn cho cả chế độ EXE (frozen) và chế độ Python source."""
    flag = " --minimized" if start_minimized else ""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return f'"{exe_path}"{flag}'

    main_script = (Path(__file__).resolve().parent.parent / "main.py").resolve()
    python_exe = Path(sys.executable).resolve()
    # Ưu tiên pythonw.exe khi khởi động cùng Windows để không bật cửa sổ CMD
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else python_exe
    return f'"{launcher}" "{main_script}"{flag}'


class StartupService:
    """Quản lý đăng ký khởi động cùng Windows cho người dùng hiện tại."""

    def __init__(
        self,
        logging_service: Optional[LoggingService] = None,
        app_name: str = APP_RUN_NAME,
        dry_run: bool = False,
    ):
        self._log = logging_service
        self._app_name = app_name
        self._dry_run = dry_run
        self._dry_run_state = False

    def is_enabled(self) -> bool:
        """Kiểm tra thực tế khóa khởi động của VietTelex có đang tồn tại trong HKCU\\...\\Run hay không."""
        if self._dry_run or sys.platform != "win32":
            return self._dry_run_state

        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                RUN_KEY_PATH,
                0,
                winreg.KEY_READ,
            ) as key:
                val, _ = winreg.QueryValueEx(key, self._app_name)
                return bool(val and str(val).strip())
        except FileNotFoundError:
            return False
        except OSError as exc:
            if self._log:
                self._log.warning(f"Không thể đọc trạng thái khởi động Windows: {exc}")
            return False

    def set_enabled(self, enabled: bool, start_minimized: bool = True) -> Tuple[bool, str]:
        """Bật hoặc tắt khởi động cùng Windows theo lựa chọn của người dùng."""
        if self._dry_run or sys.platform != "win32":
            self._dry_run_state = bool(enabled)
            return True, ""

        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE | winreg.KEY_READ,
            ) as key:
                if enabled:
                    cmd = build_launch_command(start_minimized=start_minimized)
                    winreg.SetValueEx(key, self._app_name, 0, winreg.REG_SZ, cmd)
                    if self._log:
                        self._log.info("Đã bật tùy chọn Khởi động cùng Windows (HKCU Run).")
                else:
                    try:
                        winreg.DeleteValue(key, self._app_name)
                        if self._log:
                            self._log.info("Đã tắt tùy chọn Khởi động cùng Windows (HKCU Run).")
                    except FileNotFoundError:
                        pass
            return True, ""
        except OSError as exc:
            msg = f"Không thể cập nhật thiết lập khởi động cùng Windows: {exc}"
            if self._log:
                self._log.warning(msg)
            return False, msg
