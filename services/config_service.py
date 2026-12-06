# -*- coding: utf-8 -*-
"""
Dịch vụ quản lý cấu hình người dùng của VietTelex (lưu định dạng JSON).

Đáp ứng yêu cầu Mục 5.2 & Mục 7 Master Prompt:
- Lưu cục bộ trong thư mục người dùng (%APPDATA%/VietTelex/config/settings.json).
- Không crash khi file cấu hình bị lỗi/hỏng; tự động khôi phục mặc định và ghi log.
- Kiểm tra tính hợp lệ và xung đột phím tắt.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import shutil
from typing import Any, Dict, Optional, Tuple

from services.logging_service import LoggingService, get_default_app_data_dir

VALID_THEMES = ("light", "dark", "system")

# Các tổ hợp phím hệ thống/soạn thảo tuyệt đối không cho phép ghi đè làm hotkey bộ gõ
RESERVED_SHORTCUTS = {
    "Ctrl+C",
    "Ctrl+V",
    "Ctrl+X",
    "Ctrl+Z",
    "Ctrl+Y",
    "Ctrl+A",
    "Ctrl+S",
    "Ctrl+F",
    "Ctrl+P",
    "Ctrl+N",
    "Ctrl+W",
    "Ctrl+T",
    "Alt+Tab",
    "Alt+F4",
    "Ctrl+Alt+Delete",
}


def normalize_hotkey(shortcut: str) -> str:
    """
    Chuẩn hóa chuỗi phím tắt về dạng chuẩn 'Ctrl+Shift+V', 'Alt+Z', ...
    Trả về chuỗi rỗng nếu không hợp lệ.
    """
    if not isinstance(shortcut, str) or not shortcut.strip():
        return ""

    parts = [p.strip() for p in shortcut.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        return ""

    mods = []
    key_token = ""
    mod_aliases = {
        "ctrl": "Ctrl",
        "control": "Ctrl",
        "alt": "Alt",
        "shift": "Shift",
        "win": "Win",
        "meta": "Win",
        "cmd": "Win",
    }
    mod_order = ["Ctrl", "Alt", "Shift", "Win"]

    for token in parts:
        lower = token.lower()
        if lower in mod_aliases:
            canonical_mod = mod_aliases[lower]
            if canonical_mod not in mods:
                mods.append(canonical_mod)
        else:
            if key_token:
                # Không hỗ trợ nhiều hơn 1 phím chính trong 1 tổ hợp
                return ""
            key_token = token.upper() if len(token) == 1 else token.capitalize()

    if not mods or not key_token:
        return ""

    # Yêu cầu ít nhất Ctrl, Alt hoặc Win để không chặn chữ hoa thông thường (Shift+chữ)
    if mods == ["Shift"] and len(key_token) == 1 and key_token.isalnum():
        return ""

    ordered_mods = [m for m in mod_order if m in mods]
    return "+".join(ordered_mods + [key_token])


def validate_hotkeys(toggle_hotkey: str, quit_hotkey: str) -> Tuple[bool, str]:
    """Kiểm tra tính hợp lệ và xung đột giữa 2 phím tắt cũng như phím tắt hệ thống."""
    norm_toggle = normalize_hotkey(toggle_hotkey)
    norm_quit = normalize_hotkey(quit_hotkey)

    if not norm_toggle:
        return False, "Phím tắt Bật/Tắt không hợp lệ (cần tổ hợp với Ctrl, Alt hoặc Win, ví dụ Ctrl+Shift+V)."
    if not norm_quit:
        return False, "Phím tắt Thoát không hợp lệ (cần tổ hợp với Ctrl, Alt hoặc Win, ví dụ Ctrl+Shift+Q)."
    if norm_toggle == norm_quit:
        return False, f"Xung đột phím tắt: Cả hai chức năng đang dùng chung '{norm_toggle}'."
    if norm_toggle in RESERVED_SHORTCUTS:
        return False, f"Tổ hợp '{norm_toggle}' trùng với phím tắt chuẩn của Windows/ứng dụng."
    if norm_quit in RESERVED_SHORTCUTS:
        return False, f"Tổ hợp '{norm_quit}' trùng với phím tắt chuẩn của Windows/ứng dụng."

    return True, ""


@dataclass
class AppConfig:
    # Trạng thái bộ gõ mặc định
    ime_enabled: bool = True
    input_mode: str = "Telex"

    # Cài đặt chung (chế độ Khởi động cùng Windows luôn bật mặc định)
    start_with_windows: bool = True
    start_minimized: bool = False
    minimize_to_tray_on_close: bool = True
    auto_save: bool = True

    # Phím tắt (giữ đúng mặc định bản gốc)
    toggle_hotkey: str = "Ctrl+Shift+V"
    quit_hotkey: str = "Ctrl+Shift+Q"

    # Giao diện ('light' | 'dark' | 'system')
    theme: str = "light"

    # Thông báo
    notify_on_toggle: bool = True
    show_tray_status: bool = True
    notify_on_minimize: bool = True

    def sanitized(self) -> Tuple["AppConfig", Optional[str]]:
        """Đảm bảo mọi trường dữ liệu nằm trong miền hợp lệ, trả về bản sạch + cảnh báo nếu có."""
        defaults = AppConfig()
        warning_msgs = []

        theme = self.theme if self.theme in VALID_THEMES else defaults.theme
        if theme != self.theme:
            warning_msgs.append(f"Giá trị theme '{self.theme}' không hợp lệ, khôi phục '{theme}'.")

        norm_toggle = normalize_hotkey(self.toggle_hotkey) or defaults.toggle_hotkey
        norm_quit = normalize_hotkey(self.quit_hotkey) or defaults.quit_hotkey
        ok, err = validate_hotkeys(norm_toggle, norm_quit)
        if not ok:
            warning_msgs.append(f"{err} Khôi phục phím tắt mặc định.")
            norm_toggle = defaults.toggle_hotkey
            norm_quit = defaults.quit_hotkey

        cleaned = AppConfig(
            ime_enabled=bool(self.ime_enabled),
            input_mode="Telex",
            start_with_windows=bool(self.start_with_windows),
            start_minimized=bool(self.start_minimized),
            minimize_to_tray_on_close=bool(self.minimize_to_tray_on_close),
            auto_save=bool(self.auto_save),
            toggle_hotkey=norm_toggle,
            quit_hotkey=norm_quit,
            theme=theme,
            notify_on_toggle=bool(self.notify_on_toggle),
            show_tray_status=bool(self.show_tray_status),
            notify_on_minimize=bool(self.notify_on_minimize),
        )
        return cleaned, ("; ".join(warning_msgs) if warning_msgs else None)


class ConfigService:
    """Đọc/ghi an toàn cấu hình ứng dụng từ file settings.json."""

    CONFIG_FILENAME = "settings.json"

    def __init__(
        self,
        config_dir: Optional[Path] = None,
        logging_service: Optional[LoggingService] = None,
    ):
        self.config_dir = (
            Path(config_dir)
            if config_dir is not None
            else (get_default_app_data_dir() / "config")
        )
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.config_dir / self.CONFIG_FILENAME
        self._log = logging_service
        self._config: AppConfig = AppConfig()

    @property
    def config(self) -> AppConfig:
        return replace(self._config)

    def load(self) -> AppConfig:
        """Đọc cấu hình từ đĩa; nếu file không tồn tại tạo mặc định, nếu lỗi JSON khôi phục mặc định."""
        if not self.config_file.exists():
            self._config = AppConfig()
            self.save(self._config)
            if self._log:
                self._log.info("Khởi tạo file cấu hình mặc định lần đầu.")
            return self.config

        try:
            raw_text = self.config_file.read_text(encoding="utf-8")
            data: Dict[str, Any] = json.loads(raw_text)
            if not isinstance(data, dict):
                raise ValueError("Nội dung cấu hình gốc không phải JSON object.")

            allowed_keys = set(AppConfig.__dataclass_fields__.keys())
            filtered = {k: v for k, v in data.items() if k in allowed_keys}
            loaded = AppConfig(**filtered)
            cleaned, warn = loaded.sanitized()
            self._config = cleaned
            if warn:
                if self._log:
                    self._log.record_config_error(warn)
                self.save(self._config)
            return self.config
        except Exception as exc:
            if self._log:
                self._log.record_config_error(
                    f"File cấu hình bị hỏng ({exc}); đã sao lưu bản lỗi và khôi phục mặc định."
                )
            self._backup_corrupted_file()
            self._config = AppConfig()
            self.save(self._config)
            return self.config

    def save(self, new_config: AppConfig) -> Tuple[bool, str]:
        """Kiểm tra tính hợp lệ và ghi nguyên tử (atomic write) cấu hình xuống đĩa."""
        ok, err = validate_hotkeys(new_config.toggle_hotkey, new_config.quit_hotkey)
        if not ok:
            if self._log:
                self._log.record_config_error(err)
            return False, err

        cleaned, _ = new_config.sanitized()
        tmp_file = self.config_dir / f"{self.CONFIG_FILENAME}.tmp"
        try:
            payload = json.dumps(asdict(cleaned), ensure_ascii=False, indent=2)
            tmp_file.write_text(payload, encoding="utf-8")
            tmp_file.replace(self.config_file)
            self._config = cleaned
            return True, ""
        except OSError as exc:
            msg = f"Không thể lưu file cấu hình: {exc}"
            if self._log:
                self._log.record_config_error(msg)
            return False, msg

    def reset_to_defaults(self) -> AppConfig:
        defaults = AppConfig()
        self.save(defaults)
        if self._log:
            self._log.info("Đã khôi phục toàn bộ cài đặt về mặc định.")
        return self.config

    def _backup_corrupted_file(self) -> None:
        try:
            if self.config_file.exists():
                backup = self.config_dir / f"{self.CONFIG_FILENAME}.corrupt.bak"
                shutil.copy2(self.config_file, backup)
        except OSError:
            pass
