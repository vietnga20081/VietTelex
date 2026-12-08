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
import os
import sys
from typing import Optional, Tuple

from services.logging_service import LoggingService

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_NAME = "VietTelex"


def _get_linux_autostart_dir() -> Path:
    xdg_cfg = os.environ.get("XDG_CONFIG_HOME")
    if xdg_cfg:
        return Path(xdg_cfg) / "autostart"
    return Path.home() / ".config" / "autostart"


def build_linux_desktop_entry(launch_cmd: str, app_name: str = APP_RUN_NAME) -> str:
    """Sinh nội dung tệp chuẩn Freedesktop `.desktop` cho khởi động cùng Linux Desktop."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={app_name}\n"
        "Comment=Smart Vietnamese Input & Productivity Platform\n"
        f"Exec={launch_cmd}\n"
        "Icon=viettelex\n"
        "Terminal=false\n"
        "Categories=Utility;TextTools;\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def build_launch_command(start_minimized: bool = True) -> str:
    """Tạo chuỗi lệnh khởi chạy chuẩn cho cả chế độ EXE/ELF (frozen) và chế độ Python source."""
    flag = " --minimized" if start_minimized else ""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return f'"{exe_path}"{flag}'

    main_script = (Path(__file__).resolve().parent.parent / "main.py").resolve()
    python_exe = Path(sys.executable).resolve()
    if sys.platform == "win32":
        # Ưu tiên pythonw.exe khi khởi động cùng Windows để không bật cửa sổ CMD
        pythonw = python_exe.with_name("pythonw.exe")
        launcher = pythonw if pythonw.exists() else python_exe
    else:
        launcher = python_exe
    return f'"{launcher}" "{main_script}"{flag}'


class StartupService:
    """Quản lý đăng ký khởi động cùng hệ điều hành (Windows HKCU Run / Linux XDG Autostart)."""

    def __init__(
        self,
        logging_service: Optional[LoggingService] = None,
        app_name: str = APP_RUN_NAME,
        dry_run: bool = False,
        linux_autostart_dir: Optional[Path] = None,
    ):
        self._log = logging_service
        self._app_name = app_name
        self._dry_run = dry_run
        self._dry_run_state = False
        self._linux_autostart_dir = linux_autostart_dir

    def _linux_desktop_file(self) -> Path:
        base = self._linux_autostart_dir or _get_linux_autostart_dir()
        return base / f"{self._app_name.lower()}.desktop"

    def is_enabled(self) -> bool:
        """Kiểm tra thực tế trạng thái khởi động cùng hệ thống (Windows Registry hoặc Linux `.desktop`)."""
        if self._dry_run:
            return self._dry_run_state

        if sys.platform.startswith("linux"):
            desktop_file = self._linux_desktop_file()
            return desktop_file.is_file()

        if sys.platform != "win32":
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
        """Bật hoặc tắt khởi động cùng hệ thống theo lựa chọn của người dùng."""
        if self._dry_run:
            self._dry_run_state = bool(enabled)
            return True, ""

        if sys.platform.startswith("linux"):
            try:
                desktop_file = self._linux_desktop_file()
                if enabled:
                    desktop_file.parent.mkdir(parents=True, exist_ok=True)
                    cmd = build_launch_command(start_minimized=start_minimized)
                    desktop_file.write_text(
                        build_linux_desktop_entry(cmd, app_name=self._app_name),
                        encoding="utf-8",
                    )
                    if self._log:
                        self._log.info(f"Đã bật Khởi động cùng Linux ({desktop_file}).")
                else:
                    desktop_file.unlink(missing_ok=True)
                    if self._log:
                        self._log.info("Đã tắt Khởi động cùng Linux (XDG Autostart).")
                return True, ""
            except OSError as exc:
                msg = f"Không thể cập nhật thiết lập khởi động trên Linux: {exc}"
                if self._log:
                    self._log.warning(msg)
                return False, msg

        if sys.platform != "win32":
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
