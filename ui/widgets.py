# -*- coding: utf-8 -*-
"""
Các thành phần giao diện tùy chỉnh phong cách Windows 11 Fluent:
- FluentToggleSwitch: Công tắc gạt có hiệu ứng chuyển động mượt (QPropertyAnimation).
- StatusDot: Chấm hiển thị trạng thái trực quan (#16A34A / #64748B / #F59E0B / #DC2626).
- HotkeyCaptureEdit: Ô nhập tổ hợp phím tắt trực tiếp từ bàn phím.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QKeySequence, QMouseEvent, QPainter
from PySide6.QtWidgets import QAbstractButton, QLineEdit, QSizePolicy, QWidget


class FluentToggleSwitch(QAbstractButton):
    """Công tắc gạt mượt phong cách Windows 11."""

    def __init__(
        self,
        checked: bool = False,
        width: int = 46,
        height: int = 24,
        active_color: str = "#2563EB",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._track_w = width
        self._track_h = height
        self._active_color = QColor(active_color)
        self._offset = 1.0 if checked else 0.0

        self.setFixedSize(width, height)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self._anim = QPropertyAnimation(self, b"knobOffset", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate_to_state)

    def get_knob_offset(self) -> float:
        return self._offset

    def set_knob_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    knobOffset = Property(float, get_knob_offset, set_knob_offset)

    def setCheckedSilent(self, checked: bool) -> None:
        """Cập nhật trạng thái từ Controller mà không phát lại tín hiệu toggled vòng lặp."""
        self.blockSignals(True)
        self.setChecked(checked)
        self._offset = 1.0 if checked else 0.0
        self.blockSignals(False)
        self.update()

    def _animate_to_state(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:
        return QSize(self._track_w, self._track_h)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        radius = h / 2.0

        if self.isChecked():
            track_color = self._active_color
            border_color = self._active_color
            knob_color = QColor("#FFFFFF")
        else:
            track_color = QColor("#CBD5E1") if self.palette().window().color().lightness() > 128 else QColor("#334155")
            border_color = QColor("#94A3B8") if self.palette().window().color().lightness() > 128 else QColor("#475569")
            knob_color = QColor("#FFFFFF")

        painter.setPen(border_color)
        painter.setBrush(track_color)
        painter.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), radius, radius)

        margin = 3.5
        knob_d = h - 2 * margin
        min_x = margin
        max_x = w - margin - knob_d
        cur_x = min_x + (max_x - min_x) * self._offset

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(knob_color)
        painter.drawEllipse(QRectF(cur_x, margin, knob_d, knob_d))
        painter.end()


class StatusDot(QWidget):
    """Chấm tròn chỉ báo màu sắc trạng thái (Success / Neutral / Warning / Error)."""

    def __init__(self, color_hex: str = "#16A34A", diameter: int = 12, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._color = QColor(color_hex)
        self.setFixedSize(diameter + 6, diameter + 6)
        self._diameter = diameter

    def set_color(self, color_hex: str) -> None:
        self._color = QColor(color_hex)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        # Vòng hào quang mờ nhẹ xung quanh chấm trạng thái
        halo = QColor(self._color)
        halo.setAlpha(45)
        painter.setBrush(halo)
        painter.drawEllipse(QRectF(0, 0, self.width(), self.height()))

        offset = (self.width() - self._diameter) / 2.0
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(offset, offset, self._diameter, self._diameter))
        painter.end()


class HotkeyCaptureEdit(QLineEdit):
    """
    Ô thu tổ hợp phím tắt: người dùng nhấp chuột vào và nhấn tổ hợp phím (vd Ctrl+Shift+V).
    Phát tín hiệu `hotkey_captured(str)` với chuỗi chuẩn hóa.
    """

    hotkey_captured = Signal(str)

    _MODIFIER_KEYS = {
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_Meta,
        Qt.Key.Key_Super_L,
        Qt.Key.Key_Super_R,
    }

    def __init__(self, initial_hotkey: str = "", parent: Optional[QWidget] = None):
        super().__init__(initial_hotkey, parent)
        self.setReadOnly(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._saved_hotkey = initial_hotkey
        self._recording = False

    def set_hotkey(self, value: str) -> None:
        self._saved_hotkey = value
        self._recording = False
        self.setText(value)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        self._recording = True
        self.setText("Nhấn tổ hợp phím...")

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self._recording:
            self._recording = False
            self.setText(self._saved_hotkey)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._recording = False
            self.setText(self._saved_hotkey)
            self.clearFocus()
            event.accept()
            return

        if key in self._MODIFIER_KEYS or key == Qt.Key.Key_unknown:
            event.accept()
            return

        mods = event.modifiers()
        parts = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")

        key_name = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText).strip()
        if not key_name:
            event.accept()
            return

        if len(key_name) == 1:
            key_name = key_name.upper()

        combo = "+".join(parts + [key_name]) if parts else key_name
        self._recording = False
        self._saved_hotkey = combo
        self.setText(combo)
        self.clearFocus()
        self.hotkey_captured.emit(combo)
        event.accept()
