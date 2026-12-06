# -*- coding: utf-8 -*-
"""
telex_ime.py
Bộ gõ tiếng Việt kiểu Telex chạy nền trên Windows.

CÁCH HOẠT ĐỘNG:
  Chương trình hook bàn phím ở chế độ "suppress" (chặn hẳn phím gốc, hệ
  thống không nhận được phím thật mà người dùng vừa nhấn). Sau đó, dựa
  trên TelexBuffer (telex_engine.py), chương trình tự quyết định cần gửi
  ra (giả lập) những phím / chuỗi ký tự nào:
    - Nếu phím gõ vào không làm thay đổi gì so với hiển thị thô (vd gõ
      phụ âm bình thường) -> gửi lại đúng ký tự đó.
    - Nếu phím gõ vào kích hoạt biến đổi Telex (vd "as" -> "á") -> gửi
      Backspace để xoá phần cũ rồi gõ lại chuỗi Unicode mới.
  Cách này mượt hơn nhiều so với việc để phím gốc hiện ra rồi mới xoá đi,
  vì người dùng không bao giờ nhìn thấy ký tự "sai" thoáng qua.

YÊU CẦU:
  - Windows 10/11
  - pip install pynput

CHẠY:
  python telex_ime.py

PHÍM TẮT:
  Ctrl+Shift+V : Bật / Tắt bộ gõ tiếng Việt
  Ctrl+Shift+Q : Thoát chương trình

LƯU Ý:
  - Nên chạy với quyền Administrator nếu một số ứng dụng (chạy quyền cao
    hơn) không nhận được phím giả lập từ chương trình.
  - Đây là bộ gõ ở mức ứng dụng (user-mode hook qua Win32 API), không
    phải driver bàn phím tầng thấp như Unikey, nên có thể không hoạt
    động trong một số ứng dụng đặc thù (game dùng DirectInput, RDP, ...).
"""

import sys
import threading

try:
    from pynput import keyboard
    from pynput.keyboard import Controller, Key, KeyCode
except ImportError:
    print("Thiếu thư viện pynput. Cài đặt bằng lệnh:\n    pip install pynput")
    sys.exit(1)

from telex_engine import TelexBuffer


# ---------------------------------------------------------------------------
# Cấu hình phím tắt
# ---------------------------------------------------------------------------

TOGGLE_CHAR = 'v'
QUIT_CHAR = 'q'

BOUNDARY_KEYS = {
    Key.space, Key.enter, Key.tab, Key.esc,
    Key.up, Key.down, Key.left, Key.right,
    Key.home, Key.end, Key.page_up, Key.page_down,
    Key.delete,
}

# Các phím "modifier" không nên reset buffer hoặc bị chặn (để Ctrl+C,
# Alt+Tab, v.v. trong các ứng dụng khác vẫn hoạt động bình thường)
MODIFIER_KEYS = {
    Key.ctrl_l, Key.ctrl_r, Key.alt_l, Key.alt_r,
    Key.shift, Key.shift_r, Key.cmd, Key.cmd_r,
    Key.caps_lock,
}


