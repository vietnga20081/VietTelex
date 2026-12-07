# -*- coding: utf-8 -*-
"""
Bộ khởi tạo biểu tượng vector sắc nét (HiDPI-ready) bằng QPainter.
Đảm bảo đồng nhất phong cách tối giản Windows 11 và không bao giờ lỗi thiếu tài nguyên khi đóng gói EXE.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap


def create_app_logo_pixmap(size: int = 40, active: bool = True) -> QPixmap:
    """Vẽ logo VietTelex: nền xanh #2563EB (hoặc xám khi tắt), chữ V kèm dấu sắc tiếng Việt."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    bg_color = QColor("#2563EB") if active else QColor("#64748B")
    rect = QRectF(2, 2, size - 4, size - 4)
    radius = size * 0.24
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg_color)
    painter.drawRoundedRect(rect, radius, radius)

    # Vẽ chữ V sắc nét ở tâm
    pen = QPen(QColor("#FFFFFF"))
    pen.setWidthF(max(2.2, size * 0.085))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    path = QPainterPath()
    path.moveTo(size * 0.30, size * 0.36)
    path.lineTo(size * 0.50, size * 0.72)
    path.lineTo(size * 0.70, size * 0.36)
    painter.drawPath(path)

    # Dấu sắc tiếng Việt phía trên bên phải
    accent_pen = QPen(QColor("#93C5FD") if active else QColor("#CBD5E1"))
    accent_pen.setWidthF(max(2.0, size * 0.075))
    accent_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(accent_pen)
    painter.drawLine(
        QPointF(size * 0.51, size * 0.26),
        QPointF(size * 0.63, size * 0.17),
    )

    painter.end()
    return pixmap


def create_app_icon(active: bool = True) -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        icon.addPixmap(create_app_logo_pixmap(sz, active=active))
    return icon


def create_nav_icon(kind: str, color_hex: str = "#64748B", size: int = 20) -> QIcon:
    """Vẽ icon đồng nhất cho thanh điều hướng: 'dashboard', 'settings', 'diagnostics'."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color_hex))
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "dashboard":
        # Lưới 2x2 chuẩn Fluent Dashboard
        gap = 2.5
        half = (size - 6 - gap) / 2
        painter.drawRoundedRect(QRectF(3, 3, half, half), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(3 + half + gap, 3, half, half), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(3, 3 + half + gap, half, half), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(3 + half + gap, 3 + half + gap, half, half), 2.0, 2.0)
    elif kind == "settings":
        # Thanh trượt tùy chỉnh (Sliders) hiện đại, gọn gàng
        painter.drawLine(QPointF(3, 6), QPointF(size - 3, 6))
        painter.drawLine(QPointF(3, size / 2), QPointF(size - 3, size / 2))
        painter.drawLine(QPointF(3, size - 6), QPointF(size - 3, size - 6))
        painter.setBrush(QColor(color_hex))
        painter.drawEllipse(QPointF(7, 6), 2.1, 2.1)
        painter.drawEllipse(QPointF(size - 7, size / 2), 2.1, 2.1)
        painter.drawEllipse(QPointF(9, size - 6), 2.1, 2.1)
    elif kind == "diagnostics":
        # Biểu đồ nhịp xung (Pulse / Activity) chẩn đoán hệ thống
        path = QPainterPath()
        mid = size / 2
        path.moveTo(2.5, mid)
        path.lineTo(6.5, mid)
        path.lineTo(8.8, 4.0)
        path.lineTo(11.5, size - 4.0)
        path.lineTo(13.8, mid)
        path.lineTo(size - 2.5, mid)
        painter.drawPath(path)
    elif kind == "smart_text":
        # Tia chớp / Gõ tắt thông minh
        path = QPainterPath()
        path.moveTo(11.5, 2.5)
        path.lineTo(5.0, 11.0)
        path.lineTo(10.0, 11.0)
        path.lineTo(8.5, size - 2.5)
        path.lineTo(15.0, 9.0)
        path.lineTo(10.0, 9.0)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "clipboard":
        # Bảng kẹp giấy Clipboard
        painter.drawRoundedRect(QRectF(4.5, 4.5, size - 9.0, size - 7.0), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(7.5, 2.5, size - 15.0, 3.2), 1.2, 1.2)
        painter.drawLine(QPointF(7.0, 9.5), QPointF(size - 7.0, 9.5))
        painter.drawLine(QPointF(7.0, 13.0), QPointF(size - 8.5, 13.0))
    elif kind == "profiles":
        # Cửa sổ ứng dụng phân lớp (App Profiles)
        painter.drawRoundedRect(QRectF(3.0, 4.0, size - 6.0, size - 8.0), 2.2, 2.2)
        painter.drawLine(QPointF(3.0, 8.0), QPointF(size - 3.0, 8.0))
        painter.drawEllipse(QPointF(6.0, 6.0), 0.7, 0.7)
        painter.drawEllipse(QPointF(9.0, 6.0), 0.7, 0.7)
    elif kind == "assistant":
        # Cây bút / Trợ lý biên tập văn bản
        path = QPainterPath()
        path.moveTo(4.0, size - 4.0)
        path.lineTo(7.5, size - 4.8)
        path.lineTo(15.5, 6.8)
        path.lineTo(13.2, 4.5)
        path.lineTo(5.2, 12.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "analytics":
        # Biểu đồ cột thống kê năng suất
        painter.drawLine(QPointF(3.5, size - 3.5), QPointF(size - 3.5, size - 3.5))
        painter.drawRoundedRect(QRectF(5.0, 10.5, 2.5, size - 14.0), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(9.0, 6.5, 2.5, size - 10.0), 0.8, 0.8)
        painter.drawRoundedRect(QRectF(13.0, 4.0, 2.5, size - 7.5), 0.8, 0.8)
    elif kind == "minimize":
        painter.drawLine(QPointF(4, size / 2), QPointF(size - 4, size / 2))
    elif kind == "close":
        painter.drawLine(QPointF(5, 5), QPointF(size - 5, size - 5))
        painter.drawLine(QPointF(size - 5, 5), QPointF(5, size - 5))

    painter.end()
    return QIcon(pixmap)


def create_keycap_badge(text: str, bg_hex: str = "#EFF6FF", fg_hex: str = "#2563EB") -> QPixmap:
    pixmap = QPixmap(64, 28)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(bg_hex))
    painter.drawRoundedRect(QRectF(1, 1, 62, 26), 6, 6)
    painter.setPen(QColor(fg_hex))
    font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.drawText(QRectF(1, 1, 62, 26), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap
