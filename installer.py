# -*- coding: utf-8 -*-
"""
installer.py
Trình cài đặt tự động một chạm (Silent / Zero-Click Bootstrapper) cho VietTelex.

Quy trình khi người dùng tải `VietTelex_Setup.exe` về và chạy:
1. Đóng tiến trình `VietTelex.exe` cũ nếu đang chạy nền để tránh khóa tệp khi nâng cấp.
2. Giải nén toàn bộ gói ứng dụng vào `%APPDATA%\\VietTelex\\app\\`.
3. Thiết lập cấu hình `%APPDATA%\\VietTelex\\config\\settings.json` với
   `start_with_windows = True` và đăng ký khóa `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`
   để chế độ Khởi động cùng Windows luôn bật.
4. Tạo biểu tượng lối tắt `VietTelex.lnk` ngay ngoài màn hình Desktop của người dùng.
5. Tự động mở ứng dụng `VietTelex.exe` ngay sau khi hoàn tất giải nén.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Optional, Sequence
import zipfile

APP_NAME = "VietTelex"
PAYLOAD_ARCHIVE_NAME = "VietTelex_payload.zip"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def resolve_bundled_payload(custom_payload: Optional[Path] = None) -> Path:
    """Tìm tệp nén VietTelex_payload.zip được nhúng bên trong bộ cài PyInstaller."""
    if custom_payload is not None:
        return Path(custom_payload)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / PAYLOAD_ARCHIVE_NAME
        if candidate.exists():
            return candidate

    local_build = Path(__file__).resolve().parent / "build" / PAYLOAD_ARCHIVE_NAME
    if local_build.exists():
        return local_build

    return Path(__file__).resolve().parent / PAYLOAD_ARCHIVE_NAME


def get_windows_desktop_dir() -> Path:
    """Lấy đường dẫn thư mục Desktop thực tế của Windows (hỗ trợ cả OneDrive Desktop)."""
    if sys.platform == "win32":
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x0010
        res = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        if res == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Desktop"


def stop_running_viettelex() -> None:
    """Dừng phiên bản VietTelex đang chạy nền (nếu có) trước khi ghi đè tệp cài đặt."""
    if sys.platform != "win32":
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "VietTelex.exe"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            timeout=5,
            check=False,
        )
        time.sleep(0.25)
    except Exception:
        pass


def ensure_startup_config_and_registry(
    base_appdata_dir: Path,
    installed_exe: Path,
    skip_registry: bool = False,
) -> None:
    """
    Đảm bảo `start_with_windows` luôn bật trong `settings.json` và ghi khóa `HKCU\\...\\Run`.
    """
    config_dir = base_appdata_dir / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_file = config_dir / "settings.json"

    data = {
        "ime_enabled": True,
        "input_mode": "Telex",
        "start_with_windows": True,
        "start_minimized": False,
        "minimize_to_tray_on_close": True,
        "auto_save": True,
        "toggle_hotkey": "Ctrl+Shift+V",
        "quit_hotkey": "Ctrl+Shift+Q",
        "clipboard_hotkey": "Ctrl+Shift+C",
        "command_palette_hotkey": "Ctrl+Shift+Space",
        "game_mode_hotkey": "Ctrl+Shift+G",
        "theme": "light",
        "notify_on_toggle": True,
        "show_tray_status": True,
        "notify_on_minimize": True,
        "smart_text_enabled": True,
        "smart_text_trigger": "space",
        "clipboard_enabled": False,
        "clipboard_paused": False,
        "clipboard_max_items": 200,
        "clipboard_retention_days": 30,
        "app_profiles_enabled": True,
        "analytics_enabled": True,
        "game_mode_enabled": False,
        "focus_mode_enabled": False,
        "ai_enabled": False,
    }

    if config_file.exists():
        try:
            existing = json.loads(config_file.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                data.update(existing)
        except Exception:
            pass

    # Luôn bật chế độ khởi động cùng Windows theo yêu cầu sản phẩm
    data["start_with_windows"] = True
    config_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    if skip_registry or sys.platform != "win32":
        return

    import winreg

    flag = " --minimized" if data.get("start_minimized") else ""
    launch_cmd = f'"{installed_exe.resolve()}"{flag}'
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        RUN_KEY_PATH,
        0,
        winreg.KEY_SET_VALUE | winreg.KEY_READ,
    ) as key:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, launch_cmd)


def create_desktop_shortcut(installed_exe: Path, desktop_dir: Optional[Path] = None) -> Path:
    """Tạo lối tắt `VietTelex.lnk` ngoài màn hình Desktop thông qua Windows Script Host COM."""
    target_desktop = Path(desktop_dir) if desktop_dir is not None else get_windows_desktop_dir()
    target_desktop.mkdir(parents=True, exist_ok=True)
    shortcut_path = target_desktop / f"{APP_NAME}.lnk"

    if sys.platform != "win32":
        return shortcut_path

    env = os.environ.copy()
    env["VT_LNK"] = str(shortcut_path.resolve())
    env["VT_EXE"] = str(installed_exe.resolve())
    env["VT_WORKDIR"] = str(installed_exe.resolve().parent)

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$s = $ws.CreateShortcut($env:VT_LNK); "
        "$s.TargetPath = $env:VT_EXE; "
        "$s.WorkingDirectory = $env:VT_WORKDIR; "
        "$s.IconLocation = ($env:VT_EXE + ',0'); "
        "$s.Description = 'VietTelex - Bộ gõ tiếng Việt Telex'; "
        "$s.Save()"
    )

    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-Command",
            ps_script,
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
        timeout=15,
        check=True,
    )
    return shortcut_path


def perform_install(
    payload_zip: Optional[Path] = None,
    target_root: Optional[Path] = None,
    desktop_dir: Optional[Path] = None,
    launch_after_install: bool = True,
    launch_args: Optional[Sequence[str]] = None,
    skip_registry: bool = False,
) -> Path:
    """
    Thực hiện trọn vẹn quy trình cài đặt và trả về đường dẫn `VietTelex.exe` đã giải nén.
    """
    archive = resolve_bundled_payload(payload_zip)
    if not archive.exists():
        raise FileNotFoundError(f"Không tìm thấy gói dữ liệu cài đặt: {archive}")

    if target_root is not None:
        base_dir = Path(target_root)
    else:
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise RuntimeError("Không xác định được biến môi trường %APPDATA%.")
        base_dir = Path(appdata) / APP_NAME

    app_dir = base_dir / "app"
    staging_dir = base_dir / "app_staging"

    if target_root is None:
        stop_running_viettelex()

    # Giải nén an toàn vào thư mục tạm cùng ổ đĩa rồi hoán đổi sang `app/`
    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive, "r") as zf:
        zf.extractall(staging_dir)

    if app_dir.exists():
        shutil.rmtree(app_dir, ignore_errors=True)
    staging_dir.rename(app_dir)

    # Xóa cờ portable.flag (nếu có) để bản cài đặt dùng chuẩn %APPDATA%\VietTelex\config & logs
    portable_flag = app_dir / "portable.flag"
    if portable_flag.exists():
        portable_flag.unlink(missing_ok=True)

    installed_exe = app_dir / f"{APP_NAME}.exe"
    if not installed_exe.exists():
        raise FileNotFoundError(f"Giải nén hoàn tất nhưng thiếu tệp thực thi: {installed_exe}")

    ensure_startup_config_and_registry(
        base_appdata_dir=base_dir,
        installed_exe=installed_exe,
        skip_registry=skip_registry,
    )
    create_desktop_shortcut(installed_exe=installed_exe, desktop_dir=desktop_dir)

    if launch_after_install:
        cmd = [str(installed_exe)]
        if launch_args:
            cmd.extend(launch_args)
        subprocess.Popen(cmd, cwd=str(app_dir))

    return installed_exe


def _show_error_dialog(message: str) -> None:
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(
            None,
            f"Quá trình cài đặt VietTelex gặp sự cố:\n\n{message}",
            "Lỗi cài đặt VietTelex",
            0x00000010,  # MB_ICONERROR
        )


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Trình cài đặt tự động VietTelex")
    parser.add_argument("--target-dir", type=str, default=None, help="Ghi đè thư mục cài đặt (dùng cho kiểm thử)")
    parser.add_argument("--desktop-dir", type=str, default=None, help="Ghi đè thư mục Desktop (dùng cho kiểm thử)")
    parser.add_argument("--no-launch", action="store_true", help="Không tự động mở ứng dụng sau khi giải nén")
    parser.add_argument("--smoke-test-installed", action="store_true", help="Mở bản vừa cài ở chế độ --smoke-test")
    parser.add_argument("--skip-registry", action="store_true", help="Bỏ qua ghi Registry (dùng cho kiểm thử cô lập)")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        extra_args = ["--smoke-test"] if args.smoke_test_installed else None
        perform_install(
            target_root=Path(args.target_dir) if args.target_dir else None,
            desktop_dir=Path(args.desktop_dir) if args.desktop_dir else None,
            launch_after_install=not args.no_launch,
            launch_args=extra_args,
            skip_registry=args.skip_registry,
        )
        return 0
    except Exception as exc:
        if not args.target_dir:
            _show_error_dialog(str(exc))
        else:
            print(f"[Installer Error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
