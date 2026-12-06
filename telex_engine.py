# -*- coding: utf-8 -*-
"""
telex_engine.py
Bộ xử lý chuyển đổi kiểu gõ tiếng Việt Telex sang chuỗi Unicode dựng sẵn (NFC).

Hợp đồng API tương thích 100% với `app.py` và `KeyboardService`:
  - `buf = TelexBuffer()`
  - `backspaces, insert_text, is_boundary = buf.feed(ch)`
  - `buf.backspace()`
  - `buf.reset()`

Đặc điểm kỹ thuật:
  - Duy trì chuỗi hiển thị thực tế trên màn hình (`self._word`) làm nguồn chân lý,
    giúp thao tác `backspace()` luôn đồng bộ tuyệt đối với trình soạn thảo đích.
  - Hỗ trợ đầy đủ dấu mũ/móc (`aa -> â`, `aw -> ă`, `ee -> ê`, `oo -> ô`, `ow -> ơ`,
    `uw -> ư`, cụm `uo + w -> ươ`), phụ âm `dd -> đ`, 5 dấu thanh (`s, f, r, x, j`)
    và phím xóa dấu (`z`).
  - Hỗ trợ gõ lặp phím để hoàn tác biến đổi (`ass -> as`, `aaa -> aa`, `ddd -> dd`...)
    để không cản trở việc gõ từ tiếng Anh.
  - Tự động định vị lại dấu thanh chuẩn xác khi người dùng gõ thêm nguyên âm hoặc
    phụ âm cuối (ví dụ: `toas` -> `tóa` + `n` -> `toán`, `thuowng` -> `thương`).
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

# Mã thanh điệu: 0=ngang, 1=sắc(s), 2=huyền(f), 3=hỏi(r), 4=ngã(x), 5=nặng(j)
TONE_KEYS: Dict[str, int] = {
    "s": 1,
    "f": 2,
    "r": 3,
    "x": 4,
    "j": 5,
}

# Bảng nguyên âm tiếng Việt theo gốc + kiểu mũ/móc -> 6 thanh điệu [ngang, sắc, huyền, hỏi, ngã, nặng]
VOWEL_TABLE: Dict[str, Tuple[str, str, str, str, str, str]] = {
    "a": ("a", "á", "à", "ả", "ã", "ạ"),
    "ă": ("ă", "ắ", "ằ", "ẳ", "ẵ", "ặ"),
    "â": ("â", "ấ", "ầ", "ẩ", "ẫ", "ậ"),
    "e": ("e", "é", "è", "ẻ", "ẽ", "ẹ"),
    "ê": ("ê", "ế", "ề", "ể", "ễ", "ệ"),
    "i": ("i", "í", "ì", "ỉ", "ĩ", "ị"),
    "o": ("o", "ó", "ò", "ỏ", "õ", "ọ"),
    "ô": ("ô", "ố", "ồ", "ổ", "ỗ", "ộ"),
    "ơ": ("ơ", "ớ", "ờ", "ở", "ỡ", "ợ"),
    "u": ("u", "ú", "ù", "ủ", "ũ", "ụ"),
    "ư": ("ư", "ứ", "ừ", "ử", "ữ", "ự"),
    "y": ("y", "ý", "ỳ", "ỷ", "ỹ", "ỵ"),
}

# Bảng tra ngược: ký tự chữ thường -> (nguyên_âm_không_dấu, mã_thanh)
CHAR_TO_VOWEL_INFO: Dict[str, Tuple[str, int]] = {}
for _v_base, _forms in VOWEL_TABLE.items():
    for _tone_idx, _ch in enumerate(_forms):
        CHAR_TO_VOWEL_INFO[_ch] = (_v_base, _tone_idx)

MODIFIED_VOWELS = {"ă", "â", "ê", "ô", "ơ", "ư"}

DOUBLE_VOWEL_MAP = {
    "a": "â",
    "e": "ê",
    "o": "ô",
}

HORN_BREVE_MAP = {
    "a": "ă",
    "o": "ơ",
    "u": "ư",
}

UNMOD_MAP = {
    "ă": "a",
    "â": "a",
    "ê": "e",
    "ô": "o",
    "ơ": "o",
    "ư": "u",
}


def _apply_case(char_lower: str, is_upper: bool) -> str:
    return char_lower.upper() if is_upper else char_lower


def _decompose_char(ch: str) -> Tuple[str, int, bool]:
    """
    Tách 1 ký tự thành `(base_shape_lower, tone, is_upper)`.
    Với phụ âm hoặc ký tự thường, `tone = 0`.
    """
    is_upper = ch.isupper()
    cl = ch.lower()
    if cl in CHAR_TO_VOWEL_INFO:
        v_shape, tone = CHAR_TO_VOWEL_INFO[cl]
        return v_shape, tone, is_upper
    return cl, 0, is_upper


def _compose_vowel(v_shape_lower: str, tone: int, is_upper: bool) -> str:
    forms = VOWEL_TABLE.get(v_shape_lower)
    if forms is None:
        return _apply_case(v_shape_lower, is_upper)
    return _apply_case(forms[tone], is_upper)


class TelexBuffer:
    """Bộ đệm xử lý âm tiết tiếng Việt kiểu gõ Telex theo từng từ."""

    def __init__(self) -> None:
        self._word: str = ""
        # Khi người dùng chủ động gõ lặp phím (vd: ass -> as, aaa -> aa, ddd -> dd)
        # khóa loại biến đổi đó trong phạm vi từ hiện tại để gõ tiếng Anh tự nhiên.
        self._disabled_telex: bool = False
        self._last_action: Optional[Tuple[str, str]] = None  # (trigger_key_lower, prev_word)

    @property
    def current_word(self) -> str:
        return self._word

    def reset(self) -> None:
        """Xóa sạch trạng thái bộ đệm khi sang từ mới hoặc đổi ngữ cảnh."""
        self._word = ""
        self._disabled_telex = False
        self._last_action = None

    def backspace(self) -> None:
        """Đồng bộ bộ đệm khi người dùng nhấn phím Backspace vật lý."""
        if self._word:
            self._word = self._word[:-1]
        self._last_action = None
        if not self._word:
            self._disabled_telex = False

    def feed(self, ch: str) -> Tuple[int, str, bool]:
        """
        Nhận 1 ký tự vừa gõ và trả về `(backspaces, insert_text, is_boundary)`.
        - `backspaces`: số ký tự cần xóa ở cuối từ hiện đang hiển thị trên màn hình.
        - `insert_text`: chuỗi Unicode cần chèn thêm sau khi xóa.
        - `is_boundary`: `True` nếu `ch` là ký tự ranh giới từ (không phải chữ cái).
        """
        if not ch:
            return 0, "", False

        if not ch.isalpha():
            self.reset()
            return 0, ch, True

        old_word = self._word
        new_word = self._process_alpha(ch)
        self._word = new_word

        return self._compute_diff(old_word, new_word)

    @staticmethod
    def _compute_diff(old_word: str, new_word: str) -> Tuple[int, str, bool]:
        common = 0
        limit = min(len(old_word), len(new_word))
        while common < limit and old_word[common] == new_word[common]:
            common += 1

        backspaces = len(old_word) - common
        insert_text = new_word[common:]
        return backspaces, insert_text, False

    # ------------------------------------------------------------------
    # Thuật toán xử lý âm tiết & dấu Telex
    # ------------------------------------------------------------------

    def _process_alpha(self, ch: str) -> str:
        cl = ch.lower()
        old_word = self._word

        # 1. Nếu từ hiện tại đã khóa Telex do người dùng vừa hoàn tác phím lặp -> nối thô
        if self._disabled_telex:
            self._last_action = None
            return old_word + ch

        # 2. Kiểm tra hoàn tác phím lặp liền kề (ass -> as, aaa -> aa, aww -> aw, ddd -> dd)
        if self._last_action is not None:
            last_key, word_before_last = self._last_action
            if cl == last_key:
                self._disabled_telex = True
                self._last_action = None
                return word_before_last + ch

        # 3. Xử lý phụ âm đ / Đ khi gõ hai chữ 'd' liên tiếp ở đầu từ ('dd' -> 'đ')
        if cl == "d" and len(old_word) >= 1:
            if len(old_word) == 1 and old_word[0].lower() == "d":
                is_upper = old_word[0].isupper()
                self._last_action = ("d", old_word)
                return ("Đ" if is_upper else "đ")
            # Trường hợp gõ 'd' bổ sung ngay sau 'd' đầu từ khi đã có nguyên âm (vd: 'da' + 'd' giữ 'dad' tiếng Anh)

        # Phân rã từ hiện tại thành danh sách [(shape_lower, is_upper)] và dấu thanh hiện có
        chars_info, existing_tone = self._extract_word_structure(old_word)
        vowel_span = self._find_vowel_span(chars_info)

        # 4. Xử lý phím lặp nguyên âm tạo dấu mũ: aa -> â, ee -> ê, oo -> ô
        if cl in DOUBLE_VOWEL_MAP and vowel_span is not None:
            v_start, v_end = vowel_span
            # Tìm nguyên âm cùng gốc gần nhất trong cụm nguyên âm (ưu tiên ký tự liền kề hoặc trong vần)
            target_idx = self._find_modifiable_double_vowel(chars_info, v_start, v_end, cl)
            if target_idx is not None:
                prev_snapshot = old_word
                hat_shape = DOUBLE_VOWEL_MAP[cl]
                orig_upper = chars_info[target_idx][1]
                chars_info[target_idx] = (hat_shape, orig_upper)
                rebuilt = self._rebuild_with_tone(chars_info, existing_tone)
                self._last_action = (cl, prev_snapshot)
                return rebuilt

        # 5. Xử lý phím 'w' tạo dấu á / dấu móc: aw -> ă, ow -> ơ, uw -> ư, uo+w -> ươ
        if cl == "w" and vowel_span is not None:
            v_start, v_end = vowel_span
            modified = self._apply_w_modification(chars_info, v_start, v_end)
            if modified:
                prev_snapshot = old_word
                rebuilt = self._rebuild_with_tone(chars_info, existing_tone)
                self._last_action = ("w", prev_snapshot)
                return rebuilt

        # 6. Xử lý phím dấu thanh: s, f, r, x, j
        if cl in TONE_KEYS and vowel_span is not None:
            new_tone = TONE_KEYS[cl]
            if existing_tone != new_tone:
                prev_snapshot = old_word
                rebuilt = self._rebuild_with_tone(chars_info, new_tone)
                self._last_action = (cl, prev_snapshot)
                return rebuilt

        # 7. Xử lý phím xóa dấu thanh: z (chỉ kích hoạt khi âm tiết đang có dấu thanh > 0)
        if cl == "z" and vowel_span is not None and existing_tone > 0:
            self._last_action = None
            return self._rebuild_with_tone(chars_info, 0)

        # 8. Ký tự chữ cái bình thường (nguyên âm mới hoặc phụ âm cuối):
        #    Nối thêm ký tự và tự động định vị lại dấu thanh (nếu âm tiết đã có dấu từ trước,
        #    ví dụ 'toas' -> 'tóa', gõ thêm 'n' -> 'toán').
        self._last_action = None
        chars_info.append((cl, ch.isupper()))
        if existing_tone > 0:
            return self._rebuild_with_tone(chars_info, existing_tone)
        return old_word + ch

    @staticmethod
    def _extract_word_structure(word: str) -> Tuple[List[Tuple[str, bool]], int]:
        chars_info: List[Tuple[str, bool]] = []
        tone = 0
        for c in word:
            shape, c_tone, is_upper = _decompose_char(c)
            if c_tone > 0:
                tone = c_tone
            chars_info.append((shape, is_upper))
        return chars_info, tone

    @staticmethod
    def _find_vowel_span(chars_info: List[Tuple[str, bool]]) -> Optional[Tuple[int, int]]:
        """
        Xác định đoạn chỉ số `[start, end)` của cụm nguyên âm chính trong từ,
        có xét quy tắc phụ âm đầu `qu` và `gi`.
        """
        n = len(chars_info)
        start = -1
        for i, (shape, _up) in enumerate(chars_info):
            if shape in VOWEL_TABLE:
                start = i
                break

        if start == -1:
            return None

        end = start
        while end < n and chars_info[end][0] in VOWEL_TABLE:
            end += 1

        # Xử lý cụm đầu 'qu' + nguyên âm -> 'u' thuộc phụ âm đầu 'qu'
        if (
            start == 1
            and chars_info[0][0] == "q"
            and chars_info[1][0] == "u"
            and (end - start) >= 2
        ):
            start = 2

        # Xử lý cụm đầu 'gi' + nguyên âm -> 'i' thuộc phụ âm đầu 'gi'
        elif (
            start == 1
            and chars_info[0][0] == "g"
            and chars_info[1][0] == "i"
            and (end - start) >= 2
        ):
            start = 2

        if start >= end:
            return None
        return start, end

    @staticmethod
    def _find_modifiable_double_vowel(
        chars_info: List[Tuple[str, bool]],
        v_start: int,
        v_end: int,
        cl: str,
    ) -> Optional[int]:
        # Cho phép gõ liền (aa) hoặc sau phụ âm cuối hợp lệ trong cùng âm tiết (vd: 'toan' + 'a' không đổi,
        # nhưng 'tie' + 'e' -> 'tiê' hoặc 'vieet' đã gõ 'ee' trước; hỗ trợ cả kiểu tự do 'viet' + 'e' -> 'viêt'!)
        for idx in range(v_end - 1, v_start - 1, -1):
            if chars_info[idx][0] == cl:
                return idx
        return None

    @staticmethod
    def _apply_w_modification(
        chars_info: List[Tuple[str, bool]],
        v_start: int,
        v_end: int,
    ) -> bool:
        """
        Áp dụng biến đổi phím `w` lên cụm nguyên âm `[v_start, v_end)`.
        Trả về `True` nếu có ít nhất 1 nguyên âm được biến đổi hợp lệ.
        """
        vowels = [chars_info[i][0] for i in range(v_start, v_end)]

        # Cụm đặc biệt 'uo' / 'ưo' / 'uơ' -> 'ươ' (vd: thuowng -> thương, dduwowngf -> đường)
        for offset in range(len(vowels) - 1):
            v1, v2 = vowels[offset], vowels[offset + 1]
            if v1 in ("u", "ư") and v2 in ("o", "ơ") and (v1, v2) != ("ư", "ơ"):
                i1, i2 = v_start + offset, v_start + offset + 1
                chars_info[i1] = ("ư", chars_info[i1][1])
                chars_info[i2] = ("ơ", chars_info[i2][1])
                return True

        # Cụm 'ua' khi có phụ âm cuối hoặc đứng riêng -> 'ưa' (vd: muaw -> mưa)
        if vowels == ["u", "a"]:
            chars_info[v_start] = ("ư", chars_info[v_start][1])
            return True

        # Cụm 'oa' -> 'oă' (vd: hoaw -> hoă, xoawn -> xoăn)
        if len(vowels) >= 2 and vowels[0] == "o" and vowels[1] == "a":
            chars_info[v_start + 1] = ("ă", chars_info[v_start + 1][1])
            return True

        # Nguyên âm đơn hoặc tìm từ cuối cụm nguyên âm về đầu cho 'a' -> 'ă', 'o' -> 'ơ', 'u' -> 'ư'
        for idx in range(v_end - 1, v_start - 1, -1):
            sh = chars_info[idx][0]
            if sh in HORN_BREVE_MAP:
                chars_info[idx] = (HORN_BREVE_MAP[sh], chars_info[idx][1])
                return True

        return False

    @classmethod
    def _choose_tone_position(
        cls,
        chars_info: List[Tuple[str, bool]],
        v_start: int,
        v_end: int,
    ) -> int:
        """Chọn vị trí nguyên âm đặt dấu thanh theo chuẩn chính tả tiếng Việt."""
        count = v_end - v_start
        if count <= 1:
            return v_start

        has_trailing_consonant = v_end < len(chars_info)
        vowels = [chars_info[i][0] for i in range(v_start, v_end)]

        # 1. Nếu có cặp 'ươ' (vd: người, đường, thương, ước) -> dấu luôn đặt trên 'ơ'
        for offset in range(count - 1):
            if vowels[offset] == "ư" and vowels[offset + 1] == "ơ":
                return v_start + offset + 1

        # 2. Nếu có nguyên âm mang dấu phụ (ă, â, ê, ô, ơ, ư) -> ưu tiên đặt lên nguyên âm đó
        for offset, sh in enumerate(vowels):
            if sh in MODIFIED_VOWELS:
                return v_start + offset

        # 3. Ba nguyên âm không dấu phụ (vd: uya, oai, uôi đã xử lý ở trên) -> nguyên âm giữa
        if count >= 3:
            return v_start + 1

        # 4. Hai nguyên âm không dấu phụ:
        #    - Nếu có phụ âm cuối (âm tiết đóng, vd: toán, hoàng) -> đặt ở nguyên âm thứ 2
        if has_trailing_consonant:
            return v_start + 1

        #    - Âm tiết mở (không phụ âm cuối):
        #      Với oa, oe, uy: đặt ở nguyên âm thứ 2 theo quy tắc mới hoặc thứ 1;
        #      với hầu hết nguyên âm đôi mở (ao, ai, au, ay, eo, ia, iu, oi, ua, ui, uu):
        #      đặt ở nguyên âm thứ 1 (chào, mía, lúa, hỏi, gửi...).
        if vowels in (["o", "a"], ["o", "e"], ["u", "y"]):
            return v_start + 1
        return v_start

    @classmethod
    def _rebuild_with_tone(
        cls,
        chars_info: List[Tuple[str, bool]],
        tone: int,
    ) -> str:
        span = cls._find_vowel_span(chars_info)
        tone_idx = -1
        if tone > 0 and span is not None:
            tone_idx = cls._choose_tone_position(chars_info, span[0], span[1])

        out: List[str] = []
        for idx, (shape, is_upper) in enumerate(chars_info):
            if shape in VOWEL_TABLE:
                applied_tone = tone if idx == tone_idx else 0
                out.append(_compose_vowel(shape, applied_tone, is_upper))
            else:
                out.append(_apply_case(shape, is_upper))
        return "".join(out)
