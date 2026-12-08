# -*- coding: utf-8 -*-
"""
Bộ kiểm thử toàn diện cho Mốc 3 – Clipboard Intelligence (Module B):
- Cổng Opt-in (mặc định tắt không lưu), Pause History, loại trừ ứng dụng nhạy cảm & cờ mật khẩu.
- `internal_operation_guard` chống tự bắt lặp khi VietTelex thao tác Clipboard.
- Tự động phân loại (URL, Email, Code, Số, Văn bản), khử trùng lặp, tìm kiếm, ghim (Pin).
- Xoay vòng giới hạn số mục (`max_items`) và tự xóa quá hạn (`retention_days`), luôn bảo vệ mục đã ghim.
- Giao diện `ClipboardPage` (banner Opt-in, tìm kiếm, ghim, tạm dừng, xóa sạch) và chèn lại vào cửa sổ đích.
"""

from datetime import datetime, timedelta
import os
from pathlib import Path
import time
from typing import List, Tuple

import pytest
from PySide6.QtWidgets import QApplication

from core.keyboard_service import KeyboardService
from services.clipboard_service import ClipboardService, classify_clipboard_text
from services.config_service import ConfigService
from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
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


def test_auto_classification():
    assert classify_clipboard_text("https://github.com/vietnga20081/VietTelex") == "url"
    assert classify_clipboard_text("support@viettelex.vn") == "email"
    assert classify_clipboard_text("+84 912 345 678") == "number"
    assert classify_clipboard_text("def calculate_sum(a, b):\n    return a + b") == "code"
    assert classify_clipboard_text("Xin chào Việt Nam hôm nay trời đẹp.") == "general"


def test_opt_in_pause_exclusions_and_internal_guard(tmp_path: Path):
    storage = StorageService(base_dir=tmp_path / "data")
    sensitive_flag = [False]
    privacy = PrivacyService(
        user_excluded_apps=["banking_portal.exe"],
        sensitive_clipboard_detector=lambda: sensitive_flag[0],
    )
    # Mô phỏng đồng hồ hệ thống đứng yên cùng 1 microsecond (như trên máy ảo CI Hyper-V)
    frozen_clock = datetime(2026, 12, 8, 1, 0, 0)
    svc = ClipboardService(storage=storage, privacy=privacy, now_provider=lambda: frozen_clock)

    # 1. Chưa bật Opt-in -> tuyệt đối không lưu
    assert svc.capture_text("Dữ liệu khi chưa Opt-in", opt_in_enabled=False) is None
    assert svc.count_items() == 0

    # 2. Đã bật Opt-in nhưng đang Pause -> không lưu
    assert svc.capture_text("Dữ liệu khi đang Pause", opt_in_enabled=True, paused=True) is None
    assert svc.count_items() == 0

    # 3. Sao chép từ ứng dụng quản lý mật khẩu hoặc ứng dụng bị loại trừ -> không lưu
    assert svc.capture_text("MySecretPassword!", opt_in_enabled=True, foreground_exe="Bitwarden.exe") is None
    assert svc.capture_text("OTP 123456", opt_in_enabled=True, foreground_exe="banking_portal.exe") is None

    # 4. Có cờ bảo mật Clipboard của Windows -> không lưu
    sensitive_flag[0] = True
    assert svc.capture_text("Token bí mật", opt_in_enabled=True, foreground_exe="chrome.exe") is None
    sensitive_flag[0] = False
    assert svc.count_items() == 0

    # 5. Đang trong `internal_operation_guard` -> không tự bắt lặp
    with svc.internal_operation_guard():
        assert svc.capture_text("Nội dung nội bộ VietTelex", opt_in_enabled=True) is None
    assert svc.count_items() == 0

    # 6. Văn bản hợp lệ khi đã bật Opt-in -> lưu và khử trùng lặp
    e1 = svc.capture_text("Đoạn văn bản thứ nhất", opt_in_enabled=True, foreground_exe="notepad.exe")
    e2 = svc.capture_text("https://viettelex.vn", opt_in_enabled=True, foreground_exe="chrome.exe")
    assert e1 is not None and e2 is not None
    assert svc.count_items() == 2

    # Sao chép lại đúng đoạn thứ nhất -> cập nhật lên đầu, vẫn giữ tổng 2 mục
    e1_again = svc.capture_text("Đoạn văn bản thứ nhất", opt_in_enabled=True, foreground_exe="winword.exe")
    assert e1_again is not None and e1_again.id == e1.id
    assert svc.count_items() == 2
    assert svc.list_items()[0].id == e1.id

    storage.close()


