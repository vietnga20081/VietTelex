# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho Mốc 6 – Command Palette, Typing Intelligence, Game/Focus Mode & Privacy Dashboard:
- CommandPaletteDialog: mở/đóng, tìm kiếm không dấu ('bo dau', ';email'), điều hướng phím ↑/↓/Enter,
  lưu lịch sử lệnh gần đây `[Gần đây]`, và nhấn `Esc` hủy trả focus về cửa sổ trước đó.
- AnalyticsService & AnalyticsPage: tổng hợp theo ngày/tuần/tháng, ước tính thời gian tiết kiệm,
  đảm bảo 0% nội dung phím bấm trong SQLite, tắt thống kê và xóa dữ liệu.
- Game Mode, Focus Mode và nút 'Xóa Lịch sử & Thống kê ngay' trên Privacy Dashboard (`SettingsPage`).
"""

from datetime import date, timedelta
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QApplication

from services.analytics_service import AnalyticsService
from services.config_service import AppConfig, ConfigService, validate_hotkey_map
from services.logging_service import LoggingService
from services.startup_service import StartupService
from services.storage_service import StorageService
from ui.command_palette import CommandPaletteDialog
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_default_five_hotkeys_have_no_conflict():
    cfg = AppConfig()
    ok, err = validate_hotkey_map(
        {
            "Bật/Tắt bộ gõ": cfg.toggle_hotkey,
            "Thoát ứng dụng": cfg.quit_hotkey,
            "Clipboard Manager": cfg.clipboard_hotkey,
            "Command Palette": cfg.command_palette_hotkey,
            "Game Mode": cfg.game_mode_hotkey,
        }
    )
    assert ok is True and err == ""


def test_analytics_aggregation_time_saved_disable_and_zero_keylog(tmp_path: Path):
    storage = StorageService(base_dir=tmp_path / "data")
    cur_day = [date(2026, 12, 1)]
    svc = AnalyticsService(storage=storage, enabled=True, today_provider=lambda: cur_day[0])

    # Ngày 1 (cách 6 ngày so với ngày 7)
    svc.record_active_seconds(600)
    svc.record_ime_transform()
    svc.record_ime_transform()
    svc.record_snippet_expanded(trigger_len=6, expanded_len=86)
    svc.flush()

    # Ngày 7 (hôm nay)
    cur_day[0] = date(2026, 12, 7)
    svc.record_active_seconds(300)
    svc.record_clipboard_paste(pasted_len=50)
    svc.record_text_operation()

    # Tổng hợp Hôm nay (1 ngày) vs 7 ngày
    today_sum = svc.get_summary(days=1)
    assert today_sum.active_seconds == 300
    assert today_sum.clipboard_pastes == 1
    assert today_sum.text_ops == 1
    assert today_sum.ime_transforms == 0

    week_sum = svc.get_summary(days=7)
    assert week_sum.active_seconds == 900
    assert week_sum.ime_transforms == 2
    assert week_sum.snippets_expanded == 1
    assert week_sum.estimated_seconds_saved > 15

    series = svc.get_daily_series(days=7)
    assert len(series) == 7
    assert series[0].total_actions == 3
    assert series[-1].total_actions == 2

    # Kiểm chứng cấu trúc SQLite: bảng daily_metrics chỉ có các cột số đếm & ngày, 0% dữ liệu văn bản!
    cols = [r["name"] for r in storage.query_all("PRAGMA table_info(daily_metrics);")]
    assert cols == [
        "metric_date",
        "active_seconds",
        "ime_transforms",
        "snippets_expanded",
        "clipboard_pastes",
        "text_ops",
        "chars_saved",
    ]

    # Tắt thống kê -> không ghi nhận thêm
    svc.set_enabled(False)
    svc.record_ime_transform()
    assert svc.get_summary(days=7).ime_transforms == 2

    # Xóa sạch dữ liệu
    svc.clear_all_metrics()
    assert svc.get_summary(days=30).ime_transforms == 0
    storage.close()


def test_command_palette_keyboard_navigation_search_recent_and_cancel(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        base_data_dir=tmp_path / "data",
        attach_system_clipboard=False,
        enable_foreground_monitor=False,
    )

    navigated_pages = []
    restored_hwnds = []
    coord.populate_default_commands(lambda key: navigated_pages.append(key))

    palette = CommandPaletteDialog(
        registry=coord.command_registry,
        on_restore_external_focus=lambda hwnd: restored_hwnds.append(hwnd),
    )

    # 1. Mở bảng lệnh với external_hwnd=4321, nhấn Esc để hủy -> đóng sạch và trả focus về 4321!
    palette.open_palette(external_hwnd=4321)
    qapp.processEvents()
    assert palette.isVisible() is True
    assert palette.list_widget.count() >= 13

    esc_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(palette.search_input, esc_ev)
    qapp.processEvents()
    assert palette.isVisible() is False
    assert restored_hwnds == [4321]
    assert navigated_pages == []

    # 2. Mở lại, tìm kiếm KHÔNG DẤU 'bo dau' -> chạy lệnh bỏ dấu trực tiếp trên Clipboard bằng phím Enter!
    clip = QGuiApplication.clipboard()
    clip.setText("Tiếng Việt Đẹp")

    palette.open_palette(external_hwnd=5555)
    palette.search_input.setText("bo dau")
    qapp.processEvents()
    assert palette.list_widget.count() >= 1

    enter_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(palette.search_input, enter_ev)
    qapp.processEvents()

    assert clip.text() == "Tieng Viet Dep"
    assert restored_hwnds[-1] == 5555

    # 3. Mở lại với ô tìm kiếm trống -> lệnh vừa chạy phải nằm đầu tiên kèm nhãn [Gần đây]!
    palette.open_palette(external_hwnd=0)
    qapp.processEvents()
    first_label = palette.list_widget.item(0).text()
    assert "Bỏ dấu tiếng Việt" in first_label and "[Gần đây]" in first_label

    # 4. Tìm kiếm lệnh động của mẫu Smart Text ';report'
    palette.search_input.setText(";report")
    qapp.processEvents()
    assert palette.list_widget.count() >= 1
    assert ";report" in palette.list_widget.item(0).text()

    palette.cancel_palette()
    coord.shutdown()
    controller.shutdown()


def test_analytics_page_and_privacy_dashboard_wipe(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        base_data_dir=tmp_path / "data",
        attach_system_clipboard=False,
        enable_foreground_monitor=False,
    )

    # Tạo sẵn dữ liệu trong cả Clipboard và Analytics
    coord.clipboard.capture_text("Dữ liệu thử nghiệm xóa", opt_in_enabled=True)
    coord.analytics.record_ime_transform()
    coord.analytics.flush()
    assert coord.clipboard.count_items() == 1
    assert coord.analytics.get_summary(days=7).ime_transforms == 1

    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    an_idx = win.register_lazy_page(
        "analytics",
        "Thống kê",
        "analytics",
        lambda: coord.create_analytics_page(win),
    )
    win.settings_page.set_privacy_wipe_handler(coord.wipe_all_privacy_history)

    # Kiểm tra nút bật nhanh Game Mode & Focus Mode trên Dashboard
    win.dashboard_page.btn_quick_game.click()
    win.dashboard_page.btn_quick_focus.click()
    qapp.processEvents()
    assert controller.config.game_mode_enabled is True
    assert controller.config.focus_mode_enabled is True

    # Mở trang Thống kê kiểm tra hiển thị
    win.switch_to_key("analytics")
    qapp.processEvents()
    an_page = win.get_realized_page(an_idx)
    assert an_page is not None
    assert an_page.box_ime_count.lbl_val.text() == "1"

    # Chuyển sang Settings -> Privacy Dashboard bấm 'Xóa Lịch sử & Thống kê ngay'
    win.switch_page(MainWindow.PAGE_SETTINGS)
    win.settings_page.btn_wipe_privacy.click()
    qapp.processEvents()

    assert coord.clipboard.count_items() == 0
    assert coord.analytics.get_summary(days=7).ime_transforms == 0

    win.request_force_quit()
    coord.shutdown()
    qapp.processEvents()