class TelexIME:
    def __init__(self):
        self.controller = Controller()
        self.buffer = TelexBuffer()
        self.enabled = True
        self.pressed_modifiers = set()
        self._lock = threading.Lock()
        self._listener = None

    # -----------------------------------------------------------------
    # Gửi phím giả lập (chương trình tự gõ ra)
    # -----------------------------------------------------------------

    def _send_backspaces(self, n: int):
        for _ in range(n):
            self.controller.press(Key.backspace)
            self.controller.release(Key.backspace)

    def _send_text(self, text: str):
        if text:
            self.controller.type(text)

    # -----------------------------------------------------------------
    # Xử lý phím nhấn - trả về True để CHO phím đi tiếp (không chặn),
    # trả về False để CHẶN phím gốc (không cho hệ thống nhận được).
    # -----------------------------------------------------------------

    def on_press(self, key):
        # --- Theo dõi modifier đang giữ, để nhận diện tổ hợp phím tắt ---
        if key in MODIFIER_KEYS:
            self.pressed_modifiers.add(self._normalize_modifier(key))
            return True  # không chặn modifier

        ctrl_held = ('ctrl' in self.pressed_modifiers)
        shift_held = ('shift' in self.pressed_modifiers)

        # --- Hotkey: Ctrl+Shift+V (bật/tắt), Ctrl+Shift+Q (thoát) ---
        if ctrl_held and shift_held and isinstance(key, KeyCode) and key.char:
            c = key.char.lower()
            if c == TOGGLE_CHAR:
                self.enabled = not self.enabled
                self.buffer.reset()
                print(f"[Telex IME] {'BẬT' if self.enabled else 'TẮT'} bộ gõ tiếng Việt.")
                return True
            if c == QUIT_CHAR:
                print("[Telex IME] Thoát chương trình...")
                if self._listener:
                    self._listener.stop()
                return True

        if not self.enabled:
            return True  # bộ gõ đang tắt -> để phím đi qua bình thường

        # Bỏ qua khi đang giữ Ctrl/Alt/Win (vd Ctrl+C, Ctrl+V, Alt+Tab...)
        # để không can thiệp vào các phím tắt hệ thống / ứng dụng khác.
        if ctrl_held or ('alt' in self.pressed_modifiers) or ('cmd' in self.pressed_modifiers):
            self.buffer.reset()
            return True

        with self._lock:
            return self._handle_key(key)

    def on_release(self, key):
        if key in MODIFIER_KEYS:
            self.pressed_modifiers.discard(self._normalize_modifier(key))

    @staticmethod
    def _normalize_modifier(key):
        if key in (Key.ctrl_l, Key.ctrl_r):
            return 'ctrl'
        if key in (Key.alt_l, Key.alt_r):
            return 'alt'
        if key in (Key.shift, Key.shift_r):
            return 'shift'
        if key in (Key.cmd, Key.cmd_r):
            return 'cmd'
        return 'other'

    def _handle_key(self, key) -> bool:
        """Trả về True để cho phím gốc đi qua, False để chặn (đã tự xử lý)."""

        # --- Ký tự thường (chữ cái, số, dấu câu) ---
        if isinstance(key, KeyCode) and key.char is not None:
            ch = key.char
            # chỉ xử lý Telex cho chữ cái latin a-z/A-Z; các ký tự khác
            # (số, dấu câu, ký tự unicode khác) coi như ranh giới từ
            if not ch.isascii() or not ch.isalpha():
                self.buffer.reset()
                return True  # cho đi qua bình thường

            backspaces, insert_text, is_boundary = self.buffer.feed(ch)

            if backspaces == 0 and insert_text == ch:
                # Không có biến đổi gì -> cho ký tự gốc đi qua bình thường
                # (không cần can thiệp, nhanh hơn).
                return True

            # Có biến đổi: CHẶN phím gốc, tự xoá + gõ lại.
            if backspaces > 0:
                self._send_backspaces(backspaces)
            self._send_text(insert_text)
            return False

        # --- Backspace: đồng bộ lại buffer, vẫn cho phím gốc đi qua ---
        if key == Key.backspace:
            self.buffer.backspace()
            return True

        # --- Các phím ranh giới từ (space, enter, mũi tên...) ---
        if key in BOUNDARY_KEYS:
            self.buffer.reset()
            return True

        # Phím khác (F1-F12, ...) không ảnh hưởng buffer
        return True

    # -----------------------------------------------------------------
    # Vòng lặp chính
    # -----------------------------------------------------------------

    def run(self):
        print("=" * 60)
        print(" Bộ gõ Tiếng Việt Telex - chạy nền (Windows)")
        print("=" * 60)
        print(" Bật/Tắt bộ gõ      : Ctrl+Shift+V")
        print(" Thoát chương trình : Ctrl+Shift+Q  (hoặc Ctrl+C ở cửa sổ này)")
        print(" Trạng thái hiện tại: BẬT")
        print("=" * 60)

        def _on_press(key):
            try:
                return self.on_press(key)
            except Exception as e:
                # Không để lỗi xử lý 1 phím làm crash toàn bộ listener
                print(f"[Telex IME] Lỗi xử lý phím: {e}")
                return True

        self._listener = keyboard.Listener(
            on_press=_on_press,
            on_release=self.on_release,
            suppress=True,  # CHẶN phím gốc -> chương trình tự quyết định gửi gì
        )
        with self._listener as listener:
            listener.join()


def main():
    ime = TelexIME()
    try:
        ime.run()
    except KeyboardInterrupt:
        print("\n[Telex IME] Đã dừng (Ctrl+C).")


if __name__ == "__main__":
    main()