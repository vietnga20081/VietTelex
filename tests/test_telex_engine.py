# -*- coding: utf-8 -*-
"""
Bộ kiểm thử chuẩn cho Telex Engine (TelexBuffer) theo Mốc 1 & Mục 8 Master Prompt.

LƯU Ý QUAN TRỌNG (Quy tắc 11 - Master Prompt):
- Bộ kiểm thử này kiểm tra trực tiếp hợp đồng giao tiếp (contract) của `TelexBuffer`
  được sử dụng trong `app.py`:
    + `buf = TelexBuffer()`
    + `backspaces, insert_text, is_boundary = buf.feed(ch)`
    + `buf.backspace()`
    + `buf.reset()`
- Không tự tạo `telex_engine.py` giả định nếu file gốc bị thiếu.
"""

import importlib.util
from pathlib import Path
import sys
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_TELEX_SPEC = importlib.util.find_spec("telex_engine")
if _TELEX_SPEC is not None:
    from telex_engine import TelexBuffer  # type: ignore
else:
    TelexBuffer = None  # type: ignore

requires_telex_engine = pytest.mark.skipif(
    TelexBuffer is None,
    reason="Thiếu file gốc telex_engine.py trong thư mục dự án (Quy tắc 11: không tự tạo bản thay thế).",
)


def simulate_typing(tokens) -> str:
    """
    Mô phỏng chính xác cơ chế xử lý ký tự của `TelexIME._handle_key` trong `app.py`
    trên một vùng văn bản giả lập (screen).

    `tokens` có thể là chuỗi ký tự (mỗi ký tự là 1 lần nhấn phím) hoặc danh sách
    các token đặc biệt như `<BS>` (Backspace), `<SPACE>`, `<ENTER>`, `<TAB>`, `<ESC>`.
    """
    assert TelexBuffer is not None, "Cần có telex_engine.TelexBuffer để mô phỏng gõ"
    buf = TelexBuffer()
    screen = ""

    if isinstance(tokens, str):
        iterable = list(tokens)
    else:
        iterable = list(tokens)

    for token in iterable:
        if token == "<BS>":
            buf.backspace()
            screen = screen[:-1]
        elif token in ("<SPACE>", " "):
            buf.reset()
            screen += " "
        elif token in ("<ENTER>", "\n"):
            buf.reset()
            screen += "\n"
        elif token in ("<TAB>", "\t"):
            buf.reset()
            screen += "\t"
        elif token in ("<ESC>", "<LEFT>", "<RIGHT>", "<UP>", "<DOWN>", "<DELETE>"):
            buf.reset()
        elif len(token) == 1:
            ch = token
            if not ch.isascii() or not ch.isalpha():
                buf.reset()
                screen += ch
            else:
                backspaces, insert_text, _is_boundary = buf.feed(ch)
                assert isinstance(backspaces, int) and backspaces >= 0
                assert isinstance(insert_text, str)
                if backspaces == 0 and insert_text == ch:
                    screen += ch
                else:
                    if backspaces > 0:
                        screen = screen[:-backspaces]
                    screen += insert_text
        else:
            raise ValueError(f"Token không hợp lệ: {token!r}")

    return screen


# ---------------------------------------------------------------------------
# 0. Kiểm tra sự tồn tại của module gốc telex_engine.py
# ---------------------------------------------------------------------------

def test_telex_engine_module_present():
    """Xác nhận file gốc telex_engine.py có mặt và cung cấp lớp TelexBuffer."""
    assert _TELEX_SPEC is not None and TelexBuffer is not None, (
        "Không tìm thấy module gốc `telex_engine.py` (chứa `TelexBuffer`) trong dự án. "
        "Vui lòng bổ sung file `telex_engine.py` gốc trước khi chuyển sang Mốc 2."
    )


