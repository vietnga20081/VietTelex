# -*- coding: utf-8 -*-
"""
Kiểm thử tự động cho `SystemTrayService`, `SingleInstanceGuard` và `LifecycleManager` (Mốc 3).
"""

import os
from pathlib import Path
from unittest.mock import MagicMock
import uuid

import pytest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.startup_service import StartupService
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController
from viettelex_app.lifecycle import LifecycleManager, SingleInstanceGuard


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_single_instance_guard_blocks_duplicate_and_notifies(qapp):
    import threading
    import time

    ipc_name = f"VietTelex_TestIPC_{uuid.uuid4().hex[:8]}"
    guard1 = SingleInstanceGuard(server_name=ipc_name)
    activated = []
    guard1.activate_requested.connect(lambda: activated.append(True))

    assert guard1.try_acquire_or_notify_existing() is True

    # Mô phỏng tiến trình thứ 2 kết nối IPC trong khi vòng lặp sự kiện của tiến trình 1 đang chạy
    second_result = []

    def _run_second_instance():
        guard2 = SingleInstanceGuard(server_name=ipc_name)
        second_result.append(guard2.try_acquire_or_notify_existing())

    t = threading.Thread(target=_run_second_instance)
    t.start()
    deadline = time.time() + 1.5
    while (t.is_alive() or not activated) and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)
    t.join(timeout=1.0)

    assert second_result == [False]
    assert activated == [True]

    guard1.release()


def test_system_tray_menu_and_lifecycle_shutdown(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)

    controller = AppController(
        config_service=cfg_svc,
        logging_service=log_svc,
        startup_service=startup_svc,
    )
    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)

    mock_kb = MagicMock()
    mock_kb.is_running = True
    mock_kb.status_text = "Đang hoạt động"
    mock_kb.start.return_value = True

    def _stop_kb(*_a, **_kw):
        mock_kb.is_running = False
        return True

    mock_kb.stop.side_effect = _stop_kb
    mock_kb.restart.return_value = True

    lifecycle = LifecycleManager(
        app=qapp,
        controller=controller,
        main_window=win,
        logging_service=log_svc,
        keyboard_service_factory=lambda **_kw: mock_kb,
        enable_keyboard_hook=True,
    )
    lifecycle.start_services(start_minimized=False)
    qapp.processEvents()

    tray = lifecycle.tray_service
    # Kiểm tra đủ 5 hành động menu chuột phải theo Mục 5.3
    action_texts = [a.text() for a in tray.menu.actions() if not a.isSeparator()]
    assert action_texts == [
        "Mở VietTelex",
        "Bật bộ gõ",
        "Tắt bộ gõ",
        "Cài đặt",
        "Thoát",
    ]

    # Tắt và Bật bộ gõ từ menu System Tray
    tray.action_disable.trigger()
    qapp.processEvents()
    assert controller.ime_enabled is False

    tray.action_enable.trigger()
    qapp.processEvents()
    assert controller.ime_enabled is True

    # Mở trang Cài đặt từ menu System Tray
    win.hide()
    tray.action_settings.trigger()
    qapp.processEvents()
    assert win.isVisible() is True
    assert win.stack.currentIndex() == MainWindow.PAGE_SETTINGS

    # Nhấp đúp biểu tượng Tray -> mở Dashboard
    win.hide()
    tray._on_tray_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
    qapp.processEvents()
    assert win.isVisible() is True
    assert win.stack.currentIndex() == MainWindow.PAGE_DASHBOARD

    # Kiểm tra nút Khởi động lại Listener trên trang Diagnostics
    win.switch_page(MainWindow.PAGE_DIAGNOSTICS)
    win.diagnostics_page.btn_restart_listener.click()
    qapp.processEvents()
    mock_kb.restart.assert_called_once()

    # Chọn Thoát từ menu Tray -> dừng listener và thoát sạch
    tray.action_quit.trigger()
    qapp.processEvents()
    mock_kb.stop.assert_called_once()
