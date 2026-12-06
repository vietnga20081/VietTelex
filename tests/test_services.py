# -*- coding: utf-8 -*-
"""Kiểm thử tự động cho ConfigService, LoggingService và StartupService (Mốc 2)."""

from pathlib import Path
import pytest

from services.config_service import (
    AppConfig,
    ConfigService,
    normalize_hotkey,
    validate_hotkeys,
)
from services.logging_service import LoggingService
from services.startup_service import StartupService, build_launch_command


def test_normalize_and_validate_hotkeys():
    assert normalize_hotkey("ctrl + shift + v") == "Ctrl+Shift+V"
    assert normalize_hotkey("alt+z") == "Alt+Z"
    # Không cho phép dùng đơn lẻ Shift+chữ vì trùng gõ chữ hoa
    assert normalize_hotkey("Shift+V") == ""
    assert normalize_hotkey("V") == ""

    ok, _ = validate_hotkeys("Ctrl+Shift+V", "Ctrl+Shift+Q")
    assert ok is True

    # Trùng nhau giữa Bật/Tắt và Thoát
    ok_dup, err_dup = validate_hotkeys("Ctrl+Shift+V", "ctrl+shift+v")
    assert ok_dup is False
    assert "Xung đột" in err_dup

    # Trùng tổ hợp hệ thống Ctrl+C / Ctrl+V / Alt+Tab
    for reserved in ("Ctrl+C", "Ctrl+V", "Alt+Tab", "Alt+F4"):
        ok_sys, _ = validate_hotkeys(reserved, "Ctrl+Shift+Q")
        assert ok_sys is False


def test_config_service_create_save_and_reload(tmp_path: Path):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)

    initial = cfg_svc.load()
    assert initial.ime_enabled is True
    assert initial.toggle_hotkey == "Ctrl+Shift+V"
    assert initial.quit_hotkey == "Ctrl+Shift+Q"
    assert cfg_svc.config_file.exists()

    updated = AppConfig(
        ime_enabled=False,
        start_with_windows=True,
        start_minimized=True,
        theme="dark",
        toggle_hotkey="Ctrl+Alt+V",
        quit_hotkey="Ctrl+Alt+Q",
        notify_on_toggle=False,
    )
    ok, err = cfg_svc.save(updated)
    assert ok is True and err == ""

    reloaded_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    reloaded = reloaded_svc.load()
    assert reloaded.ime_enabled is False
    assert reloaded.start_minimized is True
    assert reloaded.theme == "dark"
    assert reloaded.toggle_hotkey == "Ctrl+Alt+V"
    assert reloaded.notify_on_toggle is False
    log_svc.close()


def test_config_service_recovers_from_corrupted_json(tmp_path: Path):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    bad_file = cfg_dir / "settings.json"
    bad_file.write_text("{broken json!!!", encoding="utf-8")

    cfg_svc = ConfigService(config_dir=cfg_dir, logging_service=log_svc)
    recovered = cfg_svc.load()

    assert recovered == AppConfig()
    assert (cfg_dir / "settings.json.corrupt.bak").exists()
    assert log_svc.get_counters().config_errors == 1
    log_svc.close()


def test_logging_service_privacy_redaction_and_cleanup(tmp_path: Path):
    log_dir = tmp_path / "logs"
    log_svc = LoggingService(log_dir=log_dir)

    log_svc.info("Khởi động ứng dụng bình thường.")
    log_svc.info("Sự kiện gỡ lỗi insert_text='xin chào việt nam' không được lộ.")
    log_svc.record_hook_error("Thử nghiệm lỗi hook")
    log_svc.record_unicode_error("Thử nghiệm lỗi unicode")

    counters = log_svc.get_counters()
    assert counters.hook_errors == 1
    assert counters.unicode_errors == 1

    entries = "\n".join(log_svc.get_recent_entries())
    assert "xin chào việt nam" not in entries
    assert "[REDACTED]" in entries

    # Tạo thêm file log xoay vòng cũ và kiểm tra xóa log cũ
    rotated = log_dir / "viettelex.log.1"
    rotated.write_text("old rotated log", encoding="utf-8")
    removed = log_svc.cleanup_old_logs(max_age_days=7, clear_current=True)
    assert removed >= 2
    assert not rotated.exists()
    log_svc.close()


def test_startup_service_dry_run_and_command():
    startup = StartupService(dry_run=True)
    assert startup.is_enabled() is False
    ok, _ = startup.set_enabled(True, start_minimized=True)
    assert ok is True
    assert startup.is_enabled() is True
    startup.set_enabled(False)
    assert startup.is_enabled() is False

    cmd = build_launch_command(start_minimized=True)
    assert "--minimized" in cmd
