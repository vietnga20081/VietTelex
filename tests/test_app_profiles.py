# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho Mốc 4 – Smart App Profiles (Module C):
- Nhận diện ứng dụng & chuẩn hóa đường dẫn `.exe`.
- Tự động chuyển Profile (Word: Việt + SmartText ON; Excel: Việt + SmartText OFF;
  Game: Anh + bảo toàn WASD + tắt mở rộng) và khôi phục nguyên trạng cấu hình gốc khi rời cửa sổ.
- Loại trừ ứng dụng (`is_excluded=True`) chặn đồng thời cả Smart Text và Clipboard History.
- Giao diện `AppProfilesPage`: nạp lười, chỉnh sửa/lưu cấu hình, lọc, xóa và khôi phục mẫu gốc.
"""

from datetime import datetime
import os
from pathlib import Path
import time
from typing import Set

import pytest
from PySide6.QtWidgets import QApplication

from core.keyboard_service import KeyboardService, VK_SPACE, WM_KEYDOWN
from services.app_profile_service import (
    AppProfile,
    AppProfileService,
    list_running_window_processes,
    normalize_exe_name,
)
from services.clipboard_service import ClipboardService
from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.smart_text_service import SmartTextService
from services.startup_service import StartupService
from services.storage_service import StorageService
from ui.main_window import MainWindow
from ui.styles.theme_manager import ThemeManager
from viettelex_app.controller import AppController
from viettelex_app.feature_coordinator import FeatureCoordinator


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_normalize_exe_and_running_process_enumeration():
    assert normalize_exe_name(r"C:\Program Files\Microsoft VS Code\Code.exe") == "code.exe"
    assert normalize_exe_name('"WINWORD.EXE"') == "winword.exe"
    assert normalize_exe_name("notepad") == "notepad.exe"
    assert normalize_exe_name("hosted-compute-agent") == "hosted-compute-agent.exe"
    assert normalize_exe_name("/usr/bin/python3.12") == "python3.12.exe"

    procs = list_running_window_processes()
    assert isinstance(procs, list)
    for p in procs:
        assert p.endswith(".exe") and p == p.lower()


def test_profile_switching_wasd_game_mode_exclusions_and_restore(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    # Bật sẵn Clipboard Opt-in để kiểm tra ứng dụng loại trừ chặn thu thập Clipboard
    cfg = controller.config
    cfg.clipboard_enabled = True
    controller.update_config(cfg)

    cur_fg_exe = ["winword.exe"]
    storage = StorageService(base_dir=tmp_path / "data", logging_service=log_svc)
    privacy = PrivacyService(
        password_focus_detector=lambda: False,
        sensitive_clipboard_detector=lambda: False,
    )
    smart_svc = SmartTextService(
        storage=storage,
        privacy=privacy,
        now_provider=lambda: datetime(2026, 12, 7, 10, 0, 0),
    )
    clip_svc = ClipboardService(storage=storage, privacy=privacy)
    prof_svc = AppProfileService(storage=storage, privacy=privacy, logging_service=log_svc)

    # Thêm 1 ứng dụng Game (cs2.exe) và 1 ứng dụng Loại trừ (erp_secret.exe)
    prof_svc.upsert_profile(
        AppProfile(exe_name="cs2.exe", display_name="Counter-Strike 2", is_game=True)
    )
    prof_svc.upsert_profile(
        AppProfile(exe_name="erp_secret.exe", display_name="ERP Nội bộ", is_excluded=True)
    )

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        storage_service=storage,
        privacy_service=privacy,
        smart_text_service=smart_svc,
        clipboard_service=clip_svc,
        app_profile_service=prof_svc,
        attach_system_clipboard=False,
        enable_foreground_monitor=False,
        foreground_exe_resolver=lambda: cur_fg_exe[0],
    )

    screen = [""]
    mods: Set[str] = set()

    def _apply_send(bs: int, txt: str) -> bool:
        if bs > 0:
            screen[0] = screen[0][:-bs]
        screen[0] += txt
        return True

    kb = KeyboardService(
        logging_service=log_svc,
        enabled=True,
        text_sender=_apply_send,
        modifier_query=lambda: (set(mods), False),
        foreground_hwnd_query=lambda: 6001,
        input_state_manager=coord.input_state,
        on_word_boundary_committed=coord.on_hook_word_boundary,
    )
    coord.bind_keyboard_service(kb)
    assert kb.start() is True

    def _press_seq(seq: str):
        for ch in seq:
            if ch == " ":
                if not kb.handle_vk_event(WM_KEYDOWN, VK_SPACE):
                    screen[0] += " "
                else:
                    time.sleep(0.02)
            elif ch == ";":
                if not kb.handle_vk_event(WM_KEYDOWN, 0xBA):
                    screen[0] += ";"
            else:
                if not kb.handle_vk_event(WM_KEYDOWN, ord(ch.upper())):
                    screen[0] += ch
                else:
                    time.sleep(0.02)

    try:
        # 1. Chuyển vào Game `cs2.exe`: tự động tắt Telex, bảo toàn tuyệt đối chuỗi phím WASD ('wasd')!
        cur_fg_exe[0] = "cs2.exe"
        coord.apply_foreground_app("cs2.exe")
        assert controller.ime_enabled is False
        assert cfg_svc.load().ime_enabled is True  # Cấu hình gốc trên đĩa KHÔNG bị ghi đè!

        screen[0] = ""
        _press_seq("wasd ;date ")
        assert screen[0] == "wasd ;date "  # Không biến 'as' thành 'á', không bung ';date'!

        # 2. Chuyển sang `excel.exe` (mặc định: Tiếng Việt ON, Smart Text OFF để bảo vệ công thức)
        cur_fg_exe[0] = "excel.exe"
        coord.apply_foreground_app("excel.exe")
        assert controller.ime_enabled is True

        screen[0] = ""
        _press_seq("as ;date ")
        assert screen[0] == "á ;date "  # Gõ dấu 'á' hoạt động, nhưng ';date' không tự bung trong Excel!

        # 3. Chuyển sang `winword.exe` (Tiếng Việt ON + Smart Text ON)
        cur_fg_exe[0] = "winword.exe"
        coord.apply_foreground_app("winword.exe")
        screen[0] = ""
        _press_seq("ngayf ;date ")
        assert screen[0] == "ngày 07/12/2026 "

        # 4. Chuyển sang ứng dụng Loại trừ `erp_secret.exe`: chặn cả Smart Text và Clipboard History!
        cur_fg_exe[0] = "erp_secret.exe"
        coord.apply_foreground_app("erp_secret.exe")
        assert clip_svc.capture_text("Báo cáo mật ERP", opt_in_enabled=True, foreground_exe="erp_secret.exe") is None
        screen[0] = ""
        _press_seq(";date ")
        assert screen[0] == ";date "

        # 5. Rời sang ứng dụng bình thường không có profile (`mspaint.exe`) -> khôi phục nguyên trạng mặc định!
        cur_fg_exe[0] = "mspaint.exe"
        decision = coord.apply_foreground_app("mspaint.exe")
        assert decision.matched_profile is None
        assert controller.ime_enabled is True
        assert controller.active_profile_label == ""
    finally:
        kb.stop()
        coord.shutdown()
        controller.shutdown()


def test_app_profiles_ui_page_interactions(tmp_path: Path, qapp):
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

    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    idx = win.register_lazy_page(
        "app_profiles",
        "Ứng dụng",
        "profiles",
        lambda: coord.create_app_profiles_page(win),
    )
    win.switch_to_key("app_profiles")
    qapp.processEvents()

    page = win.get_realized_page(idx)
    assert page is not None
    assert page.list_widget.count() >= 5

    # Chỉnh sửa profile đang chọn thành Game Mode & Lưu trên UI
    page.chk_game.setChecked(True)
    page.btn_save_profile.click()
    qapp.processEvents()

    # Lọc chỉ hiển thị nhóm 'Game Mode'
    g_idx = page.combo_filter.findData("game")
    page.combo_filter.setCurrentIndex(g_idx)
    qapp.processEvents()
    assert page.list_widget.count() == 1
    assert "[GAME]" in page.list_widget.item(0).text()

    # Xóa rồi Khôi phục mẫu gốc
    page.btn_delete_profile.click()
    qapp.processEvents()
    assert page.list_widget.count() == 0

    all_idx = page.combo_filter.findData("all")
    page.combo_filter.setCurrentIndex(all_idx)
    page.btn_restore_defaults.click()
    qapp.processEvents()
    assert page.list_widget.count() >= 5

    win.request_force_quit()
    coord.shutdown()
    qapp.processEvents()
