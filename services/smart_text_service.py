# -*- coding: utf-8 -*-
"""
SmartTextService – Trung tâm quản lý mẫu văn bản, gõ tắt và biến động (Mốc 2 - Module A).

Đáp ứng toàn bộ yêu cầu Mục 4 (Module A) VIETTELEX_2_MASTER_PROMPT.md:
- Tạo, sửa, xóa, bật/tắt, tìm kiếm và phân loại mẫu theo nhóm.
- Hỗ trợ nội dung nhiều dòng, Unicode tiếng Việt dựng sẵn và văn bản dài.
- Hỗ trợ biến động hệ thống (`{{date}}`, `{{time}}`, `{{datetime}}`, `{{year}}`) và
  biến người dùng (`{{name}}`, `{{company}}`, `{{department}}`, `{{phone}}`, `{{custom}}`).
- Giới hạn theo ứng dụng (`allowed_apps`), phạm vi bộ gõ (`both` hoặc `vi_only`).
- Import/Export JSON và Sao lưu/Phục hồi dữ liệu.
- Cơ chế hoàn tác (`undo_last_expansion`) nếu cần khôi phục về từ khóa trước khi bung.
- Tra cứu từ khóa trong bộ nhớ RAM độ phức tạp `O(1)` (không đọc đĩa trong Keyboard Hook).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import json
from pathlib import Path
import re
import threading
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
import uuid

from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.storage_service import StorageService

SNIPPETS_FILENAME = "snippets.json"
VARIABLES_FILENAME = "snippet_variables.json"

SYSTEM_VARIABLES = frozenset({"date", "time", "datetime", "year"})
VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
VALID_IME_SCOPES = ("both", "vi_only")


@dataclass
class SnippetItem:
    id: str
    trigger: str
    title: str
    content: str
    category: str = "Chung"
    enabled: bool = True
    ime_scope: str = "both"           # 'both' (cả Việt & Anh) | 'vi_only' (chỉ khi bật Tiếng Việt)
    allowed_apps: List[str] = field(default_factory=list)  # rỗng = mọi ứng dụng hợp lệ
    prompt_on_expand: bool = False    # True = luôn hỏi xác nhận biến khi bung mẫu có biến
    usage_count: int = 0
    updated_at: str = ""

    def normalized(self) -> "SnippetItem":
        trig = self.trigger.strip()
        scope = self.ime_scope if self.ime_scope in VALID_IME_SCOPES else "both"
        apps = [Path(a.strip()).name.lower() for a in self.allowed_apps if a and a.strip()]
        now_iso = datetime.now().isoformat(timespec="seconds")
        return SnippetItem(
            id=(self.id or uuid.uuid4().hex[:12]),
            trigger=trig,
            title=(self.title.strip() or trig),
            content=self.content.replace("\r\n", "\n").replace("\r", "\n"),
            category=(self.category.strip() or "Chung"),
            enabled=bool(self.enabled),
            ime_scope=scope,
            allowed_apps=apps,
            prompt_on_expand=bool(self.prompt_on_expand),
            usage_count=max(0, int(self.usage_count or 0)),
            updated_at=(self.updated_at or now_iso),
        )


@dataclass(frozen=True)
class LastExpansionRecord:
    snippet_id: str
    trigger_raw: str
    trigger_displayed: str
    inserted_full_text: str
    expanded_at: str


@dataclass(frozen=True)
class ExpansionPlan:
    snippet: SnippetItem
    backspaces_needed: int
    trigger_displayed: str
    delimiter_suffix: str
    required_prompt_vars: List[str]
    rendered_preview: str


def extract_template_variables(content: str) -> List[str]:
    """Trích xuất danh sách tên biến duy nhất theo thứ tự xuất hiện trong mẫu `{{var}}`."""
    seen = []
    for match in VAR_PATTERN.finditer(content or ""):
        name = match.group(1).strip()
        if name and name not in seen:
            seen.append(name)
    return seen


def default_starter_snippets() -> List[SnippetItem]:
    """Bộ mẫu khởi đầu thực tế theo ví dụ chuẩn trong Master Prompt."""
    now = datetime.now().isoformat(timespec="seconds")
    return [
        SnippetItem(
            id="starter_date",
            trigger=";date",
            title="Ngày hiện tại",
            content="{{date}}",
            category="Hệ thống",
            updated_at=now,
        ),
        SnippetItem(
            id="starter_email",
            trigger=";email",
            title="Mẫu Email công việc",
            content=(
                "Kính gửi Anh/Chị,\n\n"
                "Tôi xin gửi thông tin trao đổi từ bộ phận {{department}} ({{company}}).\n"
                "Trân trọng,\n{{name}}"
            ),
            category="Email & Chữ ký",
            updated_at=now,
        ),
        SnippetItem(
            id="starter_sign",
            trigger=";sign",
            title="Chữ ký cá nhân",
            content="Trân trọng,\n{{name}} | {{department}} – {{company}}\nĐT: {{phone}}",
            category="Email & Chữ ký",
            updated_at=now,
        ),
        SnippetItem(
            id="starter_addr",
            trigger=";addr",
            title="Địa chỉ liên hệ",
            content="{{address}}",
            category="Cá nhân",
            updated_at=now,
        ),
        SnippetItem(
            id="starter_phone",
            trigger=";phone",
            title="Số điện thoại cá nhân",
            content="{{phone}}",
            category="Cá nhân",
            updated_at=now,
        ),
        SnippetItem(
            id="starter_report",
            trigger=";report",
            title="Mẫu báo cáo nhanh",
            content=(
                "BÁO CÁO CÔNG VIỆC NGÀY {{date}}\n"
                "- Người thực hiện: {{name}}\n"
                "- Hạng mục hoàn thành: \n"
                "- Kế hoạch tiếp theo: "
            ),
            category="Báo cáo",
            updated_at=now,
        ),
    ]


def default_variable_values() -> Dict[str, str]:
    return {
        "name": "Người dùng VietTelex",
        "company": "VietTelex Studio",
        "department": "Phát triển Sản phẩm",
        "phone": "0900 000 000",
        "address": "Hà Nội, Việt Nam",
    }


class SmartTextService:
    """Dịch vụ quản lý mẫu văn bản, biến động và lập kế hoạch bung gõ tắt an toàn luồng."""

    def __init__(
        self,
        storage: StorageService,
        privacy: PrivacyService,
        logging_service: Optional[LoggingService] = None,
        now_provider: Optional[Callable[[], datetime]] = None,
    ):
        self._storage = storage
        self._privacy = privacy
        self._log = logging_service
        self._now = now_provider or datetime.now

        self._lock = threading.RLock()
        self._snippets: Dict[str, SnippetItem] = {}
        # Bảng băm tra cứu nhanh O(1) theo trigger (chỉ chứa các mẫu đang enabled)
        self._trigger_index: Dict[str, SnippetItem] = {}
        self._variables: Dict[str, str] = {}
        self._last_expansion: Optional[LastExpansionRecord] = None

        self.load()

    # ------------------------------------------------------------------
    # Nạp & Lưu dữ liệu
    # ------------------------------------------------------------------

    def load(self) -> None:
        with self._lock:
            raw_vars = self._storage.read_json_file(VARIABLES_FILENAME, None)
            if isinstance(raw_vars, dict):
                self._variables = {str(k).strip(): str(v) for k, v in raw_vars.items() if str(k).strip()}
            else:
                self._variables = default_variable_values()
                self._storage.write_json_file(VARIABLES_FILENAME, self._variables)

            raw_list = self._storage.read_json_file(SNIPPETS_FILENAME, None)
            if isinstance(raw_list, list):
                loaded: Dict[str, SnippetItem] = {}
                for entry in raw_list:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        allowed = set(SnippetItem.__dataclass_fields__.keys())
                        clean_dict = {k: v for k, v in entry.items() if k in allowed}
                        item = SnippetItem(**clean_dict).normalized()
                        if item.trigger and item.content != "":
                            loaded[item.id] = item
                    except Exception:
                        continue
                self._snippets = loaded
            else:
                starters = default_starter_snippets()
                self._snippets = {s.id: s for s in starters}
                self._persist_snippets_unlocked()

            self._rebuild_index_unlocked()

    def _rebuild_index_unlocked(self) -> None:
        self._trigger_index = {
            item.trigger: item for item in self._snippets.values() if item.enabled and item.trigger
        }

    def _persist_snippets_unlocked(self) -> bool:
        payload = [asdict(item) for item in self._snippets.values()]
        return self._storage.write_json_file(SNIPPETS_FILENAME, payload)

    # ------------------------------------------------------------------
    # CRUD Mẫu văn bản & Tìm kiếm / Phân nhóm
    # ------------------------------------------------------------------

    @staticmethod
    def validate_snippet_fields(
        trigger: str,
        content: str,
        existing_triggers: Dict[str, SnippetItem],
        editing_id: Optional[str] = None,
    ) -> Tuple[bool, str]:
        trig = (trigger or "").strip()
        if len(trig) < 2 or len(trig) > 32:
            return False, "Từ khóa kích hoạt phải từ 2 đến 32 ký tự (ví dụ: ;email, ;sign)."
        if any(ch.isspace() for ch in trig):
            return False, "Từ khóa kích hoạt không được chứa khoảng trắng."
        if not content or not content.strip():
            return False, "Nội dung mẫu văn bản không được để trống."

        for item in existing_triggers.values():
            if item.trigger == trig and item.id != editing_id:
                return False, f"Từ khóa '{trig}' đã được sử dụng cho mẫu '{item.title}'."
        return True, ""

    def list_snippets(self, category: Optional[str] = None, query: str = "") -> List[SnippetItem]:
        q = (query or "").strip().lower()
        cat = (category or "").strip()
        with self._lock:
            items = [replace(s) for s in self._snippets.values()]

        filtered: List[SnippetItem] = []
        for s in items:
            if cat and cat != "Tất cả" and s.category != cat:
                continue
            if q:
                haystack = f"{s.trigger} {s.title} {s.category} {s.content}".lower()
                if q not in haystack:
                    continue
            filtered.append(s)

        filtered.sort(key=lambda x: (x.category.lower(), x.trigger.lower()))
        return filtered

    def list_categories(self) -> List[str]:
        with self._lock:
            cats = sorted({s.category for s in self._snippets.values() if s.category})
        return cats or ["Chung"]

    def get_snippet(self, snippet_id: str) -> Optional[SnippetItem]:
        with self._lock:
            item = self._snippets.get(snippet_id)
            return replace(item) if item is not None else None

    def create_snippet(
        self,
        trigger: str,
        title: str,
        content: str,
        category: str = "Chung",
        enabled: bool = True,
        ime_scope: str = "both",
        allowed_apps: Optional[Iterable[str]] = None,
        prompt_on_expand: bool = False,
    ) -> Tuple[Optional[SnippetItem], str]:
        with self._lock:
            ok, err = self.validate_snippet_fields(trigger, content, self._snippets)
            if not ok:
                return None, err

            item = SnippetItem(
                id=uuid.uuid4().hex[:12],
                trigger=trigger,
                title=title,
                content=content,
                category=category,
                enabled=enabled,
                ime_scope=ime_scope,
                allowed_apps=list(allowed_apps or []),
                prompt_on_expand=prompt_on_expand,
                updated_at=self._now().isoformat(timespec="seconds"),
            ).normalized()

            self._snippets[item.id] = item
            self._rebuild_index_unlocked()
            self._persist_snippets_unlocked()
            if self._log:
                self._log.info(f"[SmartText] Đã tạo mẫu mới (id={item.id}, nhóm='{item.category}').")
            return replace(item), ""

    def update_snippet(
        self,
        snippet_id: str,
        *,
        trigger: str,
        title: str,
        content: str,
        category: str = "Chung",
        enabled: bool = True,
        ime_scope: str = "both",
        allowed_apps: Optional[Iterable[str]] = None,
        prompt_on_expand: bool = False,
    ) -> Tuple[Optional[SnippetItem], str]:
        with self._lock:
            existing = self._snippets.get(snippet_id)
            if existing is None:
                return None, "Không tìm thấy mẫu văn bản cần cập nhật."

            ok, err = self.validate_snippet_fields(
                trigger, content, self._snippets, editing_id=snippet_id
            )
            if not ok:
                return None, err

            updated = SnippetItem(
                id=snippet_id,
                trigger=trigger,
                title=title,
                content=content,
                category=category,
                enabled=enabled,
                ime_scope=ime_scope,
                allowed_apps=list(allowed_apps if allowed_apps is not None else existing.allowed_apps),
                prompt_on_expand=prompt_on_expand,
                usage_count=existing.usage_count,
                updated_at=self._now().isoformat(timespec="seconds"),
            ).normalized()

            self._snippets[snippet_id] = updated
            self._rebuild_index_unlocked()
            self._persist_snippets_unlocked()
            if self._log:
                self._log.info(f"[SmartText] Đã cập nhật mẫu (id={snippet_id}).")
            return replace(updated), ""

    def set_snippet_enabled(self, snippet_id: str, enabled: bool) -> bool:
        with self._lock:
            item = self._snippets.get(snippet_id)
            if item is None:
                return False
            item.enabled = bool(enabled)
            item.updated_at = self._now().isoformat(timespec="seconds")
            self._rebuild_index_unlocked()
            return self._persist_snippets_unlocked()

    def delete_snippet(self, snippet_id: str) -> bool:
        with self._lock:
            removed = self._snippets.pop(snippet_id, None)
            if removed is None:
                return False
            self._rebuild_index_unlocked()
            self._persist_snippets_unlocked()
            if self._log:
                self._log.info(f"[SmartText] Đã xóa mẫu (id={snippet_id}).")
            return True

    # ------------------------------------------------------------------
    # Quản lý Biến động ({{date}}, {{time}}, {{name}}, {{custom}}...)
    # ------------------------------------------------------------------

    def get_variables(self) -> Dict[str, str]:
        with self._lock:
            return dict(self._variables)

    def update_variables(self, new_vars: Dict[str, str]) -> bool:
        cleaned = {
            str(k).strip(): str(v)
            for k, v in new_vars.items()
            if str(k).strip() and str(k).strip() not in SYSTEM_VARIABLES
        }
        with self._lock:
            self._variables = cleaned
            return self._storage.write_json_file(VARIABLES_FILENAME, self._variables)

    def _compute_system_vars(self) -> Dict[str, str]:
        now = self._now()
        return {
            "date": now.strftime("%d/%m/%Y"),
            "time": now.strftime("%H:%M"),
            "datetime": now.strftime("%d/%m/%Y %H:%M"),
            "year": now.strftime("%Y"),
        }

    def render_template(self, template: str, overrides: Optional[Dict[str, str]] = None) -> str:
        """Thay thế các biến `{{var}}` bằng giá trị hệ thống, giá trị mặc định hoặc giá trị nhập tay."""
        with self._lock:
            merged: Dict[str, str] = dict(self._variables)
        merged.update(self._compute_system_vars())
        if overrides:
            for k, v in overrides.items():
                if k:
                    merged[k] = str(v)

        def _replacer(match: re.Match) -> str:
            var_name = match.group(1).strip()
            return merged.get(var_name, match.group(0))

        return VAR_PATTERN.sub(_replacer, template)

    def find_prompt_variables(self, snippet: SnippetItem) -> List[str]:
        """
        Xác định các biến cần hiển thị hộp thoại hỏi người dùng:
        - Nếu `snippet.prompt_on_expand == True`: hỏi toàn bộ biến không phải biến hệ thống.
        - Ngược lại: chỉ hỏi các biến tùy chỉnh chưa có giá trị mặc định.
        """
        all_vars = extract_template_variables(snippet.content)
        user_vars = [v for v in all_vars if v not in SYSTEM_VARIABLES]
        if not user_vars:
            return []

        if snippet.prompt_on_expand:
            return user_vars

        with self._lock:
            missing = [v for v in user_vars if not self._variables.get(v, "").strip()]
        return missing

    # ------------------------------------------------------------------
    # Lập kế hoạch Bung gõ tắt O(1) & Hoàn tác (Undo)
    # ------------------------------------------------------------------

    def has_active_trigger(self, raw_token: str) -> bool:
        """Kiểm tra siêu nhanh O(1) trong RAM xem chuỗi phím có khớp từ khóa đang bật nào không."""
        if not raw_token:
            return False
        with self._lock:
            return raw_token in self._trigger_index

    def plan_expansion(
        self,
        raw_token: str,
        displayed_text: str,
        displayed_len: int,
        *,
        smart_text_enabled: bool,
        ime_currently_vietnamese: bool,
        game_mode_active: bool = False,
        foreground_exe: str = "",
        delimiter_suffix: str = "",
    ) -> Optional[ExpansionPlan]:
        """
        Kiểm tra nhanh O(1) xem `raw_token` có khớp mẫu đang hoạt động hay không.
        Trả về `ExpansionPlan` nếu đủ điều kiện bung, hoặc `None` nếu bỏ qua.
        """
        if not raw_token:
            return None

        with self._lock:
            snippet = self._trigger_index.get(raw_token)
            if snippet is None:
                return None
            snippet_copy = replace(snippet)

        # Kiểm tra phạm vi chế độ Tiếng Việt / Tiếng Anh
        if snippet_copy.ime_scope == "vi_only" and not ime_currently_vietnamese:
            return None

        # Kiểm tra giới hạn theo ứng dụng (nếu mẫu chỉ định danh sách .exe)
        if snippet_copy.allowed_apps:
            norm_fg = Path(foreground_exe.strip()).name.lower() if foreground_exe else ""
            if not norm_fg or norm_fg not in snippet_copy.allowed_apps:
                return None

        # Kiểm tra Cổng Quyền riêng tư (chặn Game Mode, ứng dụng nhạy cảm & ô mật khẩu ES_PASSWORD)
        if not self._privacy.can_expand_smart_text(
            smart_text_enabled=smart_text_enabled,
            game_mode_active=game_mode_active,
            foreground_exe=foreground_exe,
        ):
            return None

        prompt_vars = self.find_prompt_variables(snippet_copy)
        preview = self.render_template(snippet_copy.content)
        return ExpansionPlan(
            snippet=snippet_copy,
            backspaces_needed=max(0, int(displayed_len)),
            trigger_displayed=displayed_text,
            delimiter_suffix=delimiter_suffix,
            required_prompt_vars=prompt_vars,
            rendered_preview=preview,
        )

    def commit_expansion_record(
        self,
        plan: ExpansionPlan,
        final_rendered_body: str,
    ) -> str:
        """
        Ghi nhận lần bung thành công để hỗ trợ Hoàn tác (`undo_last_expansion`) và tăng bộ đếm sử dụng.
        Trả về chuỗi hoàn chỉnh cần chèn (`final_rendered_body + delimiter_suffix`).
        """
        full_insert = final_rendered_body + plan.delimiter_suffix
        with self._lock:
            item = self._snippets.get(plan.snippet.id)
            if item is not None:
                item.usage_count += 1
            self._last_expansion = LastExpansionRecord(
                snippet_id=plan.snippet.id,
                trigger_raw=plan.snippet.trigger,
                trigger_displayed=plan.trigger_displayed,
                inserted_full_text=full_insert,
                expanded_at=self._now().isoformat(timespec="seconds"),
            )
        return full_insert

    @property
    def last_expansion(self) -> Optional[LastExpansionRecord]:
        with self._lock:
            return self._last_expansion

    def consume_undo_payload(self) -> Optional[Tuple[int, str]]:
        """
        Tạo lệnh hoàn tác `(backspaces_to_erase_expanded, original_trigger_displayed)`
        cho lần bung mẫu gần nhất và xóa trạng thái hoàn tác.
        """
        with self._lock:
            rec = self._last_expansion
            if rec is None:
                return None
            self._last_expansion = None

        # Lưu ý: với chuỗi nhiều dòng đã phát bằng Shift+Enter (1 ký tự xuống dòng mỗi '\n'),
        # độ dài chuỗi ký tự chuẩn hóa '\n' tương ứng chính xác số lần Backspace cần xóa!
        normalized_inserted = rec.inserted_full_text.replace("\r\n", "\n")
        return len(normalized_inserted), rec.trigger_displayed

    # ------------------------------------------------------------------
    # Import / Export JSON
    # ------------------------------------------------------------------

    def export_to_json(self, file_path: Path) -> Tuple[bool, str]:
        target = Path(file_path)
        with self._lock:
            payload: Dict[str, Any] = {
                "format": "viettelex_smart_text_v2",
                "exported_at": self._now().isoformat(timespec="seconds"),
                "variables": dict(self._variables),
                "snippets": [asdict(s) for s in self._snippets.values()],
            }
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if self._log:
                self._log.info(f"[SmartText] Đã xuất {len(payload['snippets'])} mẫu ra '{target.name}'.")
            return True, f"Đã xuất {len(payload['snippets'])} mẫu văn bản."
        except OSError as exc:
            return False, f"Không thể ghi tệp xuất JSON: {exc}"

    def import_from_json(self, file_path: Path, merge: bool = True) -> Tuple[bool, str, int]:
        source = Path(file_path)
        if not source.exists():
            return False, "Tệp JSON cần nhập không tồn tại.", 0

        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, f"Tệp JSON không hợp lệ: {exc}", 0

        if isinstance(raw, list):
            raw_snippets = raw
            raw_vars = {}
        elif isinstance(raw, dict):
            raw_snippets = raw.get("snippets", [])
            raw_vars = raw.get("variables", {})
        else:
            return False, "Định dạng dữ liệu JSON không được hỗ trợ.", 0

        if not isinstance(raw_snippets, list):
            return False, "Danh sách 'snippets' trong JSON không hợp lệ.", 0

        imported_count = 0
        allowed_fields = set(SnippetItem.__dataclass_fields__.keys())

        with self._lock:
            working: Dict[str, SnippetItem] = dict(self._snippets) if merge else {}
            by_trigger: Dict[str, str] = {s.trigger: s.id for s in working.values()}

            for entry in raw_snippets:
                if not isinstance(entry, dict):
                    continue
                filtered = {k: v for k, v in entry.items() if k in allowed_fields}
                if "trigger" not in filtered or "content" not in filtered:
                    continue
                candidate = SnippetItem(
                    id=str(filtered.get("id") or uuid.uuid4().hex[:12]),
                    trigger=str(filtered.get("trigger", "")),
                    title=str(filtered.get("title") or filtered.get("trigger", "")),
                    content=str(filtered.get("content", "")),
                    category=str(filtered.get("category") or "Chung"),
                    enabled=bool(filtered.get("enabled", True)),
                    ime_scope=str(filtered.get("ime_scope") or "both"),
                    allowed_apps=list(filtered.get("allowed_apps") or []),
                    prompt_on_expand=bool(filtered.get("prompt_on_expand", False)),
                    usage_count=int(filtered.get("usage_count") or 0),
                    updated_at=self._now().isoformat(timespec="seconds"),
                ).normalized()

                if len(candidate.trigger) < 2 or any(c.isspace() for c in candidate.trigger) or not candidate.content.strip():
                    continue

                # Nếu trùng trigger khi merge -> cập nhật đè vào mẫu có cùng trigger
                if candidate.trigger in by_trigger:
                    target_id = by_trigger[candidate.trigger]
                    candidate.id = target_id
                elif candidate.id in working:
                    candidate.id = uuid.uuid4().hex[:12]

                working[candidate.id] = candidate
                by_trigger[candidate.trigger] = candidate.id
                imported_count += 1

            if isinstance(raw_vars, dict) and raw_vars:
                merged_vars = dict(self._variables) if merge else {}
                for k, v in raw_vars.items():
                    ks = str(k).strip()
                    if ks and ks not in SYSTEM_VARIABLES:
                        merged_vars[ks] = str(v)
                self._variables = merged_vars
                self._storage.write_json_file(VARIABLES_FILENAME, self._variables)

            self._snippets = working
            self._rebuild_index_unlocked()
            self._persist_snippets_unlocked()

        if self._log:
            self._log.info(f"[SmartText] Đã nhập {imported_count} mẫu từ '{source.name}'.")
        return True, f"Đã nhập thành công {imported_count} mẫu văn bản.", imported_count
