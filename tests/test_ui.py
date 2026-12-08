# -*- coding: utf-8 -*-
"""
Kiểm thử tự động giao diện PySide6 cho Mốc 2 (Mục 8 Master Prompt):
- Mở Dashboard, bật/tắt bộ gõ, đồng bộ trạng thái.
- Chuyển trang giữa Dashboard, Cài đặt, Chẩn đoán.
- Đổi Theme (Light / Dark / System Default) và lưu/khôi phục cài đặt.
- Kiểm tra xung đột phím tắt trực tiếp trên SettingsPage.
- Kiểm tra các nút chức năng thật trên DiagnosticsPage (Làm mới, Sao chép, Mở thư mục log, Xóa log).
- Kiểm tra hành vi thu nhỏ xuống Tray (hook chờ Mốc 3) và thoát an toàn.
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.startup_service import StartupService
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    return app


@pytest.fixture
def ui_bundle(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)

    controller = AppController(
        config_service=cfg_svc,
        logging_service=log_svc,
        startup_service=startup_svc,
    )
    theme_mgr = ThemeManager(qapp)
    theme_mgr.apply_theme(controller.config.theme)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    win.show()
    qapp.processEvents()

    yield win, controller, theme_mgr, cfg_svc, log_svc

    win.request_force_quit()
    qapp.processEvents()


def test_open_dashboard_and_toggle_ime(ui_bundle, qapp):
    win, controller, _theme_mgr, cfg_svc, _log_svc = ui_bundle

    assert win.stack.currentIndex() == MainWindow.PAGE_DASHBOARD
    assert controller.ime_enabled is True
    assert win.dashboard_page.status_headline.text() == "ĐANG BẬT"

    # Nhấn nút lớn trên Dashboard để TẮT bộ gõ
    win.dashboard_page.toggle_btn.click()
    qapp.processEvents()

    assert controller.ime_enabled is False
    assert win.dashboard_page.status_headline.text() == "ĐANG TẮT"
    assert win.dashboard_page.master_switch.isChecked() is False
    assert cfg_svc.load().ime_enabled is False

    # Gạt lại công tắc để BẬT bộ gõ
    win.dashboard_page.master_switch.click()
    qapp.processEvents()
    assert controller.ime_enabled is True
    assert win.dashboard_page.status_headline.text() == "ĐANG BẬT"


def test_page_navigation(ui_bundle, qapp):
    win, _controller, _theme_mgr, _cfg_svc, _log_svc = ui_bundle

    win.btn_nav_settings.click()
    qapp.processEvents()
    assert win.stack.currentIndex() == MainWindow.PAGE_SETTINGS

    win.btn_nav_diagnostics.click()
    qapp.processEvents()
    assert win.stack.currentIndex() == MainWindow.PAGE_DIAGNOSTICS

    win.btn_nav_dashboard.click()
    qapp.processEvents()
    assert win.stack.currentIndex() == MainWindow.PAGE_DASHBOARD


def test_change_theme_and_save_settings(ui_bundle, qapp):
    win, controller, theme_mgr, cfg_svc, _log_svc = ui_bundle
    win.switch_page(MainWindow.PAGE_SETTINGS)
    st = win.settings_page

    # Đổi sang Dark Mode
    dark_idx = st.combo_theme.findData("dark")
    st.combo_theme.setCurrentIndex(dark_idx)
    qapp.processEvents()

    assert theme_mgr.mode == "dark"
    assert theme_mgr.effective_theme == "dark"
    assert cfg_svc.load().theme == "dark"

    # Mặc định Khởi động cùng Windows luôn bật sẵn; kiểm tra tắt rồi bật lại
    assert controller.startup_service.is_enabled() is True
    assert cfg_svc.load().start_with_windows is True
    st.row_startup.switch.click()
    qapp.processEvents()
    assert controller.startup_service.is_enabled() is False
    st.row_startup.switch.click()
    qapp.processEvents()
    assert controller.startup_service.is_enabled() is True
    assert cfg_svc.load().start_with_windows is True

    # Đổi phím tắt hợp lệ và kiểm tra Dashboard cập nhật đồng bộ
    st.edit_toggle_hotkey.set_hotkey("Ctrl+Alt+V")
    st.hotkey_validation_lbl.text()
    assert st.save_now() is True
    qapp.processEvents()
    assert win.dashboard_page.hotkey_pill.text() == "Ctrl + Alt + V"

    # Thử đặt phím tắt trùng Ctrl+C -> phải bị từ chối
    st.edit_toggle_hotkey.set_hotkey("Ctrl+C")
    assert st.save_now(silent_toast=True) is False
    assert controller.config.toggle_hotkey == "Ctrl+Alt+V"

    # Khôi phục mặc định
    st.btn_restore_defaults.click()
    qapp.processEvents()
    assert controller.config.theme == "light"
    assert controller.config.toggle_hotkey == "Ctrl+Shift+V"
    assert theme_mgr.effective_theme == "light"


def test_diagnostics_page_actions(ui_bundle, qapp):
    win, controller, _theme_mgr, _cfg_svc, log_svc = ui_bundle
    win.switch_page(MainWindow.PAGE_DIAGNOSTICS)
    diag = win.diagnostics_page

    log_svc.record_hook_error("Lỗi thử nghiệm trên UI")
    diag.btn_refresh.click()
    qapp.processEvents()
    assert diag.box_err_hook.lbl_value.text() == "1"

    # Sao chép thông tin chẩn đoán vào Clipboard
    diag.btn_copy_diag.click()
    qapp.processEvents()
    clip_text = QGuiApplication.clipboard().text()
    assert "BÁO CÁO CHẨN ĐOÁN VIETTELEX" in clip_text
    assert "Phiên bản ứng dụng" in clip_text

    # Mở thư mục log (mock startfile/Popen để không bật Explorer/xdg-open khi test)
    with patch("os.startfile", create=True) as mock_startfile, patch("subprocess.Popen") as mock_popen:
        diag.btn_open_folder.click()
        qapp.processEvents()
        if os.name == "nt":
            mock_startfile.assert_called_once()
        else:
            mock_popen.assert_called_once()

    # Xóa log cũ
    diag.btn_clear_logs.click()
    qapp.processEvents()
    assert "Đã dọn dẹp nhật ký cũ" in diag.log_viewer.toPlainText()


def test_minimize_to_tray_close_hook_and_full_quit(ui_bundle, qapp):
    win, _controller, _theme_mgr, _cfg_svc, _log_svc = ui_bundle
    minimized_called = []

    win.set_close_to_tray_handler(lambda: (minimized_called.append(True) or True))
    win.close()
    qapp.processEvents()

    assert minimized_called == [True]
    assert win.isHidden() is True

    # Mở lại và thoát hoàn toàn
    win.show()
    win.request_force_quit()
    qapp.processEvents()
    assert win.isHidden() is True
