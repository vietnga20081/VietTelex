# -*- coding: utf-8 -*-
"""
Điểm khởi chạy chính của ứng dụng Desktop VietTelex (đầy đủ UI + System Tray + Keyboard Hook).

Cách chạy:
  python main.py
  python main.py --minimized    (khởi chạy ẩn thẳng xuống System Tray)
  python main.py --smoke-test   (khởi chạy kiểm tra thực tế UI + Tray + Hook rồi tự thoát sạch)
"""

from __future__ import annotations

import argparse
import ctypes
import sys
from typing import Optional, Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from services.config_service import ConfigService
from services.logging_service import LoggingService, get_default_app_data_dir
from services.startup_service import StartupService
from ui.command_palette import CommandPaletteDialog
from ui.icon_factory import create_app_icon
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app import APP_NAME, APP_VERSION
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator, restore_window_focus
from viettelex_app.lifecycle import LifecycleManager, SingleInstanceGuard


def _set_windows_app_user_model_id() -> None:
    """Đặt AppUserModelID để Windows hiển thị đúng biểu tượng riêng trên Taskbar."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"VietPR.{APP_NAME}.Desktop.{APP_VERSION}"
            )
        except Exception:
            pass


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} - Bộ gõ tiếng Việt Telex trên Windows")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Khởi chạy ẩn trực tiếp xuống System Tray.",
    )
    parser.add_argument(
        "--portable",
        action="store_true",
        help="Lưu cấu hình và nhật ký ngay trong thư mục ./data cạnh ứng dụng (nếu có quyền ghi).",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Khởi chạy kiểm tra thực tế UI, System Tray và Keyboard Hook rồi tự thoát an toàn.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    _set_windows_app_user_model_id()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    # Đảm bảo chỉ chạy 1 tiến trình duy nhất; nếu đã mở sẵn dưới Tray thì đánh thức cửa sổ
    ipc_name = "VietTelex_SmokeTest_IPC" if args.smoke_test else "VietTelex_SingleInstance_IPC_v1"
    guard = SingleInstanceGuard(server_name=ipc_name)
    if not guard.try_acquire_or_notify_existing():
        return 0

    base_data_dir = get_default_app_data_dir(force_portable=args.portable)
    logging_service = LoggingService(log_dir=base_data_dir / "logs")
    config_service = ConfigService(config_dir=base_data_dir / "config", logging_service=logging_service)
    startup_service = StartupService(logging_service=logging_service, dry_run=args.smoke_test)

    controller = AppController(
        config_service=config_service,
        logging_service=logging_service,
        startup_service=startup_service,
    )
    feature_coordinator = FeatureCoordinator(
        controller=controller,
        logging_service=logging_service,
        base_data_dir=base_data_dir,
    )

    theme_manager = ThemeManager(app)
    theme_manager.apply_theme(controller.config.theme)
    app.setWindowIcon(create_app_icon(active=controller.ime_enabled))

    window = MainWindow(controller=controller, theme_manager=theme_manager)
    window.register_lazy_page(
        "smart_text",
        "Gõ tắt",
        "smart_text",
        lambda: feature_coordinator.create_smart_text_page(window),
    )
    clip_page_idx = window.register_lazy_page(
        "clipboard",
        "Clipboard",
        "clipboard",
        lambda: feature_coordinator.create_clipboard_page(window),
    )
    window.register_lazy_page(
        "app_profiles",
        "Ứng dụng",
        "profiles",
        lambda: feature_coordinator.create_app_profiles_page(window),
    )
    window.register_lazy_page(
        "writing_assistant",
        "Biên tập",
        "assistant",
        lambda: feature_coordinator.create_writing_assistant_page(window),
    )
    analytics_idx = window.register_lazy_page(
        "analytics",
        "Thống kê",
        "analytics",
        lambda: feature_coordinator.create_analytics_page(window),
    )

    window.settings_page.set_privacy_wipe_handler(feature_coordinator.wipe_all_privacy_history)

    def _navigate_and_bring_front(page_key: str) -> None:
        window.switch_to_key(page_key)
        if page_key == "analytics":
            realized_an = window.get_realized_page(analytics_idx)
            if realized_an is not None and hasattr(realized_an, "refresh_stats"):
                realized_an.refresh_stats()
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    feature_coordinator.populate_default_commands(_navigate_and_bring_front)
    command_palette = CommandPaletteDialog(
        registry=feature_coordinator.command_registry,
        on_restore_external_focus=restore_window_focus,
        is_dark_provider=lambda: theme_manager.is_dark,
        parent=None,
    )

    feature_coordinator.command_palette_requested.connect(command_palette.open_palette)
    window.dashboard_page.open_command_palette_clicked.connect(
        lambda: command_palette.open_palette(feature_coordinator.last_external_hwnd)
    )

    def _open_clipboard_popup(_ext_hwnd: int) -> None:
        window.switch_to_key("clipboard")
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()
        realized = window.get_realized_page(clip_page_idx)
        if realized is not None and hasattr(realized, "focus_search_box"):
            realized.focus_search_box()

    feature_coordinator.clipboard_popup_requested.connect(_open_clipboard_popup)

    lifecycle = LifecycleManager(
        app=app,
        controller=controller,
        main_window=window,
        logging_service=logging_service,
        instance_guard=guard,
        feature_coordinator=feature_coordinator,
        enable_keyboard_hook=True,
    )

    start_minimized = bool(args.minimized or controller.config.start_minimized)
    if args.smoke_test:
        start_minimized = False

    lifecycle.start_services(start_minimized=start_minimized)

    if args.smoke_test:
        def _run_smoke_sequence() -> None:
            assert lifecycle.keyboard_service.is_running, "KeyboardService phải đang hoạt động trong smoke-test"
            window.switch_to_key("smart_text")
            QApplication.processEvents()
            window.switch_to_key("clipboard")
            QApplication.processEvents()
            window.switch_to_key("app_profiles")
            QApplication.processEvents()
            window.switch_to_key("writing_assistant")
            QApplication.processEvents()
            window.switch_to_key("analytics")
            QApplication.processEvents()
            command_palette.open_palette(0)
            QApplication.processEvents()
            command_palette.cancel_palette()
            QApplication.processEvents()
            window.switch_page(MainWindow.PAGE_SETTINGS)
            QApplication.processEvents()
            window.switch_page(MainWindow.PAGE_DIAGNOSTICS)
            QApplication.processEvents()
            window.switch_page(MainWindow.PAGE_DASHBOARD)
            QApplication.processEvents()
            lifecycle.shutdown_and_quit()

        QTimer.singleShot(300, _run_smoke_sequence)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