def test_pin_search_max_items_and_ttl_retention(tmp_path: Path):
    storage = StorageService(base_dir=tmp_path / "data")
    privacy = PrivacyService(sensitive_clipboard_detector=lambda: False)
    cur_clock = [datetime(2026, 12, 1, 8, 0, 0)]
    svc = ClipboardService(storage=storage, privacy=privacy, now_provider=lambda: cur_clock[0])

    # Lưu mục quan trọng ở ngày 1 và GHIM lại
    pinned_entry = svc.capture_text("Mã số thuế công ty: 0109998888", opt_in_enabled=True, max_items=3)
    assert pinned_entry is not None
    assert svc.set_pinned(pinned_entry.id, True) is True

    # Lưu tiếp 5 mục thường với giới hạn max_items=3
    for i in range(1, 6):
        cur_clock[0] += timedelta(minutes=5)
        svc.capture_text(f"Ghi chú tạm số {i}", opt_in_enabled=True, max_items=3)

    all_items = svc.list_items()
    # Phải còn đúng 1 mục ghim (ở trên cùng) + 3 mục thường mới nhất (3, 4, 5) = 4 mục!
    assert len(all_items) == 4
    assert all_items[0].id == pinned_entry.id and all_items[0].pinned is True
    contents = [it.content for it in all_items[1:]]
    assert contents == ["Ghi chú tạm số 5", "Ghi chú tạm số 4", "Ghi chú tạm số 3"]

    # Tìm kiếm theo từ khóa
    found = svc.list_items(query="thuế")
    assert len(found) == 1 and found[0].id == pinned_entry.id

    # Thời gian trôi qua 35 ngày (vượt retention_days=30) -> mục thường cũ bị tự xóa, mục ghim giữ nguyên!
    cur_clock[0] += timedelta(days=35)
    svc.capture_text("Mục mới sau 35 ngày", opt_in_enabled=True, max_items=3, retention_days=30)
    after_ttl = svc.list_items()
    assert [it.content for it in after_ttl] == [
        "Mã số thuế công ty: 0109998888",
        "Mục mới sau 35 ngày",
    ]

    # Xóa mục thường (giữ mục ghim), sau đó xóa sạch toàn bộ
    svc.clear_all(keep_pinned=True)
    assert len(svc.list_items()) == 1 and svc.list_items()[0].pinned is True

    svc.clear_all(keep_pinned=False)
    assert svc.count_items() == 0
    storage.close()


def test_clipboard_ui_page_and_paste_back_flow(tmp_path: Path, qapp):
    log_svc = LoggingService(log_dir=tmp_path / "logs")
    cfg_svc = ConfigService(config_dir=tmp_path / "config", logging_service=log_svc)
    startup_svc = StartupService(logging_service=log_svc, dry_run=True)
    controller = AppController(cfg_svc, log_svc, startup_svc)

    storage = StorageService(base_dir=tmp_path / "data", logging_service=log_svc)
    privacy = PrivacyService(sensitive_clipboard_detector=lambda: False)
    clip_svc = ClipboardService(storage=storage, privacy=privacy, logging_service=log_svc)

    coord = FeatureCoordinator(
        controller=controller,
        logging_service=log_svc,
        storage_service=storage,
        privacy_service=privacy,
        clipboard_service=clip_svc,
        attach_system_clipboard=False,
    )

    sent_payloads: List[Tuple[int, str]] = []
    kb = KeyboardService(
        logging_service=log_svc,
        enabled=True,
        text_sender=lambda bs, txt: (sent_payloads.append((bs, txt)) or True),
        modifier_query=lambda: (set(), False),
        foreground_hwnd_query=lambda: 8888,
    )
    coord.bind_keyboard_service(kb)
    assert kb.start() is True

    theme_mgr = ThemeManager(qapp)
    win = MainWindow(controller=controller, theme_manager=theme_mgr)
    idx = win.register_lazy_page(
        "clipboard",
        "Clipboard",
        "clipboard",
        lambda: coord.create_clipboard_page(win),
    )
    win.show()
    win.switch_to_key("clipboard")
    qapp.processEvents()

    page = win.get_realized_page(idx)
    assert page is not None

    try:
        # Ban đầu chưa bật Opt-in -> banner Opt-in phải hiển thị
        assert page.opt_in_banner.isHidden() is False

        # Bấm nút 'Bật Clipboard' ngay trên banner UI
        page.btn_opt_in_enable.click()
        qapp.processEvents()
        assert controller.config.clipboard_enabled is True
        assert page.opt_in_banner.isHidden() is True

        # Thêm 2 mục vào lịch sử và cập nhật giao diện
        clip_svc.capture_text("Địa chỉ kho: 123 Nguyễn Trãi", opt_in_enabled=True, foreground_exe="chrome.exe")
        clip_svc.capture_text("https://docs.viettelex.vn", opt_in_enabled=True, foreground_exe="edge.exe")
        page.reload_items(keep_selection=False)
        qapp.processEvents()
        assert page.list_widget.count() == 2

        # Bấm nút 'Chèn vào ứng dụng' cho mục đầu tiên (https://docs.viettelex.vn)
        page.btn_paste.click()
        deadline = time.time() + 0.5
        while not sent_payloads and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.015)

        assert sent_payloads == [(0, "https://docs.viettelex.vn")]
        # Đảm bảo thao tác chèn không tự sinh thêm bản ghi rác
        assert clip_svc.count_items() == 2

        # Bấm 'Xóa toàn bộ' trên UI
        page.btn_clear_all.click()
        qapp.processEvents()
        assert clip_svc.count_items() == 0
        assert page.list_widget.count() == 0
    finally:
        kb.stop()
        win.request_force_quit()
        coord.shutdown()
        qapp.processEvents()
