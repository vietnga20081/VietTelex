# -*- coding: utf-8 -*-
"""
TextProcessingService – Bộ công cụ hỗ trợ biên tập & chuẩn hóa tiếng Việt (Mốc 5 - Module D).

Đáp ứng đầy đủ 10 nhóm công cụ Mục 4 (Module D) VIETTELEX_2_MASTER_PROMPT.md:
1. Kiểm tra chính tả tiếng Việt phổ biến (offline).
2. Phát hiện lỗi gõ/quy tắc ghép phụ âm tiếng Việt (c/k, g/gh, ng/ngh) & gõ quên bật Telex.
3. Gợi ý sửa lỗi từng mục (cho phép chấp nhận hoặc từ chối từng đề xuất).
4. Chuẩn hóa khoảng trắng.
5. Chuẩn hóa dấu câu & viết hoa đầu câu.
6. Chuyển CHỮ HOA / chữ thường.
7. Chuyển Title Case chuẩn tiếng Việt.
8. Chuyển văn bản có dấu thành không dấu (bảo toàn Đ/đ và hoa/thường).
9. Chuẩn hóa văn bản Unicode dựng sẵn NFC.
10. Định dạng tổng hợp văn bản sạch + kiến trúc `AIProviderAdapter` bất đồng bộ (Opt-in, tắt mặc định).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import re
from typing import Dict, List, Optional, Protocol, Tuple
import unicodedata
import urllib.request

from telex_engine import TelexBuffer

# Bảng chuyển đổi nguyên âm có dấu & đ/Đ sang ASCII không dấu
_DIACRITIC_SOURCE = (
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
)
_DIACRITIC_TARGET = (
    "aaaaaaaaaaaaaaaaadeeeeeeeeeeeiiiiiooooooooooooooooouuuuuuuuuuuyyyyy"
    "AAAAAAAAAAAAAAAAADEEEEEEEEEEEIIIIIOOOOOOOOOOOOOOOOOUUUUUUUUUUUYYYYY"
)
_REMOVE_DIACRITICS_MAP = str.maketrans(_DIACRITIC_SOURCE, _DIACRITIC_TARGET)

# Từ điển cụm từ sai chính tả tiếng Việt phổ biến -> dạng đúng chuẩn
COMMON_PHRASE_CORRECTIONS: Tuple[Tuple[str, str, str], ...] = (
    ("xử dụng", "sử dụng", "Lỗi chính tả s/x phổ biến"),
    ("sử lý", "xử lý", "Lỗi chính tả s/x phổ biến"),
    ("bổ xung", "bổ sung", "Lỗi chính tả s/x phổ biến"),
    ("sác nhận", "xác nhận", "Lỗi chính tả s/x phổ biến"),
    ("xác xuất", "xác suất", "Lỗi chính tả s/x phổ biến"),
    ("chuẩn đoán", "chẩn đoán", "Lỗi nhầm âm chẩn/chuẩn"),
    ("chỉnh chu", "chỉn chu", "Lỗi chính tả phương ngữ"),
    ("vô hình chung", "vô hình trung", "Lỗi dùng sai từ Hán-Việt"),
    ("sáng lạn", "xán lạn", "Lỗi chính tả từ Hán-Việt"),
    ("giành thời gian", "dành thời gian", "Phân biệt 'dành' (để dành) và 'giành' (tranh giành)"),
    ("tham quan", "tham quan", ""),  # giữ đúng
    ("thăm quan", "tham quan", "Lỗi dùng từ ('tham quan' mới đúng chuẩn)"),
    ("dư giả", "dư dả", "Lỗi chính tả d/gi"),
    ("che dấu", "che giấu", "Phân biệt 'giấu' (cất giấu) và 'dấu' (dấu vết)"),
)

# Từ viết tắt / lỗi gõ nhanh đơn từ phổ biến
COMMON_WORD_TYPOS: Dict[str, Tuple[str, str]] = {
    "ko": ("không", "Từ viết tắt phổ biến"),
    "k": ("không", "Từ viết tắt phổ biến"),
    "đc": ("được", "Từ viết tắt phổ biến"),
    "dc": ("được", "Từ viết tắt phổ biến"),
    "trc": ("trước", "Từ viết tắt phổ biến"),
    "vs": ("với", "Từ viết tắt phổ biến"),
    "ntn": ("như thế nào", "Từ viết tắt phổ biến"),
    "bik": ("biết", "Từ viết tắt / lỗi gõ"),
    "lun": ("luôn", "Từ viết tắt phổ biến"),
    "mik": ("mình", "Từ viết tắt phổ biến"),
}

_FRONT_VOWELS_RAW = "iíìỉĩịeéèẻẽẹêếềểễệ"
_BACK_VOWELS_RAW = "aáàảãạăắằẳẵặâấầẩẫậoóòỏõọôốồổỗộơớờởỡợuúùủũụưứừửữự"

_WORD_TOKEN_RE = re.compile(r"\b[^\W\d_]+\b", re.UNICODE)
_TELEX_RAW_HINT_RE = re.compile(
    r"^(?:dd|[bcdfghklmnpqrstvwxz])*(?:aa|aw|ee|oo|ow|uw|[aeiouy]{1,3})(?:ch|ng|nh|[bcdfghklmnpqrstvwxz])?[sfrxj]$",
    re.IGNORECASE,
)


def _match_casing(source: str, replacement: str) -> str:
    if not source or not replacement:
        return replacement
    if source.isupper() and len(source) > 1:
        return replacement.upper()
    if source[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


@dataclass(frozen=True)
class TextSuggestion:
    id: str
    start: int
    end: int
    original: str
    replacement: str
    reason: str
    category: str = "spelling"  # 'spelling' | 'typo' | 'punctuation' | 'telex_recovery'


# ---------------------------------------------------------------------------
# Khung AI Provider Adapter (Tắt mặc định, Bắt buộc có sự đồng ý rõ ràng)
# ---------------------------------------------------------------------------


class ConsentRequiredError(PermissionError):
    """Ngoại lệ ném ra nếu gọi AI Provider khi chưa bật AI hoặc chưa có sự đồng ý của người dùng."""


class AIProviderProtocol(Protocol):
    @property
    def provider_name(self) -> str: ...

    def suggest_improvements(self, text: str) -> str: ...


class DisabledAIProvider:
    """Provider mặc định hoàn toàn Offline — không bao giờ thực hiện kết nối mạng."""

    @property
    def provider_name(self) -> str:
        return "Offline (Đã tắt AI)"

    def suggest_improvements(self, text: str) -> str:
        raise ConsentRequiredError("Chức năng AI đang tắt (chế độ Offline mặc định).")


class OpenAICompatibleAdapter(ABC):
    """
    Khung Adapter chuẩn cho các dịch vụ AI tương thích OpenAI / Gemini REST trong tương lai.
    Không bắt buộc API Key ở chế độ Core; chỉ gửi khi được cấp phép rõ ràng.
    """

    def __init__(self, endpoint_url: str, api_key: str, model: str = "gpt-4o-mini", timeout: float = 15.0):
        self.endpoint_url = endpoint_url.strip()
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    @property
    def provider_name(self) -> str:
        return f"OpenAI-Compatible ({self.model})"

    def suggest_improvements(self, text: str) -> str:
        if not self.api_key or not self.endpoint_url:
            raise ConsentRequiredError("Chưa cấu hình API Key hoặc Endpoint cho AI Provider.")
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": "Chuẩn hóa chính tả và câu văn tiếng Việt tự nhiên, giữ nguyên ý nghĩa gốc.",
                    },
                    {"role": "user", "content": text},
                ],
                "temperature": 0.2,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return str(body["choices"][0]["message"]["content"]).strip()


# ---------------------------------------------------------------------------
# Dịch vụ Xử lý Văn bản Chính (100% Offline Core)
# ---------------------------------------------------------------------------


class TextProcessingService:
    """Cung cấp toàn bộ công cụ chuẩn hóa Unicode, định dạng và kiểm tra lỗi tiếng Việt offline."""

    def __init__(self, ai_provider: Optional[AIProviderProtocol] = None):
        self._ai_provider: AIProviderProtocol = ai_provider or DisabledAIProvider()

    def set_ai_provider(self, provider: Optional[AIProviderProtocol]) -> None:
        self._ai_provider = provider or DisabledAIProvider()

    # ------------------------------------------------------------------
    # 1. Các phép biến đổi Chuẩn hóa & Chuyển đổi Chữ / Dấu (Thuần hàm - Không đổi input gốc)
    # ------------------------------------------------------------------

    @staticmethod
    def normalize_unicode_nfc(text: str) -> str:
        """Chuẩn hóa chuỗi tiếng Việt tổ hợp rời (NFD) về chuẩn Unicode dựng sẵn NFC."""
        if not text:
            return ""
        return unicodedata.normalize("NFC", text)

    @staticmethod
    def normalize_whitespace(text: str) -> str:
        """Xóa khoảng trắng thừa đầu/cuối dòng, gộp nhiều dấu cách liên tiếp và giới hạn dòng trống."""
        if not text:
            return ""
        nfc = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
        cleaned_lines = [re.sub(r"[ \t]+", " ", line).strip() for line in nfc.split("\n")]
        joined = "\n".join(cleaned_lines)
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        return joined.strip()

    @classmethod
    def normalize_punctuation(cls, text: str) -> str:
        """Chuẩn hóa vị trí dấu câu (`. , ; : ! ? ()`) và tự động viết hoa đầu câu."""
        if not text:
            return ""
        work = cls.normalize_whitespace(text)
        # Xóa dấu cách đứng trước dấu câu đóng
        work = re.sub(r"[ \t]+([.,;:!?)\]\}])", r"\1", work)
        # Xóa dấu cách ngay sau dấu ngoặc mở
        work = re.sub(r"([(\[\{])[ \t]+", r"\1", work)
        # Đảm bảo có 1 dấu cách sau dấu câu nếu liền sau là chữ cái (tránh phá số thập phân 3.14 hay URL)
        work = re.sub(r"([,;:])([^\s\d])", r"\1 \2", work)
        work = re.sub(r"([.!?])([A-Za-zÀ-ỹĐđ])", r"\1 \2", work)

        # Tự động viết hoa ký tự chữ cái đầu đoạn và sau dấu kết câu (. ! ?)
        chars = list(work)
        cap_next = True
        for i, ch in enumerate(chars):
            if cap_next and ch.isalpha():
                chars[i] = ch.upper()
                cap_next = False
            elif ch in ".!?\n":
                cap_next = True
            elif not ch.isspace() and ch not in "\"'([{":
                cap_next = False
        return "".join(chars)

    @staticmethod
    def to_uppercase(text: str) -> str:
        return unicodedata.normalize("NFC", text).upper() if text else ""

    @staticmethod
    def to_lowercase(text: str) -> str:
        return unicodedata.normalize("NFC", text).lower() if text else ""

    @staticmethod
    def to_title_case(text: str) -> str:
        """Chuyển chữ cái đầu mỗi từ thành chữ hoa theo chuẩn tiếng Việt."""
        if not text:
            return ""
        nfc = unicodedata.normalize("NFC", text).lower()
        return re.sub(
            r"\b([^\W\d_])([^\W\d_]*)",
            lambda m: m.group(1).upper() + m.group(2),
            nfc,
            flags=re.UNICODE,
        )

    @classmethod
    def to_sentence_case(cls, text: str) -> str:
        if not text:
            return ""
        lowered = unicodedata.normalize("NFC", text).lower()
        return cls.normalize_punctuation(lowered)

    @staticmethod
    def remove_vietnamese_diacritics(text: str) -> str:
        """Chuyển văn bản tiếng Việt có dấu thành không dấu (giữ nguyên hoa/thường & chuyển Đ/đ -> D/d)."""
        if not text:
            return ""
        nfc = unicodedata.normalize("NFC", text)
        mapped = nfc.translate(_REMOVE_DIACRITICS_MAP)
        # Đề phòng còn sót combining marks hiếm ngoài bảng dựng sẵn
        decomposed = unicodedata.normalize("NFD", mapped)
        stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
        return unicodedata.normalize("NFC", stripped)

    @classmethod
    def clean_and_format_document(cls, text: str) -> str:
        """Định dạng toàn diện: Unicode NFC + khoảng trắng + dấu câu + viết hoa đầu câu."""
        return cls.normalize_punctuation(cls.normalize_unicode_nfc(text))

    # ------------------------------------------------------------------
    # 2. Kiểm tra Chính tả, Lỗi gõ & Đề xuất Sửa từng mục (Offline)
    # ------------------------------------------------------------------

    def analyze_text(self, text: str) -> List[TextSuggestion]:
        """
        Phân tích văn bản và trả về danh sách các đề xuất chỉnh sửa có vị trí `(start, end)`.
        Hoàn toàn KHÔNG sửa văn bản gốc cho tới khi người dùng chấp nhận đề xuất.
        """
        if not text:
            return []

        nfc_text = self.normalize_unicode_nfc(text)
        suggestions: List[TextSuggestion] = []
        occupied_spans: List[Tuple[int, int]] = []

        def _overlaps(s: int, e: int) -> bool:
            return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied_spans)

        # A. Kiểm tra cụm từ sai chính tả phổ biến trước (ưu tiên khớp cụm 2–3 từ)
        lower_text = nfc_text.lower()
        for wrong_phrase, right_phrase, reason in COMMON_PHRASE_CORRECTIONS:
            if not reason or wrong_phrase == right_phrase:
                continue
            pat = re.compile(rf"\b{re.escape(wrong_phrase)}\b", re.IGNORECASE | re.UNICODE)
            for m in pat.finditer(nfc_text):
                s, e = m.start(), m.end()
                if _overlaps(s, e):
                    continue
                orig = m.group(0)
                rep = _match_casing(orig, right_phrase)
                if orig != rep:
                    occupied_spans.append((s, e))
                    suggestions.append(
                        TextSuggestion(
                            id=f"sug_{s}_{e}",
                            start=s,
                            end=e,
                            original=orig,
                            replacement=rep,
                            reason=reason,
                            category="spelling",
                        )
                    )

        # B. Kiểm tra từng từ đơn: viết tắt, quy tắc ghép phụ âm đầu (c/k, g/gh, ng/ngh) & quên bật Telex
        for m in _WORD_TOKEN_RE.finditer(nfc_text):
            s, e = m.start(), m.end()
            if _overlaps(s, e):
                continue
            word = m.group(0)
            wl = word.lower()

            # B1. Từ viết tắt / lỗi gõ phổ biến
            if wl in COMMON_WORD_TYPOS:
                target_word, reason = COMMON_WORD_TYPOS[wl]
                rep = _match_casing(word, target_word)
                occupied_spans.append((s, e))
                suggestions.append(
                    TextSuggestion(
                        id=f"sug_{s}_{e}",
                        start=s,
                        end=e,
                        original=word,
                        replacement=rep,
                        reason=reason,
                        category="typo",
                    )
                )
                continue

            # B2. Quy tắc ghép phụ âm tiếng Việt (ng/ngh, g/gh, c/k)
            ortho_fix = self._check_vietnamese_orthography_rule(word)
            if ortho_fix is not None:
                rep, reason = ortho_fix
                occupied_spans.append((s, e))
                suggestions.append(
                    TextSuggestion(
                        id=f"sug_{s}_{e}",
                        start=s,
                        end=e,
                        original=word,
                        replacement=rep,
                        reason=reason,
                        category="spelling",
                    )
                )
                continue

            # B3. Phát hiện từ tiếng Việt gõ quên bật bộ gõ Telex (vd: 'chaof', 'vieetj', 'dduwowngf')
            telex_rec = self._try_recover_unconverted_telex(word)
            if telex_rec is not None:
                occupied_spans.append((s, e))
                suggestions.append(
                    TextSuggestion(
                        id=f"sug_{s}_{e}",
                        start=s,
                        end=e,
                        original=word,
                        replacement=telex_rec,
                        reason="Từ có dấu hiệu gõ kiểu Telex khi chưa bật bộ gõ",
                        category="telex_recovery",
                    )
                )

        # C. Phát hiện dấu câu bị dính chữ thiếu khoảng trắng (vd: 'chào,bạn')
        for m in re.finditer(r"([,;:.!?])([A-Za-zÀ-ỹĐđ])", nfc_text):
            s, e = m.start(), m.end()
            if _overlaps(s, e):
                continue
            orig = m.group(0)
            rep = f"{m.group(1)} {m.group(2)}"
            occupied_spans.append((s, e))
            suggestions.append(
                TextSuggestion(
                    id=f"sug_{s}_{e}",
                    start=s,
                    end=e,
                    original=orig,
                    replacement=rep,
                    reason="Thiếu khoảng trắng sau dấu câu",
                    category="punctuation",
                )
            )

        suggestions.sort(key=lambda item: item.start)
        return suggestions

    @staticmethod
    def _check_vietnamese_orthography_rule(word: str) -> Optional[Tuple[str, str]]:
        """Kiểm tra lỗi quy tắc chính tả phụ âm đầu tiếng Việt: ng/ngh, g/gh, c/k."""
        wl = word.lower()
        # Chỉ áp dụng khi từ có chứa ít nhất 1 ký tự mang dấu tiếng Việt để không chạm từ tiếng Anh!
        has_vn_char = any(ord(c) > 127 for c in wl)
        if not has_vn_char:
            return None

        # ng + e/ê/i -> ngh
        if wl.startswith("ng") and not wl.startswith("ngh") and len(wl) >= 3:
            if wl[2] in _FRONT_VOWELS_RAW:
                fixed = _match_casing(word, "ngh" + wl[2:])
                return fixed, "Trước nguyên âm i, e, ê phải viết 'ngh'"

        # ngh + a/ă/â/o/ô/ơ/u/ư -> ng
        if wl.startswith("ngh") and len(wl) >= 4:
            if wl[3] in _BACK_VOWELS_RAW:
                fixed = _match_casing(word, "ng" + wl[3:])
                return fixed, "Trước nguyên âm a, o, ô, ơ, u, ư phải viết 'ng'"

        # g + e/ê -> gh (lưu ý 'gi' là phụ âm hợp lệ trong tiếng Việt nên chỉ kiểm tra e/ê!)
        if wl.startswith("g") and not wl.startswith(("gh", "gi")) and len(wl) >= 2:
            if wl[1] in "eéèẻẽẹêếềểễệ":
                fixed = _match_casing(word, "gh" + wl[1:])
                return fixed, "Trước nguyên âm e, ê phải viết 'gh'"

        # gh + a/ă/â/o/ô/ơ/u/ư -> g
        if wl.startswith("gh") and len(wl) >= 3:
            if wl[2] in _BACK_VOWELS_RAW:
                fixed = _match_casing(word, "g" + wl[2:])
                return fixed, "Trước nguyên âm a, o, ô, ơ, u, ư phải viết 'g'"

        # c + e/ê/i -> k (tránh 'ch')
        if wl.startswith("c") and not wl.startswith("ch") and len(wl) >= 2:
            if wl[1] in _FRONT_VOWELS_RAW:
                fixed = _match_casing(word, "k" + wl[1:])
                return fixed, "Trước nguyên âm i, e, ê phải viết 'k'"

        return None

    @staticmethod
    def _try_recover_unconverted_telex(word: str) -> Optional[str]:
        """Khôi phục từ ASCII có cấu trúc gõ Telex rõ ràng (vd: 'chaof' -> 'chào', 'vieetj' -> 'việt')."""
        if not word.isascii() or len(word) < 3:
            return None
        # Bỏ qua các từ tiếng Anh thông dụng kết thúc bằng s/f/r/x (as, is, has, for, class, error, user, box...)
        common_en = {
            "as", "is", "his", "was", "has", "this", "yes", "bus", "plus", "status", "focus",
            "for", "or", "car", "bar", "far", "star", "user", "server", "error", "order", "enter",
            "other", "after", "under", "over", "never", "power", "folder", "number", "color",
            "if", "of", "off", "staff", "pdf", "gif", "ref", "def",
            "box", "fix", "six", "max", "mix", "tax", "hex", "index", "regex", "telex",
            "windows", "tools", "settings", "profiles", "snippets", "logs", "tests", "files",
        }
        wl = word.lower()
        if wl in common_en:
            return None

        # Chỉ đề xuất khi có tổ hợp Telex đặc trưng (aa/aw/ee/oo/ow/uw/dd + dấu hoặc kết thúc bằng f/j/x hiếm trong tiếng Anh)
        has_strong_telex_marker = any(
            m in wl for m in ("aa", "aw", "ee", "oo", "ow", "uw", "dd")
        ) or wl.endswith(("f", "j"))
        if not has_strong_telex_marker or not _TELEX_RAW_HINT_RE.match(wl):
            return None

        buf = TelexBuffer()
        screen = ""
        for ch in word:
            bs, ins, _ = buf.feed(ch)
            if bs > 0:
                screen = screen[:-bs]
            screen += ins

        # Chỉ gợi ý nếu thực sự tạo ra ký tự tiếng Việt có dấu và ngắn hơn chuỗi thô
        if screen != word and any(ord(c) > 127 for c in screen) and len(screen) < len(word):
            return screen
        return None

    @staticmethod
    def apply_selected_suggestions(text: str, accepted: List[TextSuggestion]) -> str:
        """Áp dụng chính xác danh sách các đề xuất mà người dùng đã chọn chấp nhận."""
        if not text or not accepted:
            return text
        nfc = unicodedata.normalize("NFC", text)
        # Áp dụng từ cuối lên đầu để không làm xê dịch chỉ số (start, end) của các đề xuất phía trước
        ordered = sorted(accepted, key=lambda s: s.start, reverse=True)
        result = nfc
        last_start = len(result) + 1
        for sug in ordered:
            if 0 <= sug.start < sug.end <= last_start and result[sug.start : sug.end] == sug.original:
                result = result[: sug.start] + sug.replacement + result[sug.end :]
                last_start = sug.start
        return result

    # ------------------------------------------------------------------
    # 3. Gọi AI Provider có cổng kiểm tra Đồng ý rõ ràng (Opt-in + Explicit Consent)
    # ------------------------------------------------------------------

    def run_ai_enhancement(
        self,
        text: str,
        *,
        ai_feature_enabled: bool,
        explicit_user_consent: bool,
    ) -> str:
        """
        Chỉ chạy AI khi cả `ai_feature_enabled == True` VÀ `explicit_user_consent == True`.
        """
        if not ai_feature_enabled:
            raise ConsentRequiredError("Tính năng AI đang TẮT trong cấu hình Quyền riêng tư.")
        if not explicit_user_consent:
            raise ConsentRequiredError("Cần sự đồng ý rõ ràng của người dùng trước khi gửi văn bản tới AI.")
        return self._ai_provider.suggest_improvements(text)
