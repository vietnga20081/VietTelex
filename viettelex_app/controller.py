# -*- coding: utf-8 -*-
"""
Application Controller kết nối giao diện PySide6 với các tầng dịch vụ.

Sử dụng cơ chế Qt Signal/Slot an toàn luồng (thread-safe), tuyệt đối không chạy
keyboard hook trực tiếp trên luồng giao diện.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import List, Optional, Protocol, Tuple

from PySide6.QtCore import QObject, QTimer, Signal

from core.engine_loader import resolve_telex_buffer_class
from services.config_service import AppConfig, ConfigService
from services.logging_service import DiagnosticCounters, LoggingService
from services.startup_service import StartupService
from viettelex_app import APP_NAME, APP_VERSION


class KeyboardServiceProtocol(Protocol):
    """Giao diện chuẩn để tích hợp Keyboard Hook Service."""

    @property
    def is_running(self) -> bool: ...

    @property
    def status_text(self) -> str: ...

    def set_enabled(self, enabled: bool) -> None: ...

    def set_profile_ime_override(self, override: Optional[bool]) -> None: ...

    def set_game_mode(self, active: bool) -> None: ...

    def update_hotkeys(self, toggle_hotkey: str, quit_hotkey: str) -> None: ...

    def start(self) -> bool: ...

    def stop(self, timeout: float = 2.0) -> bool: ...

    def restart(self) -> bool: ...


@dataclass(frozen=True)
class DiagnosticsSnapshot:
    app_name: str
    app_version: str
    is_frozen: bool
    python_version: str
    os_info: str
    started_at: str
    uptime_text: str
    ime_enabled: bool
    input_mode: str
    engine_status: str
    engine_ready: bool
    listener_running: bool
    listener_status: str
    background_mode_status: str
    startup_enabled: bool
    toggle_hotkey: str
    quit_hotkey: str
    config_path: str
    log_dir: str
    counters: DiagnosticCounters
    recent_logs: List[str]
    services_summary: str = ""


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class AppController(QObject):
    """Bộ điều khiển trung tâm quản lý trạng thái ứng dụng, cấu hình và chẩn đoán."""

    ime_state_changed = Signal(bool)
    config_changed = Signal(object)  # AppConfig
    theme_changed = Signal(str)      # 'light' | 'dark' | 'system'
    diagnostics_updated = Signal(object)  # DiagnosticsSnapshot
    notification_requested = Signal(str, str)  # (title, message)

    def __init__(
        self,
        config_service: ConfigService,
        logging_service: LoggingService,
        startup_service: StartupService,
        keyboard_service: Optional[KeyboardServiceProtocol] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.config_service = config_service
        self.logging_service = logging_service
        self.startup_service = startup_service
        self._keyboard_service = keyboard_service

        self._started_dt = datetime.now()
        self._is_shutdown = False
        self._config: AppConfig = self.config_service.load()

        # Đảm bảo nếu cấu hình bật Khởi động cùng Windows (mặc định luôn bật) thì tự động đăng ký HKCU Run
        if self._config.start_with_windows:
            self.startup_service.set_enabled(True, start_minimized=self._config.start_minimized)
        else:
            actual_startup = self.startup_service.is_enabled()
            if actual_startup:
                self._config.start_with_windows = True
                self.config_service.save(self._config)

        self._ime_enabled: bool = self._config.ime_enabled
        self._runtime_ime_override: Optional[bool] = None
        self._active_profile_label: str = ""
        self._engine_cls, self._engine_status = resolve_telex_buffer_class()
        if self._engine_cls is None:
            self.logging_service.warning(
                f"Kiểm tra Telex Engine lúc khởi động: {self._engine_status}."
            )
        else:
            self.logging_service.info(f"Kiểm tra Telex Engine thành công: {self._engine_status}.")

        self.logging_service.info(
            f"Khởi tạo {APP_NAME} v{APP_VERSION} (Chế độ: {'EXE' if self.is_frozen else 'Python Source'})."
        )

        # Bộ đếm thời gian chạy (cập nhật mỗi giây cho trang Chẩn đoán)
        self._uptime_timer = QTimer(self)
        self._uptime_timer.setInterval(1000)
        self._uptime_timer.timeout.connect(self._on_uptime_tick)
        self._uptime_timer.start()

    # ------------------------------------------------------------------
    # Thuộc tính truy xuất nhanh
    # ------------------------------------------------------------------

    @property
    def is_frozen(self) -> bool:
        return bool(getattr(sys, "frozen", False))

    @property
    def config(self) -> AppConfig:
        return self.config_service.config

    @property
    def ime_enabled(self) -> bool:
        if self._runtime_ime_override is not None:
            return self._runtime_ime_override
        return self._ime_enabled

    @property
    def user_ime_enabled(self) -> bool:
        return self._ime_enabled

    @property
    def active_profile_label(self) -> str:
        return self._active_profile_label

    def attach_keyboard_service(self, service: Optional[KeyboardServiceProtocol]) -> None:
        self._keyboard_service = service
        if service is not None:
            service.set_enabled(self._ime_enabled)
            if hasattr(service, "set_profile_ime_override"):
                service.set_profile_ime_override(self._runtime_ime_override)
            if hasattr(service, "set_game_mode"):
                service.set_game_mode(self._config.game_mode_enabled)
        self.refresh_diagnostics()

    # ------------------------------------------------------------------
    # Thao tác Bật / Tắt bộ gõ & Ghi đè tạm thời theo App Profile
    # ------------------------------------------------------------------

    def set_runtime_ime_override(self, override: Optional[bool], profile_label: str = "") -> None:
        """
        Áp dụng trạng thái bộ gõ tạm thời theo App Profile mà KHÔNG ghi đè `settings.json`
        và KHÔNG bắn thông báo Toast gây phiền nhiễu khi người dùng Alt+Tab.
        """
        prev_effective = self.ime_enabled
        self._runtime_ime_override = None if override is None else bool(override)
        self._active_profile_label = profile_label if override is not None else ""

        if self._keyboard_service is not None and hasattr(
            self._keyboard_service, "set_profile_ime_override"
        ):
            self._keyboard_service.set_profile_ime_override(self._runtime_ime_override)

        cur_effective = self.ime_enabled
        if cur_effective != prev_effective:
            self.ime_state_changed.emit(cur_effective)
        self.refresh_diagnostics()

    def set_ime_enabled(self, enabled: bool, notify: bool = True) -> None:
        enabled = bool(enabled)
        prev_effective = self.ime_enabled
        # Người dùng chủ động bấm chuyển đổi -> xóa ghi đè tạm thời ở phiên cửa sổ hiện tại
        self._runtime_ime_override = None
        self._active_profile_label = ""

        if self._ime_enabled == enabled and prev_effective == enabled:
            return

        self._ime_enabled = enabled
        if self._keyboard_service is not None:
            if hasattr(self._keyboard_service, "set_profile_ime_override"):
                self._keyboard_service.set_profile_ime_override(None)
            self._keyboard_service.set_enabled(enabled)

        cfg = self.config_service.config
        cfg.ime_enabled = enabled
        if cfg.auto_save:
            self.config_service.save(cfg)
            self._config = self.config_service.config

        state_label = "BẬT" if enabled else "TẮT"
        self.logging_service.info(f"Chuyển trạng thái bộ gõ: ĐANG {state_label}.")
        self.ime_state_changed.emit(enabled)

        # Tôn trọng Focus Mode: tạm ngưng hiển thị thông báo nổi khi đang tập trung
        if notify and cfg.notify_on_toggle and not cfg.focus_mode_enabled:
            self.notification_requested.emit(
                APP_NAME,
                f"Bộ gõ tiếng Việt hiện đang {state_label}.",
            )

        self.refresh_diagnostics()

    def toggle_ime(self, notify: bool = True) -> bool:
        self.set_ime_enabled(not self.ime_enabled, notify=notify)
        return self.ime_enabled

    # ------------------------------------------------------------------
    # Quản lý Cài đặt & Theme
    # ------------------------------------------------------------------

    def update_config(self, new_config: AppConfig) -> Tuple[bool, str]:
        prev_config = self.config_service.config

        ok, err = self.config_service.save(new_config)
        if not ok:
            self.refresh_diagnostics()
            return False, err

        saved = self.config_service.config

        # Nếu tùy chọn Khởi động cùng Windows hoặc Thu nhỏ lúc khởi động thay đổi -> cập nhật HKCU Run
        if (
            saved.start_with_windows != prev_config.start_with_windows
            or (saved.start_with_windows and saved.start_minimized != prev_config.start_minimized)
        ):
            st_ok, st_err = self.startup_service.set_enabled(
                saved.start_with_windows,
                start_minimized=saved.start_minimized,
            )
            if not st_ok:
                # Khôi phục lại cờ theo trạng thái thực tế nếu hệ điều hành từ chối
                saved.start_with_windows = self.startup_service.is_enabled()
                self.config_service.save(saved)
                self._config = self.config_service.config
                self.refresh_diagnostics()
                return False, st_err

        self._config = saved
        if saved.ime_enabled != self._ime_enabled:
            self._ime_enabled = saved.ime_enabled
            if self._keyboard_service is not None:
                self._keyboard_service.set_enabled(self._ime_enabled)
            self.ime_state_changed.emit(self._ime_enabled)

        if self._keyboard_service is not None and hasattr(self._keyboard_service, "set_game_mode"):
            self._keyboard_service.set_game_mode(saved.game_mode_enabled)

        if saved.theme != prev_config.theme:
            self.logging_service.info(f"Đổi giao diện sang chế độ: {saved.theme}.")
            self.theme_changed.emit(saved.theme)

        self.config_changed.emit(self.config)
        self.refresh_diagnostics()
        return True, ""

    def reset_defaults(self) -> AppConfig:
        prev_theme = self.config_service.config.theme
        defaults = self.config_service.reset_to_defaults()
        self.startup_service.set_enabled(
            defaults.start_with_windows,
            start_minimized=defaults.start_minimized,
        )
        self._config = defaults

        if self._ime_enabled != defaults.ime_enabled:
            self._ime_enabled = defaults.ime_enabled
            if self._keyboard_service is not None:
                self._keyboard_service.set_enabled(self._ime_enabled)
            self.ime_state_changed.emit(self._ime_enabled)

        if defaults.theme != prev_theme:
            self.theme_changed.emit(defaults.theme)

        self.config_changed.emit(self.config)
        self.refresh_diagnostics()
        return self.config

    # ------------------------------------------------------------------
    # Chẩn đoán & Nhật ký
    # ------------------------------------------------------------------

    def get_diagnostics_snapshot(self, recheck_modules: bool = False) -> DiagnosticsSnapshot:
        if recheck_modules:
            self._engine_cls, self._engine_status = resolve_telex_buffer_class()

        cfg = self.config_service.config
        engine_ready = self._engine_cls is not None

        if self._keyboard_service is not None:
            listener_running = self._keyboard_service.is_running
            listener_status = self._keyboard_service.status_text
        else:
            listener_running = False
            if not engine_ready:
                listener_status = "Chưa kích hoạt (thiếu telex_engine.py)"
            else:
                listener_status = "Chờ tích hợp dịch vụ nền (Mốc 3)"

        bg_status = (
            "Thu nhỏ xuống System Tray khi đóng"
            if cfg.minimize_to_tray_on_close
            else "Đóng trực tiếp khi nhấn X"
        )

        uptime_secs = int((datetime.now() - self._started_dt).total_seconds())
        py_ver = (
            "Đã đóng gói độc lập (EXE)"
            if self.is_frozen
            else f"Python {platform.python_version()} ({platform.architecture()[0]})"
        )

        svc_parts = [
            f"SmartText={'BẬT' if cfg.smart_text_enabled else 'TẮT'}",
            f"Clipboard={'BẬT' if cfg.clipboard_enabled else 'TẮT(Opt-in)'}",
            f"Profiles={'BẬT' if cfg.app_profiles_enabled else 'TẮT'}",
        ]
        if cfg.game_mode_enabled:
            svc_parts.append("GameMode=BẬT")
        if cfg.focus_mode_enabled:
            svc_parts.append("FocusMode=BẬT")
        services_summary = " · ".join(svc_parts)

        return DiagnosticsSnapshot(
            app_name=APP_NAME,
            app_version=APP_VERSION,
            is_frozen=self.is_frozen,
            python_version=py_ver,
            os_info=f"{platform.system()} {platform.release()} ({platform.version()})",
            started_at=self._started_dt.strftime("%Y-%m-%d %H:%M:%S"),
            uptime_text=format_duration(uptime_secs),
            ime_enabled=self.ime_enabled,
            input_mode=cfg.input_mode,
            engine_status=self._engine_status,
            engine_ready=engine_ready,
            listener_running=listener_running,
            listener_status=listener_status,
            background_mode_status=bg_status,
            startup_enabled=self.startup_service.is_enabled(),
            toggle_hotkey=cfg.toggle_hotkey,
            quit_hotkey=cfg.quit_hotkey,
            config_path=str(self.config_service.config_file),
            log_dir=str(self.logging_service.log_dir),
            counters=self.logging_service.get_counters(),
            recent_logs=self.logging_service.get_recent_entries(limit=150),
            services_summary=services_summary,
        )

    def refresh_diagnostics(self) -> DiagnosticsSnapshot:
        snap = self.get_diagnostics_snapshot(recheck_modules=True)
        self.diagnostics_updated.emit(snap)
        return snap

    def _on_uptime_tick(self) -> None:
        snap = self.get_diagnostics_snapshot(recheck_modules=False)
        self.diagnostics_updated.emit(snap)

    def format_diagnostic_report(self) -> str:
        """Xuất báo cáo chẩn đoán dạng văn bản sạch (không chứa dữ liệu gõ của người dùng)."""
        snap = self.get_diagnostics_snapshot(recheck_modules=True)
        lines = [
            f"=== BÁO CÁO CHẨN ĐOÁN {snap.app_name.upper()} ===",
            f"Phiên bản ứng dụng : {snap.app_version}",
            f"Môi trường chạy    : {snap.python_version}",
            f"Hệ điều hành       : {snap.os_info}",
            f"Thời điểm khởi chạy: {snap.started_at}",
            f"Thời gian hoạt động: {snap.uptime_text}",
            f"Trạng thái bộ gõ   : {'ĐANG BẬT' if snap.ime_enabled else 'ĐANG TẮT'} ({snap.input_mode})",
            f"Telex Engine       : {snap.engine_status}",
            f"Keyboard Listener  : {snap.listener_status}",
            f"Dịch vụ 2.0        : {snap.services_summary}",
            f"Chế độ chạy nền    : {snap.background_mode_status}",
            f"Khởi động Windows  : {'Đang bật' if snap.startup_enabled else 'Đang tắt'}",
            f"Phím tắt Bật/Tắt   : {snap.toggle_hotkey}",
            f"Phím tắt Thoát     : {snap.quit_hotkey}",
            f"Lỗi Keyboard Hook  : {snap.counters.hook_errors}",
            f"Lỗi Cấu hình       : {snap.counters.config_errors}",
            f"Lỗi Gửi Unicode    : {snap.counters.unicode_errors}",
            f"Thư mục nhật ký    : {snap.log_dir}",
            "",
            "--- NHẬT KÝ GẦN ĐÂY (20 DÒNG CUỐI) ---",
            *(snap.recent_logs[-20:] if snap.recent_logs else ["(Chưa có bản ghi nhật ký)"]),
        ]
        return "\n".join(lines)

    def open_log_directory(self) -> Tuple[bool, str]:
        log_dir: Path = self.logging_service.log_dir
        log_dir.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(log_dir))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(log_dir)])
            else:
                subprocess.Popen(["xdg-open", str(log_dir)])
            return True, str(log_dir)
        except Exception as exc:
            msg = f"Không thể mở thư mục nhật ký: {exc}"
            self.logging_service.warning(msg)
            return False, msg

    def clear_old_logs(self) -> int:
        count = self.logging_service.cleanup_old_logs(max_age_days=7, clear_current=True)
        self.refresh_diagnostics()
        return count

    def restart_keyboard_service(self) -> Tuple[bool, str]:
        """Khởi động lại Keyboard Listener an toàn và kiểm tra lại Telex Engine."""
        if self._keyboard_service is None:
            return False, "Chưa gắn dịch vụ Keyboard Hook."

        ok = self._keyboard_service.restart()
        self.refresh_diagnostics()
        if ok:
            return True, f"Đã khởi động lại Listener ({self._keyboard_service.status_text})."
        return False, f"Không thể khởi động lại Listener ({self._keyboard_service.status_text})."

    def shutdown(self) -> None:
        if self._is_shutdown:
            return
        self._is_shutdown = True
        self._uptime_timer.stop()
        if self._keyboard_service is not None and self._keyboard_service.is_running:
            self._keyboard_service.stop()
        cfg = self.config_service.config
        cfg.ime_enabled = self._ime_enabled
        self.config_service.save(cfg)
        self.logging_service.info(f"Đóng ứng dụng {APP_NAME} an toàn.")
        self.logging_service.close()