# ---------------------------------------------------------------------------
# 1. Gõ nguyên âm đơn & nguyên âm không dấu
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("a", "a"),
        ("e", "e"),
        ("i", "i"),
        ("o", "o"),
        ("u", "u"),
        ("y", "y"),
        ("ai", "ai"),
        ("ao", "ao"),
        ("oi", "oi"),
        ("ua", "ua"),
    ],
)
def test_plain_vowels(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 2. Chuyển dấu thanh (s, f, r, x, j và xóa dấu z)
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("as", "á"),
        ("af", "à"),
        ("ar", "ả"),
        ("ax", "ã"),
        ("aj", "ạ"),
        ("es", "é"),
        ("ef", "è"),
        ("is", "í"),
        ("os", "ó"),
        ("us", "ú"),
        ("ys", "ý"),
        # Đổi dấu trên cùng âm tiết
        ("asf", "à"),
        ("asj", "ạ"),
        # Xóa dấu bằng phím z
        ("asz", "a"),
    ],
)
def test_tone_marks(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 3. Chuyển kiểu chữ / dấu mũ / dấu móc (aw, aa, ee, oo, ow, uw) + kết hợp dấu
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("aw", "ă"),
        ("aa", "â"),
        ("ee", "ê"),
        ("oo", "ô"),
        ("ow", "ơ"),
        ("uw", "ư"),
        ("aws", "ắ"),
        ("aas", "ấ"),
        ("ees", "ế"),
        ("oos", "ố"),
        ("ows", "ớ"),
        ("uws", "ứ"),
        ("tieengs", "tiếng"),
        ("vieetj", "việt"),
        ("thuowng", "thương"),
        ("nguowif", "người"),
        ("quas", "quá"),
        ("giar", "giả"),
    ],
)
def test_vowel_modifications_and_combinations(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 4 & 5. Chữ hoa và chữ thường
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("AS", "Á"),
        ("As", "Á"),
        ("AW", "Ă"),
        ("Aw", "Ă"),
        ("AA", "Â"),
        ("Aa", "Â"),
        ("EE", "Ê"),
        ("OO", "Ô"),
        ("OW", "Ơ"),
        ("UW", "Ư"),
        ("Vieetj", "Việt"),
        ("VIEETJ", "VIỆT"),
        (" chaof", " chào"),
    ],
)
def test_uppercase_and_lowercase(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 6. Phụ âm đ / Đ
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("dd", "đ"),
        ("DD", "Đ"),
        ("Dd", "Đ"),
        ("ddi", "đi"),
        ("ddaauf", "đầu"),
        ("DDaang", "Đâng"),
        ("ddường" if False else "dduwowngf", "đường"),
    ],
)
def test_consonant_d_stroke(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 7 & 8. Xóa ký tự và đồng bộ khi nhấn Backspace
# ---------------------------------------------------------------------------

@requires_telex_engine
def test_backspace_sync_and_retype():
    # Gõ "viê" -> xóa 1 ký tự ("vi") -> gõ tiếp "eetj" -> "việt"
    tokens = list("viee") + ["<BS>"] + list("eetj")
    assert simulate_typing(tokens) == "việt"


@requires_telex_engine
def test_backspace_to_empty_buffer():
    tokens = list("as") + ["<BS>"] + list("af")
    assert simulate_typing(tokens) == "à"


# ---------------------------------------------------------------------------
# 9, 10, 11. Nhấn Space, Enter và chuyển từ liên tiếp
# ---------------------------------------------------------------------------

@requires_telex_engine
def test_space_and_multiword_sentence():
    assert simulate_typing("xin chaof vieetj nam") == "xin chào việt nam"


@requires_telex_engine
def test_enter_resets_word_boundary():
    # Sau Enter, phím 's' đầu dòng mới không được gắn dấu sắc vào chữ 'a' dòng trên
    assert simulate_typing("ba\ns") == "ba\ns"


@requires_telex_engine
def test_cursor_boundary_resets_buffer():
    tokens = list("ba") + ["<LEFT>"] + ["s"]
    assert simulate_typing(tokens) == "bas"


# ---------------------------------------------------------------------------
# 12 & 13. Ký tự số và dấu câu
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("namw 2026", "năm 2026"),
        # Số xen giữa làm ranh giới từ: 's' sau số '1' không được quay lại bỏ dấu cho 'a'
        ("a1s", "a1s"),
        ("chaof, thees giowis!", "chào, thế giới!"),
        ("vieetj.s", "việt.s"),
        ("(ddusng)", "(đúng)"),
    ],
)
def test_numbers_and_punctuation(raw, expected):
    assert simulate_typing(raw) == expected


# ---------------------------------------------------------------------------
# 14. Hoàn tác phím lặp, gõ tiếng Anh & tự động dịch vị trí dấu
# ---------------------------------------------------------------------------

@requires_telex_engine
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("ass", "as"),
        ("aaa", "aa"),
        ("ddd", "dd"),
        ("web", "web"),
        ("win", "win"),
        ("toasn", "toán"),
        ("hoafng", "hoàng"),
        ("vietes", "viết"),
    ],
)
def test_undo_english_and_tone_repositioning(raw, expected):
    assert simulate_typing(raw) == expected

