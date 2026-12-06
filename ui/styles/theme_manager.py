# -*- coding: utf-8 -*-
"""
Quản lý Theme (Light Mode, Dark Mode, System Default) cho VietTelex.
Tự động nhận diện giao diện sáng/tối của Windows 10/11 khi ở chế độ 'system'.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

def _resolve_styles_dir() -> Path:
    direct = Path(__file__).resolve().parent
    if direct.exists():
        return direct
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "ui" / "styles"
        if candidate.exists():
            return candidate
    return direct


STYLES_DIR = _resolve_styles_dir()


def detect_system_dark_mode() -> bool:
    """Kiểm tra chế độ màu của Windows 10/11 (HKCU Personalize AppsUseLightTheme) hoặc Qt ColorScheme."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return int(value) == 0
        except OSError:
            pass

    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorScheme"):
        return hints.colorScheme() == Qt.ColorScheme.Dark
    return False


class ThemeManager(QObject):
    """Nạp và áp dụng QSS động cho QApplication mà không cần khởi động lại ứng dụng."""

    effective_theme_changed = Signal(str)  # 'light' hoặc 'dark'

    def __init__(self, app: Optional[QApplication] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._app = app
        self._mode = "light"
        self._effective = "light"

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def effective_theme(self) -> str:
        return self._effective

    @property
    def is_dark(self) -> bool:
        return self._effective == "dark"

    def apply_theme(self, mode: str) -> str:
        """
        Áp dụng 'light', 'dark' hoặc 'system'.
        Trả về theme thực tế đã áp dụng ('light' hoặc 'dark').
        """
        mode = mode if mode in ("light", "dark", "system") else "light"
        self._mode = mode

        if mode == "system":
            effective = "dark" if detect_system_dark_mode() else "light"
        else:
            effective = mode

        qss_path = STYLES_DIR / f"{effective}.qss"
        stylesheet = qss_path.read_text(encoding="utf-8") if qss_path.exists() else ""

        app = self._app or QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(stylesheet)

        self._effective = effective
        self.effective_theme_changed.emit(effective)
        return effective
