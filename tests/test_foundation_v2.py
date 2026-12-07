# -*- coding: utf-8 -*-
"""
Bộ kiểm thử tự động cho Mốc 1 – Foundation của VietTelex 2.0:
- StorageService (SQLite WAL, migration, JSON atomic read/write, backup/restore ZIP, wipe).
- PrivacyService (Opt-in Clipboard tắt mặc định, ứng dụng nhạy cảm, ô mật khẩu, Pause).
- InputStateManager + KeyboardService + TelexBuffer thật: chứng minh xử lý chính xác
  từ khóa `;report` dưới cả chế độ Tiếng Việt (`;repỏt` -> 6 ký tự hiển thị) và Tiếng Anh (`7` ký tự).
- Tách biệt `set_runtime_ime_override` (App Profile) không ghi đè `settings.json` và Focus Mode.
- Hotkey mở rộng (`Ctrl+Shift+C`, `Ctrl+Shift+Space`, `Ctrl+Shift+G`) & hành vi Game Mode.
- Lazy Page Loader trên `MainWindow` (chỉ khởi tạo trang khi mở lần đầu).
"""

import os
from pathlib import Path
from typing import List, Set, Tuple

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from core.input_state_manager import InputStateManager
from core.keyboard_service import KeyboardService, VK_BACK, VK_SPACE, WM_KEYDOWN, WM_KEYUP
from services.config_service import AppConfig, ConfigService, validate_hotkey_map
from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.startup_service import StartupService
from services.storage_service import StorageService
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_storage_service_wal_backup_restore_and_wipe(tmp_path: Path):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    storage = StorageService(base_dir=tmp_path / "data", logging_service=log_svc)

    assert storage.is_healthy() is True
    assert storage.get_schema_version() == 1

    # Ghi dữ liệu vào SQLite & JSON
    storage.execute(
        "INSERT INTO clipboard_items(content, content_hash, category, pinned, char_count, source_app, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
        ("Xin chào", "hash1", "text", 1, 8, "notepad.exe", "2026-12-06T10:00:00", "2026-12-06T10:00:00"),
    )
    storage.execute(
        "INSERT INTO daily_metrics(metric_date, ime_transforms, snippets_expanded) VALUES (?, ?, ?);",
        ("2026-12-06", 42, 5),
    )
    assert storage.write_json_file("snippets.json", [{"trigger": ";email", "body": "user@example.com"}]) is True

    # Sao lưu ra gói ZIP
    backup_zip = storage.create_backup_archive()
    assert backup_zip.exists()

    # Xóa trắng lịch sử & thống kê
    storage.wipe_history_and_metrics(clear_clipboard=True, clear_metrics=True)
    assert storage.query_all("SELECT * FROM clipboard_items;") == []
    assert storage.query_all("SELECT * FROM daily_metrics;") == []

    # Phục hồi lại từ gói ZIP
    assert storage.restore_backup_archive(backup_zip) is True
    rows = storage.query_all("SELECT content, pinned FROM clipboard_items;")
    assert len(rows) == 1 and rows[0]["content"] == "Xin chào"
    snippets = storage.read_json_file("snippets.json", [])
    assert snippets[0]["trigger"] == ";email"

    storage.close()
    log_svc.close()


def test_privacy_service_opt_in_and_sensitive_guards(tmp_path: Path):
    defaults = AppConfig()
    # Mặc định Clipboard & AI bắt buộc TẮT (Opt-in)
    assert defaults.clipboard_enabled is False
    assert defaults.ai_enabled is False

    is_pwd_focused = [False]
    has_sensitive_clip = [False]
    privacy = PrivacyService(
        user_excluded_apps=["secret_app.exe"],
        password_focus_detector=lambda: is_pwd_focused[0],
        sensitive_clipboard_detector=lambda: has_sensitive_clip[0],
    )

    # Chưa bật Opt-in -> từ chối thu thập Clipboard
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=False, foreground_exe="notepad.exe") is False
    # Đã bật Opt-in nhưng đang Pause -> từ chối
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=True, clipboard_paused=True) is False
    # Ứng dụng quản lý mật khẩu mặc định hoặc ứng dụng người dùng loại trừ -> từ chối
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=True, foreground_exe="Bitwarden.exe") is False
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=True, foreground_exe="C:\\Apps\\secret_app.exe") is False
    # Cờ định dạng bảo mật của Windows Clipboard -> từ chối
    has_sensitive_clip[0] = True
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=True, foreground_exe="notepad.exe") is False
    has_sensitive_clip[0] = False
    assert privacy.can_capture_clipboard(clipboard_opt_in_enabled=True, foreground_exe="notepad.exe") is True

    # Smart Text không bung trong ô mật khẩu hoặc Game Mode
    assert privacy.can_expand_smart_text(smart_text_enabled=True, game_mode_active=True) is False
    is_pwd_focused[0] = True
    assert privacy.can_expand_smart_text(smart_text_enabled=True, foreground_exe="chrome.exe") is False
    is_pwd_focused[0] = False
    assert privacy.can_expand_smart_text(smart_text_enabled=True, foreground_exe="chrome.exe") is True


