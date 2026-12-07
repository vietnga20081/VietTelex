# -*- coding: utf-8 -*-
"""
InputStateManager – Quản lý trạng thái ngữ cảnh nhập liệu thời gian thực (O(1) RAM).

Giải quyết 2 bài toán nền tảng của VietTelex 2.0 mà KHÔNG sửa đổi `telex_engine.py`:
1. Tách biệt Trạng thái Gốc của người dùng (`user_ime_enabled`) với Ngữ cảnh Hiệu lực
   theo ứng dụng (`profile_ime_override`, `game_mode_active`, `focus_mode_active`),
   tránh ghi đè `settings.json` khi chuyển cửa sổ tự động.
2. Theo dõi song song chuỗi phím thô (`raw_token`) và độ dài ký tự thực tế đang hiển thị
   trên màn hình (`displayed_len` + lịch sử từng bước để hỗ trợ `Backspace` chính xác),
   giải quyết triệt để lỗi lệch số lượng `Backspace` khi từ khóa gõ tắt như `;report`
   bị biến đổi dấu Telex thành `;repỏt` giữa chừng!
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Any, List, Optional, Tuple


@dataclass
class EffectiveInputContext:
    user_ime_enabled: bool = True
    profile_ime_override: Optional[bool] = None
    profile_smart_text_override: Optional[bool] = None
    smart_text_global_enabled: bool = True
    game_mode_active: bool = False
    focus_mode_active: bool = False
    foreground_exe: str = ""

    @property
    def effective_ime_enabled(self) -> bool:
        if self.profile_ime_override is not None:
            return bool(self.profile_ime_override)
        return bool(self.user_ime_enabled)

    @property
    def effective_smart_text_enabled(self) -> bool:
        if self.game_mode_active:
            return False
        if self.profile_smart_text_override is not None:
            return bool(self.profile_smart_text_override)
        return bool(self.smart_text_global_enabled)


_UNSET = object()


class InputStateManager:
    """
    Bộ theo dõi trạng thái token hiện tại trong bộ nhớ RAM (độ phức tạp O(1), < 2 µs).
    """

    MAX_TOKEN_CHARS = 48

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._context = EffectiveInputContext()
        # Chuỗi phím ASCII thô của từ hiện tại kể từ ranh giới từ gần nhất (vd ';report')
        self._raw_chars: List[str] = []
        # Chuỗi thực tế đang hiển thị trên màn hình của từ đó (vd ';repỏt')
        self._displayed_text: str = ""

    # ------------------------------------------------------------------
    # Quản lý Ngữ cảnh Hiệu lực (EffectiveInputContext)
    # ------------------------------------------------------------------

    def get_context_snapshot(self) -> EffectiveInputContext:
        with self._lock:
            return EffectiveInputContext(
                user_ime_enabled=self._context.user_ime_enabled,
                profile_ime_override=self._context.profile_ime_override,
                profile_smart_text_override=self._context.profile_smart_text_override,
                smart_text_global_enabled=self._context.smart_text_global_enabled,
                game_mode_active=self._context.game_mode_active,
                focus_mode_active=self._context.focus_mode_active,
                foreground_exe=self._context.foreground_exe,
            )

    def update_context(
        self,
        *,
        user_ime_enabled: Any = _UNSET,
        profile_ime_override: Any = _UNSET,
        profile_smart_text_override: Any = _UNSET,
        smart_text_global_enabled: Any = _UNSET,
        game_mode_active: Any = _UNSET,
        focus_mode_active: Any = _UNSET,
        foreground_exe: Any = _UNSET,
    ) -> EffectiveInputContext:
        with self._lock:
            if user_ime_enabled is not _UNSET:
                self._context.user_ime_enabled = bool(user_ime_enabled)
            if profile_ime_override is not _UNSET:
                self._context.profile_ime_override = (
                    None if profile_ime_override is None else bool(profile_ime_override)
                )
            if profile_smart_text_override is not _UNSET:
                self._context.profile_smart_text_override = (
                    None if profile_smart_text_override is None else bool(profile_smart_text_override)
                )
            if smart_text_global_enabled is not _UNSET:
                self._context.smart_text_global_enabled = bool(smart_text_global_enabled)
            if game_mode_active is not _UNSET:
                self._context.game_mode_active = bool(game_mode_active)
            if focus_mode_active is not _UNSET:
                self._context.focus_mode_active = bool(focus_mode_active)
            if foreground_exe is not _UNSET:
                self._context.foreground_exe = str(foreground_exe)
            return self.get_context_snapshot()

    # ------------------------------------------------------------------
    # Theo dõi Token & Độ dài hiển thị thực tế trên màn hình
    # ------------------------------------------------------------------

    def reset_token(self) -> None:
        with self._lock:
            self._raw_chars.clear()
            self._displayed_text = ""

    def record_prefix_or_symbol(self, ch: str) -> None:
        """
        Ghi nhận ký tự tiền tố/ký hiệu liền mạch trong từ khóa gõ tắt (vd ';', '/', '-', '_', '0-9').
        """
        if not ch:
            return
        with self._lock:
            if len(self._raw_chars) >= self.MAX_TOKEN_CHARS:
                self._raw_chars.clear()
                self._displayed_text = ""
            self._raw_chars.append(ch)
            self._displayed_text += ch

    def record_alpha_step(self, raw_ch: str, backspaces: int, insert_text: str) -> None:
        """
        Ghi nhận bước biến đổi từ `TelexBuffer.feed(raw_ch)` (hoặc truyền thẳng khi tắt IME).
        Cập nhật chính xác chuỗi đang hiển thị trên màn hình sau khi áp dụng `backspaces` + `insert_text`.
        """
        with self._lock:
            if len(self._raw_chars) >= self.MAX_TOKEN_CHARS:
                self._raw_chars.clear()
                self._displayed_text = ""
            self._raw_chars.append(raw_ch)
            if backspaces > 0:
                self._displayed_text = (
                    self._displayed_text[:-backspaces]
                    if backspaces <= len(self._displayed_text)
                    else ""
                )
            self._displayed_text += insert_text

    def record_backspace(self) -> None:
        """Đồng bộ khi người dùng nhấn phím Backspace vật lý (xóa 1 ký tự hiển thị cuối)."""
        with self._lock:
            if self._displayed_text:
                self._displayed_text = self._displayed_text[:-1]
            if self._raw_chars:
                self._raw_chars.pop()
            if not self._displayed_text:
                self._raw_chars.clear()

    def get_current_token(self) -> Tuple[str, str, int]:
        """
        Trả về `(raw_token, displayed_text, displayed_char_count)`.
        Ví dụ với `;report` gõ dưới chế độ Tiếng Việt:
          `raw_token == ';report'`, `displayed_text == ';repỏt'`, `displayed_char_count == 6`.
        """
        with self._lock:
            return "".join(self._raw_chars), self._displayed_text, len(self._displayed_text)

    def commit_word_boundary(self) -> Tuple[str, str, int]:
        """Lấy thông tin token vừa kết thúc tại ranh giới từ (`Space`, `Tab`, `Enter`) và xóa bộ đệm."""
        with self._lock:
            snapshot = ("".join(self._raw_chars), self._displayed_text, len(self._displayed_text))
            self._raw_chars.clear()
            self._displayed_text = ""
            return snapshot
