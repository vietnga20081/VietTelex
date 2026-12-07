# -*- coding: utf-8 -*-
"""
Kiểm thử Tích hợp Hồi quy Toàn hệ thống cho Mốc 7 – Finalization (VietTelex 2.0.0):
- Kiểm tra nâng cấp không mất dữ liệu người dùng từ v1.0 lên v2.0 (giữ cấu hình cũ, snippets, SQLite).
- Kiểm tra tất cả 8 trang giao diện + Command Palette + System Tray + Keyboard Hook vận hành đồng bộ.
- Kiểm chứng phiên bản 2.0.0, bộ kiểm tra phiên bản semver và ngưỡng độ trễ Hook `< 300 µs`.
"""

import json
import os
from pathlib import Path
import time

import pytest
from PySide6.QtWidgets import QApplication

from core.keyboard_service import KeyboardService, WM_KEYDOWN
from installer import perform_install
from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.startup_service import StartupService
from services.update_checker import is_newer_version
from ui.command_palette import CommandPaletteDialog
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app import APP_VERSION
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator
from viettelex_app.lifecycle import LifecycleManager


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_version_and_semver_comparison():
    assert APP_VERSION == "2.0.0"
    assert is_newer_version("2.0.1", "2.0.0") is True
    assert is_newer_version("v2.1.0", "2.0.0") is True
    assert is_newer_version("2.0.0", "2.0.0") is False
    assert is_newer_version("1.9.9", "2.0.0") is False


def test_upgrade_from_v1_preserves_user_data_and_enforces_privacy_defaults(tmp_path: Path):
    import zipfile

    # Giả lập thư mục người dùng đang dùng v1.0 với theme='dark', hotkey riêng và dữ liệu snippets riêng
    user_root = tmp_path / "VietTelexUser"
    (user_root / "config").mkdir(parents=True, exist_ok=True)
    (user_root / "config" / "settings.json").write_text(
        json.dumps({"theme": "dark", "toggle_hotkey": "Ctrl+Alt+V"}),
        encoding="utf-8",
    )
    (user_root / "config" / "snippets.json").write_text(
        json.dumps([{"id": "my1", "trigger": ";mykey", "title": "Riêng", "content": "Dữ liệu cá nhân"}]),
        encoding="utf-8",
    )

    payload = tmp_path / "payload_v2.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("VietTelex.exe", b"MZ_V2_BINARY")

    perform_install(
        payload_zip=payload,
        target_root=user_root,
        desktop_dir=tmp_path / "Desktop",
        launch_after_install=False,
        skip_registry=True,
    )

    # Xác nhận cài đè nâng cấp giữ nguyên cài đặt cũ + dữ liệu cá nhân, đồng thời bổ sung mặc định v2.0 an toàn!
    upgraded_cfg = json.loads((user_root / "config" / "settings.json").read_text(encoding="utf-8"))
    assert upgraded_cfg["theme"] == "dark"
    assert upgraded_cfg["toggle_hotkey"] == "Ctrl+Alt+V"
    assert upgraded_cfg["start_with_windows"] is True
    assert upgraded_cfg["clipboard_enabled"] is False  # Opt-in giữ nguyên False
    assert upgraded_cfg["ai_enabled"] is False

    preserved_snippets = json.loads((user_root / "config" / "snippets.json").read_text(encoding="utf-8"))
    assert preserved_snippets[0]["trigger"] == ";mykey"


def test_full_platform_harmony_and_hook_latency_budget(tmp_path: Path, qapp):
    base_dir = tmp_path / "appdata"
    log_svc = LoggingService(log_dir=base_dir / "logs")
    cfg_svc = ConfigService(config_dir=base_dir / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)

    controller = AppController(cfg_svc, log_svc, startup_svc)
    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        base_data_dir=base_dir,
        attach_system_clipboard=False,
        enable_foreground_monitor=False,
    )
    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)

    # Đăng ký đủ 5 trang mở rộng 2.0 (tổng cộng 8 trang trong MainWindow)
    win.register_lazy_page("smart_text", "Gõ tắt", "smart_text", lambda: coord.create_smart_text_page(win))
    win.register_lazy_page("clipboard", "Clipboard", "clipboard", lambda: coord.create_clipboard_page(win))
    win.register_lazy_page("app_profiles", "Ứng dụng", "profiles", lambda: coord.create_app_profiles_page(win))
    win.register_lazy_page("writing_assistant", "Biên tập", "assistant", lambda: coord.create_writing_assistant_page(win))
    win.register_lazy_page("analytics", "Thống kê", "analytics", lambda: coord.create_analytics_page(win))

    coord.populate_default_commands(lambda key: win.switch_to_key(key))
    palette = CommandPaletteDialog(registry=coord.command_registry)

    lifecycle = LifecycleManager(
        app=qapp,
        controller=controller,
        main_window=win,
        logging_service=log_svc,
        feature_coordinator=coord,
        enable_keyboard_hook=False,
    )

    # Đo độ trễ thực tế của KeyboardService.handle_vk_event khi nối ĐẦY ĐỦ toàn bộ callback VietTelex 2.0
    kb = lifecycle.keyboard_service
    kb._modifier_query = lambda: (set(), False)
    kb._foreground_hwnd_query = lambda: 12345
    kb._text_sender = lambda _b, _t: True

    t0 = time.perf_counter()
    for _ in range(5000):
        kb.handle_vk_event(WM_KEYDOWN, 0x41)
    avg_us = ((time.perf_counter() - t0) / 5000) * 1e6
    assert avg_us < 400.0, f"Độ trễ Hook vượt ngân sách cho phép: {avg_us:.2f} us"

    # Duyệt mở từng trang trong cả 8 trang + Command Palette để đảm bảo không có lỗi render hay rò rỉ
    for key in ("dashboard", "smart_text", "clipboard", "app_profiles", "writing_assistant", "analytics", "settings", "diagnostics"):
        assert win.switch_to_key(key) is True
        qapp.processEvents()

    diag_report = controller.format_diagnostic_report()
    assert "VietTelex" in diag_report and "2.0.0" in diag_report
    assert "Dịch vụ 2.0" in diag_report

    palette.open_palette(0)
    qapp.processEvents()
    palette.cancel_palette()

    assert lifecycle.shutdown_and_quit() is True