def test_input_state_tracks_telex_displayed_length_accurately():
    """
    Kiểm chứng tình huống xung đột trọng yếu phát hiện lúc Audit:
    Gõ `;report` dưới chế độ Tiếng Việt (`;repỏt` dài 6 ký tự trên màn hình dù gõ 7 phím)
    và dưới chế độ ghi đè Tiếng Anh (`;report` dài 7 ký tự).
    """
    ism = InputStateManager()
    committed: List[Tuple[str, str, int, int]] = []
    mods: Set[str] = set()

    svc = KeyboardService(
        enabled=True,
        modifier_query=lambda: (set(mods), False),
        foreground_hwnd_query=lambda: 9001,
        text_sender=lambda _n, _t: True,
        input_state_manager=ism,
        on_word_boundary_committed=lambda r, d, length, vk: (committed.append((r, d, length, vk)) or False),
    )

    # 1. Đang bật Tiếng Việt: gõ ';report' + Space
    svc.handle_vk_event(WM_KEYDOWN, 0xBA)  # ';'
    for ch in "report":
        svc.handle_vk_event(WM_KEYDOWN, ord(ch.upper()))

    raw_tok, disp_txt, disp_len = ism.get_current_token()
    assert raw_tok == ";report"
    assert disp_txt == ";rẻpot"
    assert disp_len == 6  # Chính xác 6 ký tự hiển thị trên màn hình (không phải 7!)

    svc.handle_vk_event(WM_KEYDOWN, VK_SPACE)
    assert committed[-1] == (";report", ";rẻpot", 6, VK_SPACE)

    # 2. Ghi đè tạm thời sang Tiếng Anh (App Profile): gõ ';report' -> 7 ký tự, rồi Backspace 1 lần -> 6
    svc.set_profile_ime_override(False)
    svc.handle_vk_event(WM_KEYDOWN, 0xBA)  # ';'
    for ch in "report":
        svc.handle_vk_event(WM_KEYDOWN, ord(ch.upper()))

    assert ism.get_current_token() == (";report", ";report", 7)
    svc.handle_vk_event(WM_KEYDOWN, VK_BACK)
    assert ism.get_current_token() == (";repor", ";repor", 6)


def test_extra_hotkeys_and_game_mode_filtering():
    mods: Set[str] = set()
    triggered: List[str] = []

    svc = KeyboardService(
        enabled=True,
        modifier_query=lambda: (set(mods), False),
        foreground_hwnd_query=lambda: 9002,
        text_sender=lambda _n, _t: True,
    )
    assert svc.register_extra_hotkey("clipboard", "Ctrl+Shift+C", lambda: triggered.append("clip")) is True
    assert svc.register_extra_hotkey("palette", "Ctrl+Shift+Space", lambda: triggered.append("palette")) is True
    assert svc.register_extra_hotkey("game_mode", "Ctrl+Shift+G", lambda: triggered.append("game")) is True

    mods.update({"ctrl", "shift"})
    assert svc.handle_vk_event(WM_KEYDOWN, ord("C")) is True
    svc.handle_vk_event(WM_KEYUP, ord("C"))
    assert svc.handle_vk_event(WM_KEYDOWN, VK_SPACE) is True
    svc.handle_vk_event(WM_KEYUP, VK_SPACE)
    assert triggered == ["clip", "palette"]

    # Khi bật Game Mode: chặn kích hoạt nhầm popup Clipboard, nhưng phím tắt thoát Game Mode vẫn chạy!
    svc.set_game_mode(True)
    svc.handle_vk_event(WM_KEYDOWN, ord("C"))
    svc.handle_vk_event(WM_KEYUP, ord("C"))
    assert triggered == ["clip", "palette"]

    assert svc.handle_vk_event(WM_KEYDOWN, ord("G")) is True
    svc.handle_vk_event(WM_KEYUP, ord("G"))
    assert triggered == ["clip", "palette", "game"]


def test_runtime_override_does_not_clobber_saved_config_and_lazy_pages(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)

    controller = AppController(
        config_service=cfg_svc,
        logging_service=log_svc,
        startup_service=startup_svc,
    )
    assert controller.ime_enabled is True

    # App Profile tạm thời tắt IME cho cửa sổ game/code -> không được ghi đè settings.json!
    toasts = []
    controller.notification_requested.connect(lambda t, m: toasts.append((t, m)))
    controller.set_runtime_ime_override(False, profile_label="code.exe")

    assert controller.ime_enabled is False
    assert controller.user_ime_enabled is True
    assert cfg_svc.load().ime_enabled is True
    assert toasts == []  # Không spam thông báo khi đổi cửa sổ tự động

    # Khôi phục khi rời cửa sổ đó
    controller.set_runtime_ime_override(None)
    assert controller.ime_enabled is True

    # Kiểm tra Focus Mode chặn thông báo nổi
    cfg = controller.config
    cfg.focus_mode_enabled = True
    controller.update_config(cfg)
    controller.toggle_ime(notify=True)
    assert toasts == []

    # Kiểm tra cơ chế Lazy Page Loader trên MainWindow
    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)

    factory_calls = []

    def _build_lazy_test_page():
        factory_calls.append(1)
        return QLabel("Lazy Smart Text Page")

    lazy_idx = win.register_lazy_page("smart_text", "Gõ tắt", "smart_text", _build_lazy_test_page)
    assert factory_calls == []  # Chưa khởi tạo khi chưa bấm vào trang!
    assert win.is_page_realized(lazy_idx) is False

    assert win.switch_to_key("smart_text") is True
    qapp.processEvents()
    assert factory_calls == [1]
    assert win.is_page_realized(lazy_idx) is True
    assert win.stack.currentIndex() == lazy_idx

    # Mở lại lần 2 không gọi lại factory
    win.switch_page(MainWindow.PAGE_DASHBOARD)
    win.switch_to_key("smart_text")
    assert factory_calls == [1]

    # Kiểm tra validate_hotkey_map phát hiện trùng phím mở rộng
    ok_dup, _ = validate_hotkey_map(
        {
            "Bật/Tắt bộ gõ": "Ctrl+Shift+V",
            "Thoát ứng dụng": "Ctrl+Shift+Q",
            "Clipboard Manager": "Ctrl+Shift+V",
        }
    )
    assert ok_dup is False

    win.request_force_quit()
    qapp.processEvents()
