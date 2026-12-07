# -*- coding: utf-8 -*-
"""
VietTelex Command Palette (Mốc 6 - Module E):
- Bảng lệnh nổi mở nhanh bằng `Ctrl + Shift + Space`, điều hướng hoàn toàn bằng bàn phím.
- Hỗ trợ tìm kiếm cả tiếng Việt có dấu và không dấu.
- Hiển thị biểu tượng, tiêu đề, mô tả, phím tắt và ưu tiên danh sách thao tác gần đây.
- Khi người dùng hủy bằng `Esc`, tự động trả focus về cửa sổ làm việc trước đó.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, List, Optional

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from services.text_processing_service import TextProcessingService
from ui.icon_factory import create_nav_icon


@dataclass
class PaletteCommand:
    id: str
    title: str
    description: str
    icon_kind: str
    handler: Callable[[], None]
    shortcut_hint: str = ""
    restores_external_focus: bool = False


class CommandRegistry:
    """Đăng ký, tìm kiếm thông minh (có dấu / không dấu) và lưu lịch sử lệnh gần đây."""

    def __init__(self, max_recent: int = 8):
        self._static_commands: Dict[str, PaletteCommand] = {}
        self._dynamic_providers: List[Callable[[], List[PaletteCommand]]] = []
        self._recent_ids: Deque[str] = deque(maxlen=max_recent)

    def register(self, command: PaletteCommand) -> None:
        self._static_commands[command.id] = command

    def add_dynamic_provider(self, provider: Callable[[], List[PaletteCommand]]) -> None:
        self._dynamic_providers.append(provider)

    @property
    def recent_ids(self) -> List[str]:
        return list(self._recent_ids)

    def all_commands(self) -> List[PaletteCommand]:
        combined: Dict[str, PaletteCommand] = dict(self._static_commands)
        for prov in self._dynamic_providers:
            try:
                for cmd in prov():
                    combined[cmd.id] = cmd
            except Exception:
                continue
        return list(combined.values())

    def search(self, query: str = "") -> List[PaletteCommand]:
        all_cmds = self.all_commands()
        by_id = {c.id: c for c in all_cmds}
        q = (query or "").strip().lower()
        q_ascii = TextProcessingService.remove_vietnamese_diacritics(q)

        if not q:
            recent_cmds = [by_id[cid] for cid in self._recent_ids if cid in by_id]
            recent_set = {c.id for c in recent_cmds}
            rest = [c for c in all_cmds if c.id not in recent_set]
            return recent_cmds + rest

        scored: List[tuple[int, PaletteCommand]] = []
        for cmd in all_cmds:
            title_l = cmd.title.lower()
            desc_l = cmd.description.lower()
            title_asc = TextProcessingService.remove_vietnamese_diacritics(title_l)
            desc_asc = TextProcessingService.remove_vietnamese_diacritics(desc_l)

            if q in title_l or (q_ascii and q_ascii in title_asc):
                rank = 0 if (title_l.startswith(q) or (q_ascii and title_asc.startswith(q_ascii))) else 1
                scored.append((rank, cmd))
            elif q in desc_l or (q_ascii and q_ascii in desc_asc):
                scored.append((2, cmd))

        scored.sort(key=lambda pair: (pair[0], pair[1].title.lower()))
        return [cmd for _r, cmd in scored]

    def execute(self, command_id: str) -> Optional[PaletteCommand]:
        for cmd in self.all_commands():
            if cmd.id == command_id:
                if command_id in self._recent_ids:
                    self._recent_ids.remove(command_id)
                self._recent_ids.appendleft(command_id)
                cmd.handler()
                return cmd
        return None


class CommandPaletteDialog(QDialog):
    """Bảng lệnh nổi phong cách Spotlight / Windows 11 Command Bar."""

    def __init__(
        self,
        registry: CommandRegistry,
        on_restore_external_focus: Optional[Callable[[int], None]] = None,
        is_dark_provider: Optional[Callable[[], bool]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.registry = registry
        self._on_restore_focus = on_restore_external_focus
        self._is_dark_fn = is_dark_provider or (lambda: False)
        self._target_hwnd: int = 0
        self._current_results: List[PaletteCommand] = []

        self.setWindowTitle("VietTelex Command Palette")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setFixedSize(500, 350)

        self._build_ui()
        self.search_input.installEventFilter(self)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.shell = QFrame(self)
        self.shell.setObjectName("WindowShell")
        lay = QVBoxLayout(self.shell)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Nhập tên lệnh hoặc mẫu văn bản (↑↓ chọn, Enter chạy, Esc đóng)...")
        self.search_input.textChanged.connect(self.refresh_results)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(18, 18))
        self.list_widget.itemActivated.connect(lambda _it: self.execute_selected())
        self.list_widget.itemDoubleClicked.connect(lambda _it: self.execute_selected())

        footer = QHBoxLayout()
        hint_lbl = QLabel("↑↓ Di chuyển   ·   Enter Thực thi   ·   Esc Đóng & trả focus")
        hint_lbl.setProperty("muted", True)
        footer.addWidget(hint_lbl)
        footer.addStretch(1)

        lay.addWidget(self.search_input)
        lay.addWidget(self.list_widget, 1)
        lay.addLayout(footer)
        outer.addWidget(self.shell)

    def open_palette(self, external_hwnd: int = 0) -> None:
        self._target_hwnd = int(external_hwnd or 0)
        self.search_input.clear()
        self.refresh_results("")
        self._position_top_center()
        self.show()
        self.raise_()
        self.activateWindow()
        self.search_input.setFocus()

    def _position_top_center(self) -> None:
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.center().x() - self.width() // 2
            y = avail.top() + max(60, avail.height() // 6)
            self.move(x, y)

    def refresh_results(self, query: str = "") -> None:
        self._current_results = self.registry.search(query)
        recent_set = set(self.registry.recent_ids) if not query.strip() else set()
        icon_col = "#93C5FD" if self._is_dark_fn() else "#2563EB"

        self.list_widget.clear()
        for cmd in self._current_results:
            recent_tag = " [Gần đây]" if cmd.id in recent_set else ""
            hk_tag = f"   ({cmd.shortcut_hint})" if cmd.shortcut_hint else ""
            display_text = f"{cmd.title}{recent_tag}{hk_tag}\n   {cmd.description}"
            item = QListWidgetItem(create_nav_icon(cmd.icon_kind, icon_col, size=18), display_text)
            item.setData(Qt.ItemDataRole.UserRole, cmd.id)
            self.list_widget.addItem(item)

        if self._current_results:
            self.list_widget.setCurrentRow(0)

    def execute_selected(self) -> bool:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._current_results):
            return False
        cmd = self._current_results[row]
        self.hide()
        if cmd.restores_external_focus and self._on_restore_focus is not None and self._target_hwnd:
            self._on_restore_focus(self._target_hwnd)
        self.registry.execute(cmd.id)
        return True

    def cancel_palette(self) -> None:
        self.hide()
        if self._on_restore_focus is not None and self._target_hwnd:
            self._on_restore_focus(self._target_hwnd)

    def eventFilter(self, watched, event: QEvent) -> bool:
        if watched is self.search_input and event.type() == QEvent.Type.KeyPress:
            key_ev: QKeyEvent = event  # type: ignore[assignment]
            key = key_ev.key()
            if key == Qt.Key.Key_Down:
                cnt = self.list_widget.count()
                if cnt > 0:
                    self.list_widget.setCurrentRow((self.list_widget.currentRow() + 1) % cnt)
                return True
            if key == Qt.Key.Key_Up:
                cnt = self.list_widget.count()
                if cnt > 0:
                    self.list_widget.setCurrentRow((self.list_widget.currentRow() - 1) % cnt)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.execute_selected()
                return True
            if key == Qt.Key.Key_Escape:
                self.cancel_palette()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_palette()
            event.accept()
            return
        super().keyPressEvent(event)
