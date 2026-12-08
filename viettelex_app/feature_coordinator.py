# -*- coding: utf-8 -*-
"""
FeatureCoordinator – Bộ điều phối trung tâm cho các module mở rộng của VietTelex 2.0.

Nhiệm vụ (Mốc 1 + Mốc 2):
- Quản lý vòng đời của `StorageService`, `PrivacyService`, `InputStateManager` và `SmartTextService`.
- Xử lý bung gõ tắt Smart Text (cả chế độ phím phân cách Space/Tab/Enter lẫn tức thì Instant),
  hỗ trợ hộp thoại biến động `{{...}}` bất đồng bộ an toàn luồng và hoàn tác lần bung cuối.
- Chuyển tiếp an toàn luồng các tổ hợp phím tắt mở rộng (`Clipboard`, `Command Palette`, `Game Mode`).
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys
from typing import Callable, Dict, Optional

if sys.platform == "win32":
    from ctypes import wintypes

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QWidget

from core.input_state_manager import InputStateManager
from core.keyboard_service import (
    KeyboardService,
    VK_RETURN,
    VK_SPACE,
    VK_TAB,
    win32_send_ctrl_v,
)
from core.linux_backend import (
    linux_get_external_foreground_window,
    linux_get_process_from_window,
    linux_restore_window_focus,
)
from services.analytics_service import AnalyticsService
from services.app_profile_service import AppProfileService, ResolvedAppDecision
from services.clipboard_service import ClipboardEntry, ClipboardService
from services.config_service import AppConfig
from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.smart_text_service import ExpansionPlan, SmartTextService
from services.storage_service import StorageService
from services.text_processing_service import TextProcessingService
from ui.command_palette import CommandRegistry, PaletteCommand
from viettelex_app import APP_NAME
from viettelex_app.controller import AppController

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def get_external_foreground_hwnd() -> int:
    """
    Trả về mã cửa sổ (`HWND` trên Windows hoặc `Window ID` trên Linux X11) đang active
    nếu nó KHÔNG thuộc tiến trình VietTelex hiện tại; ngược lại trả về `0`.
    """
    if sys.platform.startswith("linux"):
        return linux_get_external_foreground_window()
    if sys.platform != "win32":
        return 0
    try:
        u32 = ctypes.windll.user32
        hwnd = int(u32.GetForegroundWindow())
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == os.getpid():
            return 0
        return hwnd
    except Exception:
        return 0


def get_process_exe_from_hwnd(hwnd: int) -> str:
    """Lấy tên tiến trình của cửa sổ `hwnd` (không đọc tiêu đề hay nội dung văn bản cửa sổ)."""
    if not hwnd:
        return ""
    if sys.platform.startswith("linux"):
        return linux_get_process_from_window(int(hwnd))
    if sys.platform != "win32":
        return ""
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        if not pid.value:
            return ""
        hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not hproc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            if k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
            return ""
        finally:
            k32.CloseHandle(hproc)
    except Exception:
        return ""


def restore_window_focus(hwnd: int) -> None:
    if not hwnd:
        return
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.SetForegroundWindow(int(hwnd))
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        linux_restore_window_focus(int(hwnd))


class _FeatureHotkeyBridge(QObject):
    clipboard_hotkey_triggered = Signal()
    command_palette_hotkey_triggered = Signal()
    game_mode_hotkey_triggered = Signal()
    variable_prompt_triggered = Signal(object, int)  # (ExpansionPlan, target_hwnd)
    snippet_expanded_signal = Signal(str)            # snippet_id


class FeatureCoordinator(QObject):
    """Điều phối các nền tảng dữ liệu, quyền riêng tư, Smart Text và phím tắt mở rộng."""

    clipboard_popup_requested = Signal(int)
    command_palette_requested = Signal(int)
    game_mode_changed = Signal(bool)
    focus_mode_changed = Signal(bool)
    snippet_expanded = Signal(str)
    clipboard_history_updated = Signal()
    clipboard_item_pasted = Signal(int)
    foreground_app_changed = Signal(str, str)  # (exe_name, matched_profile_display_name)
    text_operation_performed = Signal(str)     # tên thao tác xử lý văn bản

    def __init__(
        self,
        controller: AppController,
        logging_service: LoggingService,
        base_data_dir: Optional[Path] = None,
        storage_service: Optional[StorageService] = None,
        privacy_service: Optional[PrivacyService] = None,
        input_state_manager: Optional[InputStateManager] = None,
        smart_text_service: Optional[SmartTextService] = None,
        clipboard_service: Optional[ClipboardService] = None,
        app_profile_service: Optional[AppProfileService] = None,
        text_processing_service: Optional[TextProcessingService] = None,
        analytics_service: Optional[AnalyticsService] = None,
        attach_system_clipboard: bool = True,
        enable_foreground_monitor: bool = True,
        variable_prompt_handler: Optional[
            Callable[[ExpansionPlan, Dict[str, str]], Optional[Dict[str, str]]]
        ] = None,
        foreground_exe_resolver: Optional[Callable[[], str]] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.logging_service = logging_service

        self.storage = storage_service or StorageService(
            base_dir=base_data_dir,
            logging_service=logging_service,
        )
        self.privacy = privacy_service or PrivacyService()
        self.input_state = input_state_manager or InputStateManager()
        self.smart_text = smart_text_service or SmartTextService(
            storage=self.storage,
            privacy=self.privacy,
            logging_service=logging_service,
        )
        self.clipboard = clipboard_service or ClipboardService(
            storage=self.storage,
            privacy=self.privacy,
            logging_service=logging_service,
        )
        self.app_profiles = app_profile_service or AppProfileService(
            storage=self.storage,
            privacy=self.privacy,
            logging_service=logging_service,
        )
        self.text_processor = text_processing_service or TextProcessingService()
        self.analytics = analytics_service or AnalyticsService(
            storage=self.storage,
            enabled=self.controller.config.analytics_enabled,
        )
        self.command_registry = CommandRegistry()

        self._variable_prompt_handler = variable_prompt_handler
        self._foreground_exe_resolver = foreground_exe_resolver

        self._keyboard_service: Optional[KeyboardService] = None
        self._last_external_hwnd: int = 0
        self._last_polled_hwnd: int = 0
        self._current_external_exe: str = ""
        self._hwnd_exe_cache: Dict[int, str] = {}
        self._is_shutdown: bool = False

        self._bridge = _FeatureHotkeyBridge(self)
        self._bridge.clipboard_hotkey_triggered.connect(
            self._handle_clipboard_hotkey,
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.command_palette_hotkey_triggered.connect(
            self._handle_command_palette_hotkey,
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.game_mode_hotkey_triggered.connect(
            self.toggle_game_mode,
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.variable_prompt_triggered.connect(
            self._handle_variable_prompt_on_ui,
            Qt.ConnectionType.QueuedConnection,
        )
        self._bridge.snippet_expanded_signal.connect(
            self.snippet_expanded.emit,
            Qt.ConnectionType.QueuedConnection,
        )

        self._sync_from_config(self.controller.config)
        self.controller.config_changed.connect(self._sync_from_config)
        self.controller.ime_state_changed.connect(
            lambda enabled: self.input_state.update_context(user_ime_enabled=enabled)
        )

        # Dọn mục quá hạn lúc khởi động & kết nối bộ lắng nghe QClipboard (nếu có QGuiApplication)
        self.clipboard.purge_expired_items(retention_days=self.controller.config.clipboard_retention_days)
        if attach_system_clipboard:
            sys_clip = QGuiApplication.clipboard()
            if sys_clip is not None:
                sys_clip.dataChanged.connect(self._on_system_clipboard_changed)

        self._fg_timer = QTimer(self)
        self._fg_timer.setInterval(250)
        self._fg_timer.timeout.connect(self._poll_foreground_window)
        if enable_foreground_monitor:
            self._fg_timer.start()

        self._analytics_timer = QTimer(self)
        self._analytics_timer.setInterval(15000)
        self._analytics_timer.timeout.connect(self._on_analytics_heartbeat)
        self._analytics_timer.start()

        self.text_operation_performed.connect(lambda _op: self.analytics.record_text_operation())

    @property
    def last_external_hwnd(self) -> int:
        return self._last_external_hwnd

    def capture_external_hwnd(self) -> int:
        hwnd = get_external_foreground_hwnd()
        if hwnd:
            self._last_external_hwnd = hwnd
        return self._last_external_hwnd

    def _resolve_current_foreground_exe(self) -> str:
        if self._foreground_exe_resolver is not None:
            return self._foreground_exe_resolver()
        hwnd = self.capture_external_hwnd()
        if not hwnd:
            return self._current_external_exe
        return self._resolve_exe_for_hwnd(hwnd)

    def _resolve_exe_for_hwnd(self, hwnd: int) -> str:
        cached = self._hwnd_exe_cache.get(hwnd)
        if cached is not None:
            return cached
        exe = get_process_exe_from_hwnd(hwnd)
        if len(self._hwnd_exe_cache) > 128:
            self._hwnd_exe_cache.clear()
        if exe:
            self._hwnd_exe_cache[hwnd] = exe
        return exe

    def _poll_foreground_window(self) -> None:
        """Kiểm tra siêu nhẹ (~0.3 µs khi không đổi cửa sổ) để tự áp dụng App Profile."""
        if self._is_shutdown:
            return
        hwnd = get_external_foreground_hwnd()
        if not hwnd or hwnd == self._last_polled_hwnd:
            return
        self._last_polled_hwnd = hwnd
        self._last_external_hwnd = hwnd
        exe = self._resolve_exe_for_hwnd(hwnd)
        if exe and exe != self._current_external_exe:
            self.apply_foreground_app(exe)

    def apply_foreground_app(self, exe_name: str) -> ResolvedAppDecision:
        """
        Áp dụng cấu hình riêng cho `exe_name` trong bộ nhớ RAM (không ghi đè `settings.json`),
        hoặc tự động khôi phục cấu hình gốc khi chuyển sang ứng dụng không có Profile riêng.
        """
        cfg = self.controller.config
        decision = self.app_profiles.evaluate_foreground_app(
            exe_name,
            profiles_feature_enabled=cfg.app_profiles_enabled,
        )
        self._current_external_exe = decision.exe_name

        effective_game = bool(cfg.game_mode_enabled or decision.auto_game_mode)
        prof_label = decision.matched_profile.display_name if decision.matched_profile else ""

        self.input_state.update_context(
            user_ime_enabled=self.controller.user_ime_enabled,
            profile_ime_override=decision.ime_override,
            profile_smart_text_override=decision.smart_text_override,
            smart_text_global_enabled=cfg.smart_text_enabled,
            game_mode_active=effective_game,
            focus_mode_active=cfg.focus_mode_enabled,
            foreground_exe=decision.exe_name,
        )

        self.controller.set_runtime_ime_override(decision.ime_override, profile_label=prof_label)
        if self._keyboard_service is not None:
            self._keyboard_service.set_profile_ime_override(decision.ime_override)
            self._keyboard_service.set_game_mode(effective_game)

        self.foreground_app_changed.emit(decision.exe_name, prof_label)
        return decision

    def reapply_current_app_profile(self) -> None:
        if self._current_external_exe:
            self.apply_foreground_app(self._current_external_exe)
        else:
            self.apply_foreground_app("")

    def bind_keyboard_service(self, keyboard_service: KeyboardService) -> None:
        """Gắn các phím tắt mở rộng và bộ xử lý Smart Text vào tiến trình Listener duy nhất."""
        self._keyboard_service = keyboard_service
        self._register_hotkeys_from_config(self.controller.config)
        keyboard_service.set_game_mode(self.controller.config.game_mode_enabled)

    # ------------------------------------------------------------------
    # Xử lý Bung gõ tắt Smart Text từ Keyboard Hook (O(1) non-blocking)
    # ------------------------------------------------------------------

    def on_hook_word_boundary(
        self,
        raw_token: str,
        displayed_text: str,
        displayed_len: int,
        delimiter_vk: int,
    ) -> bool:
        """
        Callback từ `KeyboardService` khi gặp phím ranh giới (`Space`, `Tab`, `Enter`).
        Trả về `True` nếu đã kích hoạt bung mẫu (cần chặn phím ranh giới gốc).
        """
        cfg = self.controller.config
        if not cfg.smart_text_enabled or cfg.smart_text_trigger == "instant":
            return False

        # Kiểm tra siêu nhanh O(1) trong bảng băm trước khi chạm bất kỳ tra cứu nào khác
        if not self.smart_text.has_active_trigger(raw_token):
            return False

        trigger_mode = cfg.smart_text_trigger
        delimiter_suffix = ""
        if trigger_mode == "space":
            if delimiter_vk == VK_SPACE:
                delimiter_suffix = " "
            elif delimiter_vk == VK_TAB:
                delimiter_suffix = ""
            else:
                return False
        elif trigger_mode == "tab":
            if delimiter_vk != VK_TAB:
                return False
            delimiter_suffix = ""
        elif trigger_mode == "enter":
            if delimiter_vk != VK_RETURN:
                return False
            delimiter_suffix = ""
        else:
            return False

        return self._execute_expansion_if_matched(
            raw_token=raw_token,
            displayed_text=displayed_text,
            displayed_len=displayed_len,
            delimiter_suffix=delimiter_suffix,
        )

    def on_hook_instant_token(
        self,
        raw_token: str,
        displayed_text: str,
        displayed_len: int,
    ) -> bool:
        """Callback từ `KeyboardService` khi người dùng chọn chế độ bung tức thì (`instant`)."""
        cfg = self.controller.config
        if not cfg.smart_text_enabled or cfg.smart_text_trigger != "instant":
            return False

        if not self.smart_text.has_active_trigger(raw_token):
            return False

        # Lưu ý: ở chế độ instant, ký tự cuối cùng của từ khóa bị chặn lại (chưa in ra màn hình),
        # nên số ký tự đã hiện trước đó trên màn hình cần xóa là `max(0, displayed_len - 1)`.
        return self._execute_expansion_if_matched(
            raw_token=raw_token,
            displayed_text=displayed_text,
            displayed_len=max(0, displayed_len - 1),
            delimiter_suffix="",
        )

    def _execute_expansion_if_matched(
        self,
        raw_token: str,
        displayed_text: str,
        displayed_len: int,
        delimiter_suffix: str,
    ) -> bool:
        if self._keyboard_service is None:
            return False

        cfg = self.controller.config
        ctx = self.input_state.get_context_snapshot()
        fg_exe = self._resolve_current_foreground_exe()
        plan = self.smart_text.plan_expansion(
            raw_token=raw_token,
            displayed_text=displayed_text,
            displayed_len=displayed_len,
            smart_text_enabled=ctx.effective_smart_text_enabled,
            ime_currently_vietnamese=self.controller.ime_enabled,
            game_mode_active=ctx.game_mode_active,
            foreground_exe=fg_exe,
            delimiter_suffix=delimiter_suffix,
        )
        if plan is None:
            return False

        # Trường hợp 1: Mẫu có biến động cần hỏi người dùng -> chuyển về luồng UI qua QueuedConnection
        if plan.required_prompt_vars:
            target_hwnd = self.capture_external_hwnd()
            if plan.backspaces_needed > 0:
                self._keyboard_service.enqueue_replacement(plan.backspaces_needed, "")
            self._bridge.variable_prompt_triggered.emit(plan, target_hwnd)
            return True

        # Trường hợp 2: Bung trực tiếp qua hàng đợi SendWorker tách biệt
        full_insert = self.smart_text.commit_expansion_record(plan, plan.rendered_preview)
        self._keyboard_service.enqueue_replacement(plan.backspaces_needed, full_insert)
        self.analytics.record_snippet_expanded(len(plan.snippet.trigger), len(full_insert))
        self._bridge.snippet_expanded_signal.emit(plan.snippet.id)
        return True

    def _handle_variable_prompt_on_ui(self, plan: ExpansionPlan, target_hwnd: int) -> None:
        if self._keyboard_service is None:
            return

        defaults = self.smart_text.get_variables()
        user_values: Optional[Dict[str, str]] = None

        if self._variable_prompt_handler is not None:
            user_values = self._variable_prompt_handler(plan, defaults)
        else:
            from ui.smart_text_page import VariablePromptDialog

            dlg = VariablePromptDialog(
                snippet_title=plan.snippet.title,
                var_names=plan.required_prompt_vars,
                defaults=defaults,
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                user_values = dlg.get_values()

        restore_window_focus(target_hwnd)

        if user_values is None:
            # Người dùng bấm Hủy -> trả lại nguyên văn chuỗi từ khóa đã xóa tạm trước đó
            if plan.trigger_displayed:
                QTimer.singleShot(
                    25,
                    lambda: self._keyboard_service and self._keyboard_service.enqueue_replacement(
                        0, plan.trigger_displayed
                    ),
                )
            return

        rendered = self.smart_text.render_template(plan.snippet.content, overrides=user_values)
        full_insert = self.smart_text.commit_expansion_record(plan, rendered)
        QTimer.singleShot(
            35,
            lambda: self._deliver_prompted_expansion(full_insert, plan.snippet.id),
        )

    def _deliver_prompted_expansion(self, full_insert: str, snippet_id: str) -> None:
        if self._keyboard_service is not None:
            self._keyboard_service.enqueue_replacement(0, full_insert)
            self.analytics.record_snippet_expanded(2, len(full_insert))
            self.snippet_expanded.emit(snippet_id)

    def undo_last_smart_text_expansion(self) -> bool:
        """Hoàn tác lần bung mẫu gần nhất, trả lại từ khóa ban đầu cho cửa sổ đích."""
        if self._keyboard_service is None:
            return False
        payload = self.smart_text.consume_undo_payload()
        if payload is None:
            return False
        erase_count, original_displayed = payload
        if self._last_external_hwnd:
            restore_window_focus(self._last_external_hwnd)
        self._keyboard_service.enqueue_replacement(erase_count, original_displayed)
        return True

    def create_smart_text_page(self, parent: Optional[QWidget] = None) -> QWidget:
        """Factory khởi tạo lười trang giao diện `SmartTextPage`."""
        from ui.smart_text_page import SmartTextPage

        page = SmartTextPage(
            controller=self.controller,
            smart_text_service=self.smart_text,
            on_undo_requested=self.undo_last_smart_text_expansion,
            on_backup_requested=lambda path: self.storage.create_backup_archive(path).exists(),
            on_restore_requested=self.storage.restore_backup_archive,
            parent=parent,
        )
        self.snippet_expanded.connect(lambda _sid: page.reload_list(keep_selection=True))
        return page

    # ------------------------------------------------------------------
    # Lắng nghe & Chèn lại Lịch sử Clipboard (Module B)
    # ------------------------------------------------------------------

    def _on_system_clipboard_changed(self) -> None:
        if self._is_shutdown or self.clipboard.is_in_internal_operation:
            return
        cfg = self.controller.config
        if not cfg.clipboard_enabled or cfg.clipboard_paused:
            return

        sys_clip = QGuiApplication.clipboard()
        if sys_clip is None:
            return
        mime = sys_clip.mimeData()
        # Chỉ lưu văn bản thuần (không lưu ảnh / file nhị phân khi chưa cho phép)
        if mime is None or not mime.hasText() or mime.hasImage() or mime.hasUrls():
            return

        text = mime.text()
        fg_exe = self._resolve_current_foreground_exe()
        entry = self.clipboard.capture_text(
            text,
            opt_in_enabled=cfg.clipboard_enabled,
            paused=cfg.clipboard_paused,
            foreground_exe=fg_exe,
            max_items=cfg.clipboard_max_items,
            retention_days=cfg.clipboard_retention_days,
        )
        if entry is not None:
            self.clipboard_history_updated.emit()

    def paste_clipboard_entry(
        self,
        entry: ClipboardEntry,
        hide_host_window: Optional[QWidget] = None,
    ) -> bool:
        """
        Đặt mục Clipboard đã chọn vào Clipboard hệ thống dưới `internal_operation_guard`,
        trả focus về cửa sổ người dùng đang làm việc (`last_external_hwnd`) và chèn nội dung.
        """
        sys_clip = QGuiApplication.clipboard()
        if sys_clip is not None:
            with self.clipboard.internal_operation_guard():
                sys_clip.setText(entry.content)

        if hide_host_window is not None and hide_host_window.isVisible():
            # Nếu người dùng mở nhanh để chèn vào cửa sổ ngoài, ẩn hoặc trả focus mượt mà
            if self._last_external_hwnd:
                restore_window_focus(self._last_external_hwnd)

        if self._keyboard_service is None:
            return False

        def _deliver_paste() -> None:
            if self._keyboard_service is None:
                return
            if len(entry.content) > 600:
                self._keyboard_service.send_ctrl_v()
            else:
                self._keyboard_service.enqueue_replacement(0, entry.content)
            self.analytics.record_clipboard_paste(len(entry.content))
            self.clipboard_item_pasted.emit(entry.id)

        if self._last_external_hwnd:
            restore_window_focus(self._last_external_hwnd)
            QTimer.singleShot(35, _deliver_paste)
        else:
            _deliver_paste()
        return True

    def create_clipboard_page(self, host_window: Optional[QWidget] = None) -> QWidget:
        """Factory khởi tạo lười trang giao diện `ClipboardPage`."""
        from ui.clipboard_page import ClipboardPage

        page = ClipboardPage(
            controller=self.controller,
            clipboard_service=self.clipboard,
            on_paste_requested=lambda entry: self.paste_clipboard_entry(entry, hide_host_window=host_window),
            parent=host_window,
        )
        self.clipboard_history_updated.connect(lambda: page.reload_items(keep_selection=True))
        return page

    def create_app_profiles_page(self, parent: Optional[QWidget] = None) -> QWidget:
        """Factory khởi tạo lười trang giao diện `AppProfilesPage`."""
        from ui.app_profiles_page import AppProfilesPage

        page = AppProfilesPage(
            controller=self.controller,
            profile_service=self.app_profiles,
            on_profiles_mutated=self.reapply_current_app_profile,
            parent=parent,
        )
        self.foreground_app_changed.connect(page.update_detected_foreground_label)
        if self._current_external_exe:
            decision = self.app_profiles.evaluate_foreground_app(
                self._current_external_exe,
                profiles_feature_enabled=self.controller.config.app_profiles_enabled,
            )
            p_lbl = decision.matched_profile.display_name if decision.matched_profile else ""
            page.update_detected_foreground_label(self._current_external_exe, p_lbl)
        return page

    # ------------------------------------------------------------------
    # Hỗ trợ Biên tập Văn bản Tiếng Việt (Module D)
    # ------------------------------------------------------------------

    def copy_text_safely(self, text: str) -> None:
        sys_clip = QGuiApplication.clipboard()
        if sys_clip is not None:
            with self.clipboard.internal_operation_guard():
                sys_clip.setText(text)

    def insert_processed_text_to_external_app(self, text: str) -> bool:
        if not text or self._keyboard_service is None:
            return False
        self.copy_text_safely(text)

        def _deliver() -> None:
            if self._keyboard_service is None:
                return
            if len(text) > 600:
                self._keyboard_service.send_ctrl_v()
            else:
                self._keyboard_service.enqueue_replacement(0, text)

        if self._last_external_hwnd:
            restore_window_focus(self._last_external_hwnd)
            QTimer.singleShot(35, _deliver)
        else:
            _deliver()
        self.text_operation_performed.emit("insert_to_app")
        return True

    def transform_clipboard_quick(self, op_name: str, fn: Callable[[str], str]) -> bool:
        """Biến đổi nhanh văn bản hiện có trong Clipboard (dùng cho Command Palette & Quick Actions)."""
        sys_clip = QGuiApplication.clipboard()
        if sys_clip is None or not sys_clip.text():
            return False
        transformed = fn(sys_clip.text())
        self.copy_text_safely(transformed)
        self.text_operation_performed.emit(op_name)
        return True

    def create_writing_assistant_page(self, parent: Optional[QWidget] = None) -> QWidget:
        """Factory khởi tạo lười trang giao diện `WritingAssistantPage`."""
        from ui.writing_assistant_page import WritingAssistantPage

        return WritingAssistantPage(
            controller=self.controller,
            text_service=self.text_processor,
            on_copy_safe=self.copy_text_safely,
            on_insert_to_app=self.insert_processed_text_to_external_app,
            on_operation_applied=self.text_operation_performed.emit,
            parent=parent,
        )

    # ------------------------------------------------------------------
    # Thống kê Năng suất, Quyền riêng tư & Command Palette (Modules E & F)
    # ------------------------------------------------------------------

    def on_hook_ime_transform(self) -> None:
        """Đếm nhẹ O(1) trong RAM số lần chuyển đổi dấu Telex (0% nội dung phím bấm)."""
        self.analytics.record_ime_transform()

    def _on_analytics_heartbeat(self) -> None:
        if not self._is_shutdown:
            self.analytics.record_active_seconds(15)
            self.analytics.flush()

    def wipe_all_privacy_history(self) -> None:
        """Xóa ngay lập tức toàn bộ lịch sử Clipboard và dữ liệu Thống kê năng suất cục bộ."""
        self.clipboard.clear_all(keep_pinned=False)
        self.analytics.clear_all_metrics()
        self.clipboard_history_updated.emit()

    def create_analytics_page(self, parent: Optional[QWidget] = None) -> QWidget:
        """Factory khởi tạo lười trang giao diện `AnalyticsPage`."""
        from ui.analytics_page import AnalyticsPage

        return AnalyticsPage(
            controller=self.controller,
            analytics_service=self.analytics,
            parent=parent,
        )

    def populate_default_commands(self, navigate_to_page_cb: Callable[[str], None]) -> None:
        """Đăng ký toàn bộ lệnh cốt lõi và nhà cung cấp lệnh mẫu văn bản động cho Command Palette."""
        cfg = self.controller.config
        reg = self.command_registry

        reg.register(
            PaletteCommand(
                id="toggle_ime",
                title="Chuyển chế độ Tiếng Việt / Tiếng Anh",
                description="Đảo nhanh trạng thái bật/tắt bộ gõ Telex hiện tại",
                icon_kind="dashboard",
                shortcut_hint=cfg.toggle_hotkey,
                handler=lambda: self.controller.toggle_ime(notify=True),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="open_smart_text",
                title="Mở Smart Text Studio (Gõ tắt)",
                description="Quản lý mẫu văn bản, từ khóa gõ tắt và biến động",
                icon_kind="smart_text",
                handler=lambda: navigate_to_page_cb("smart_text"),
            )
        )
        reg.register(
            PaletteCommand(
                id="open_clipboard",
                title="Mở Clipboard Manager",
                description="Tìm kiếm, ghim và chèn lại lịch sử Clipboard cục bộ",
                icon_kind="clipboard",
                shortcut_hint=cfg.clipboard_hotkey,
                handler=lambda: navigate_to_page_cb("clipboard"),
            )
        )
        reg.register(
            PaletteCommand(
                id="open_writing_assistant",
                title="Mở Writing Assistant (Biên tập tiếng Việt)",
                description="Kiểm tra lỗi chính tả, chuẩn hóa Unicode NFC, dấu câu, bỏ dấu",
                icon_kind="assistant",
                handler=lambda: navigate_to_page_cb("writing_assistant"),
            )
        )
        reg.register(
            PaletteCommand(
                id="open_app_profiles",
                title="Mở Smart App Profiles (Cấu hình theo ứng dụng)",
                description="Thiết lập chế độ Việt/Anh, loại trừ và Game Mode cho từng .exe",
                icon_kind="profiles",
                handler=lambda: navigate_to_page_cb("app_profiles"),
            )
        )
        reg.register(
            PaletteCommand(
                id="open_analytics",
                title="Mở Thống kê Năng suất (Analytics)",
                description="Xem thời gian tiết kiệm ước tính và biểu đồ hoạt động",
                icon_kind="analytics",
                handler=lambda: navigate_to_page_cb("analytics"),
            )
        )
        reg.register(
            PaletteCommand(
                id="open_settings",
                title="Mở Cài đặt & Quyền riêng tư",
                description="Tùy chỉnh phím tắt, giao diện Sáng/Tối và Privacy Dashboard",
                icon_kind="settings",
                handler=lambda: navigate_to_page_cb("settings"),
            )
        )
        reg.register(
            PaletteCommand(
                id="clip_upper",
                title="Clipboard: Chuyển thành CHỮ HOA",
                description="Chuyển toàn bộ văn bản đang có trong Clipboard sang chữ in hoa",
                icon_kind="assistant",
                handler=lambda: self._run_quick_clip_cmd("uppercase", self.text_processor.to_uppercase, "CHỮ HOA"),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="clip_lower",
                title="Clipboard: Chuyển thành chữ thường",
                description="Chuyển toàn bộ văn bản đang có trong Clipboard sang chữ thường",
                icon_kind="assistant",
                handler=lambda: self._run_quick_clip_cmd("lowercase", self.text_processor.to_lowercase, "chữ thường"),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="clip_remove_accent",
                title="Clipboard: Bỏ dấu tiếng Việt",
                description="Chuyển văn bản tiếng Việt trong Clipboard thành không dấu",
                icon_kind="assistant",
                handler=lambda: self._run_quick_clip_cmd(
                    "remove_diacritics",
                    self.text_processor.remove_vietnamese_diacritics,
                    "không dấu",
                ),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="clip_nfc_clean",
                title="Clipboard: Chuẩn hóa Unicode NFC & Định dạng sạch",
                description="Sửa dấu tổ hợp rời NFD, khoảng trắng thừa và dấu câu trong Clipboard",
                icon_kind="assistant",
                handler=lambda: self._run_quick_clip_cmd(
                    "clean_all",
                    self.text_processor.clean_and_format_document,
                    "chuẩn Unicode NFC",
                ),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="toggle_game_mode",
                title="Bật / Tắt Game Mode (Bảo toàn WASD)",
                description="Tạm ngưng gõ tắt và popup mở rộng khi chơi game",
                icon_kind="profiles",
                shortcut_hint=cfg.game_mode_hotkey,
                handler=lambda: self.toggle_game_mode(),
                restores_external_focus=True,
            )
        )
        reg.register(
            PaletteCommand(
                id="toggle_focus_mode",
                title="Bật / Tắt Focus Mode (Chế độ Tập trung)",
                description="Tạm dừng mọi thông báo nổi và popup ngoài ý muốn",
                icon_kind="dashboard",
                handler=lambda: self.set_focus_mode(not self.controller.config.focus_mode_enabled),
                restores_external_focus=True,
            )
        )

        def _dynamic_snippet_commands():
            cmds = []
            for item in self.smart_text.list_snippets():
                if not item.enabled:
                    continue
                rendered = self.smart_text.render_template(item.content)
                cmds.append(
                    PaletteCommand(
                        id=f"insert_snippet:{item.id}",
                        title=f"Chèn mẫu: {item.trigger} — {item.title}",
                        description=f"Nhóm: {item.category} · Chèn trực tiếp vào ứng dụng đang mở",
                        icon_kind="smart_text",
                        handler=lambda txt=rendered: self.insert_processed_text_to_external_app(txt),
                        restores_external_focus=True,
                    )
                )
            return cmds

        reg.add_dynamic_provider(_dynamic_snippet_commands)

    def _run_quick_clip_cmd(self, op_name: str, fn: Callable[[str], str], label: str) -> None:
        if self.transform_clipboard_quick(op_name, fn):
            if not self.controller.config.focus_mode_enabled:
                self.controller.notification_requested.emit(
                    "Đã biến đổi Clipboard",
                    f"Nội dung Clipboard đã được chuyển sang {label}.",
                )

    # ------------------------------------------------------------------
    # Phím tắt mở rộng & Chế độ Game / Focus
    # ------------------------------------------------------------------

    def _register_hotkeys_from_config(self, cfg: AppConfig) -> None:
        if self._keyboard_service is None:
            return
        self._keyboard_service.register_extra_hotkey(
            "clipboard",
            cfg.clipboard_hotkey,
            self._on_clipboard_hk_from_hook,
        )
        self._keyboard_service.register_extra_hotkey(
            "command_palette",
            cfg.command_palette_hotkey,
            self._on_palette_hk_from_hook,
        )
        self._keyboard_service.register_extra_hotkey(
            "game_mode",
            cfg.game_mode_hotkey,
            self._bridge.game_mode_hotkey_triggered.emit,
        )

    def _on_clipboard_hk_from_hook(self) -> None:
        self.capture_external_hwnd()
        self._bridge.clipboard_hotkey_triggered.emit()

    def _on_palette_hk_from_hook(self) -> None:
        self.capture_external_hwnd()
        self._bridge.command_palette_hotkey_triggered.emit()

    def _handle_clipboard_hotkey(self) -> None:
        if self.controller.config.focus_mode_enabled:
            return
        self.clipboard_popup_requested.emit(self._last_external_hwnd)

    def _handle_command_palette_hotkey(self) -> None:
        if self.controller.config.focus_mode_enabled:
            return
        self.command_palette_requested.emit(self._last_external_hwnd)

    def toggle_game_mode(self) -> bool:
        cfg = self.controller.config
        new_state = not cfg.game_mode_enabled
        cfg.game_mode_enabled = new_state
        self.controller.update_config(cfg)
        self.game_mode_changed.emit(new_state)
        if not cfg.focus_mode_enabled:
            self.controller.notification_requested.emit(
                APP_NAME,
                f"Game Mode: {'ĐANG BẬT' if new_state else 'ĐÃ TẮT'}.",
            )
        return new_state

    def set_focus_mode(self, enabled: bool) -> None:
        cfg = self.controller.config
        enabled = bool(enabled)
        if cfg.focus_mode_enabled == enabled:
            return
        cfg.focus_mode_enabled = enabled
        self.controller.update_config(cfg)
        self.focus_mode_changed.emit(enabled)

    def _sync_from_config(self, cfg: AppConfig) -> None:
        self.analytics.set_enabled(cfg.analytics_enabled)
        self.input_state.update_context(
            user_ime_enabled=self.controller.user_ime_enabled,
            smart_text_global_enabled=cfg.smart_text_enabled,
            game_mode_active=cfg.game_mode_enabled,
            focus_mode_active=cfg.focus_mode_enabled,
        )
        self._register_hotkeys_from_config(cfg)
        if self._current_external_exe:
            self.apply_foreground_app(self._current_external_exe)
        elif not cfg.app_profiles_enabled:
            self.controller.set_runtime_ime_override(None)

    def shutdown(self) -> None:
        if self._is_shutdown:
            return
        self._is_shutdown = True
        self._fg_timer.stop()
        self._analytics_timer.stop()
        self.analytics.flush()
        self.storage.close()
