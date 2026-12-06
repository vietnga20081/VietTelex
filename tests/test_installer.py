# -*- coding: utf-8 -*-
"""
Kiểm thử tự động cho trình cài đặt một chạm `installer.py`:
- Giải nén gói ứng dụng vào thư mục đích (%APPDATA% giả lập).
- Đảm bảo `settings.json` luôn có `start_with_windows = True` (kể cả khi file cũ đang tắt).
- Tạo thành công tệp lối tắt `VietTelex.lnk` thực tế trên Windows.
"""

import json
from pathlib import Path
import sys
import zipfile

import pytest

from installer import perform_install


def test_installer_extracts_creates_shortcut_and_enforces_startup(tmp_path: Path):
    # Tạo một gói payload zip giả lập cấu trúc dist/VietTelex/
    fake_payload = tmp_path / "VietTelex_payload.zip"
    with zipfile.ZipFile(fake_payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("VietTelex.exe", b"MZ_FAKE_EXE_HEADER")
        zf.writestr("_internal/telex_engine.pyc", b"FAKE_BYTECODE")
        zf.writestr("portable.flag", "portable=1\n")

    fake_appdata = tmp_path / "Roaming" / "VietTelex"
    # Giả lập người dùng từng có settings.json cũ với start_with_windows = False
    old_cfg_dir = fake_appdata / "config"
    old_cfg_dir.mkdir(parents=True, exist_ok=True)
    (old_cfg_dir / "settings.json").write_text(
        json.dumps({"start_with_windows": False, "theme": "dark"}),
        encoding="utf-8",
    )

    fake_desktop = tmp_path / "Desktop"

    installed_exe = perform_install(
        payload_zip=fake_payload,
        target_root=fake_appdata,
        desktop_dir=fake_desktop,
        launch_after_install=False,
        skip_registry=True,
    )

    assert installed_exe == fake_appdata / "app" / "VietTelex.exe"
    assert installed_exe.exists()
    assert (fake_appdata / "app" / "_internal" / "telex_engine.pyc").exists()
    # Cờ portable.flag phải được gỡ khỏi bản cài đặt chuẩn trong %APPDATA%
    assert not (fake_appdata / "app" / "portable.flag").exists()

    # Cấu hình cũ (theme="dark") được bảo toàn nhưng start_with_windows bắt buộc bật True
    saved_cfg = json.loads((fake_appdata / "config" / "settings.json").read_text(encoding="utf-8"))
    assert saved_cfg["theme"] == "dark"
    assert saved_cfg["start_with_windows"] is True

    # Lối tắt VietTelex.lnk phải được tạo ngoài Desktop trên Windows
    if sys.platform == "win32":
        lnk_file = fake_desktop / "VietTelex.lnk"
        assert lnk_file.exists() and lnk_file.stat().st_size > 0
