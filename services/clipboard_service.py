# -*- coding: utf-8 -*-
"""
ClipboardService – Bộ quản lý lịch sử Clipboard thông minh cục bộ (Mốc 3 - Module B).

Tuân thủ nghiêm ngặt Mục 4 (Module B) & Mục 8 (Privacy First) VIETTELEX_2_MASTER_PROMPT.md:
- Bắt buộc Opt-in: Mặc định `clipboard_enabled = False`, tuyệt đối không thu thập khi chưa bật.
- Chế độ Pause History tạm dừng thu thập tức thì.
- Không lưu mật khẩu, không thu thập từ ứng dụng nhạy cảm / bị loại trừ, tôn trọng cờ
  `ExcludeClipboardContentFromMonitorProcessing` của Windows 10/11.
- Không lưu ảnh hoặc tệp nhị phân mặc định (chỉ xử lý văn bản thuần an toàn).
- `internal_operation_guard()` ngăn tự bắt lặp khi VietTelex tự thao tác Clipboard để dán/sao chép.
- Hỗ trợ tìm kiếm, tự phân loại (URL, Email, Code, Số/Mã, Văn bản), ghim, xóa lẻ, xóa sạch,
  giới hạn số lượng mục (`max_items`) và thời hạn tự xóa (`retention_days`).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import re
import threading
from typing import Callable, Iterator, List, Optional

from services.logging_service import LoggingService
from services.privacy_service import PrivacyService
from services.storage_service import StorageService

MAX_SINGLE_CLIP_CHARS = 50_000

_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PHONE_OR_CODE_RE = re.compile(r"^[\d\s+\-().]{6,25}$")
_CODE_HINT_RE = re.compile(
    r"(\bdef\s+\w+\s*\(|\bfunction\s+\w+|\bclass\s+\w+|\bimport\s+\w+|\bSELECT\s+.+\bFROM\b|=>|\{\s*\n)",
    re.IGNORECASE,
)

CLIPBOARD_CATEGORIES = (
    ("all", "Tất cả"),
    ("pinned", "Đã ghim"),
    ("general", "Văn bản"),
    ("url", "Liên kết"),
    ("email", "Email"),
    ("code", "Đoạn mã"),
    ("number", "Số / ĐT"),
)


def classify_clipboard_text(text: str) -> str:
    """Tự động phân loại thông minh nội dung văn bản được sao chép."""
    stripped = text.strip()
    if not stripped:
        return "general"
    if "\n" not in stripped:
        if _URL_RE.match(stripped):
            return "url"
        if _EMAIL_RE.match(stripped):
            return "email"
        if _PHONE_OR_CODE_RE.match(stripped) and any(c.isdigit() for c in stripped):
            return "number"
    if _CODE_HINT_RE.search(stripped):
        return "code"
    return "general"


@dataclass(frozen=True)
class ClipboardEntry:
    id: int
    content: str
    content_hash: str
    category: str
    pinned: bool
    char_count: int
    source_app: str
    created_at: str
    updated_at: str


class ClipboardService:
    """Quản lý lịch sử Clipboard cục bộ trên SQLite với cổng bảo vệ quyền riêng tư."""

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
        self._internal_guard_depth = 0
        self._last_captured_hash: str = ""
        self._last_timestamp_dt: Optional[datetime] = None

    def _next_monotonic_dt_and_iso(self) -> tuple[datetime, str]:
        """
        Sinh mốc thời gian đơn điệu tăng nghiêm ngặt (tránh trùng microsecond trên máy ảo Windows/Hyper-V
        khi nhiều thao tác sao chép diễn ra trong cùng 1 chu kỳ xung nhịp đồng hồ hệ thống).
        """
        dt = self._now()
        if self._last_timestamp_dt is not None and dt <= self._last_timestamp_dt:
            dt = self._last_timestamp_dt + timedelta(microseconds=1)
        self._last_timestamp_dt = dt
        return dt, dt.isoformat(timespec="microseconds")

    @contextmanager
    def internal_operation_guard(self) -> Iterator[None]:
        """Ngăn `ClipboardService` tự thu thập lại dữ liệu do chính VietTelex ghi vào Clipboard."""
        with self._lock:
            self._internal_guard_depth += 1
        try:
            yield
        finally:
            with self._lock:
                self._internal_guard_depth = max(0, self._internal_guard_depth - 1)

    @property
    def is_in_internal_operation(self) -> bool:
        with self._lock:
            return self._internal_guard_depth > 0

    @staticmethod
    def _hash_text(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()

    @staticmethod
    def _row_to_entry(row: dict) -> ClipboardEntry:
        return ClipboardEntry(
            id=int(row["id"]),
            content=str(row["content"]),
            content_hash=str(row["content_hash"]),
            category=str(row["category"]),
            pinned=bool(row["pinned"]),
            char_count=int(row["char_count"]),
            source_app=str(row.get("source_app") or ""),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    # ------------------------------------------------------------------
    # Thu thập văn bản mới (Có kiểm tra Opt-in, Pause, Loại trừ, Mật khẩu)
    # ------------------------------------------------------------------

    def capture_text(
        self,
        text: str,
        *,
        opt_in_enabled: bool,
        paused: bool = False,
        foreground_exe: str = "",
        max_items: int = 200,
        retention_days: int = 30,
    ) -> Optional[ClipboardEntry]:
        """
        Ghi nhận văn bản mới vào lịch sử nếu vượt qua toàn bộ cổng bảo mật.
        Trả về `ClipboardEntry` nếu đã lưu/cập nhật, hoặc `None` nếu bị từ chối/bỏ qua.
        """
        if self.is_in_internal_operation:
            return None

        if not isinstance(text, str) or not text.strip():
            return None

        if not self._privacy.can_capture_clipboard(
            clipboard_opt_in_enabled=opt_in_enabled,
            clipboard_paused=paused,
            foreground_exe=foreground_exe,
        ):
            return None

        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(normalized) > MAX_SINGLE_CLIP_CHARS:
            normalized = normalized[:MAX_SINGLE_CLIP_CHARS]

        content_hash = self._hash_text(normalized)

        with self._lock:
            now_dt, now_iso = self._next_monotonic_dt_and_iso()
            existing = self._storage.query_one(
                "SELECT * FROM clipboard_items WHERE content_hash = ? LIMIT 1;",
                (content_hash,),
            )
            if existing is not None:
                item_id = int(existing["id"])
                self._storage.execute(
                    "UPDATE clipboard_items SET updated_at = ?, source_app = COALESCE(NULLIF(?, ''), source_app) "
                    "WHERE id = ?;",
                    (now_iso, foreground_exe.lower(), item_id),
                )
                self._last_captured_hash = content_hash
                updated_row = self._storage.query_one(
                    "SELECT * FROM clipboard_items WHERE id = ?;",
                    (item_id,),
                )
                return self._row_to_entry(updated_row) if updated_row else None

            category = classify_clipboard_text(normalized)
            cur = self._storage.execute(
                """
                INSERT INTO clipboard_items(
                    content, content_hash, category, pinned, char_count, source_app, created_at, updated_at
                ) VALUES (?, ?, ?, 0, ?, ?, ?, ?);
                """,
                (
                    normalized,
                    content_hash,
                    category,
                    len(normalized),
                    foreground_exe.lower(),
                    now_iso,
                    now_iso,
                ),
            )
            new_id = int(cur.lastrowid)
            self._last_captured_hash = content_hash

            self.purge_expired_items(retention_days=retention_days)
            self.enforce_max_items(max_items=max_items)

            inserted = self._storage.query_one(
                "SELECT * FROM clipboard_items WHERE id = ?;",
                (new_id,),
            )
            return self._row_to_entry(inserted) if inserted else None

    # ------------------------------------------------------------------
    # Truy vấn, Tìm kiếm, Ghim & Xóa
    # ------------------------------------------------------------------

    def list_items(
        self,
        query: str = "",
        category_filter: str = "all",
        limit: int = 300,
    ) -> List[ClipboardEntry]:
        q = (query or "").strip().lower()
        cat = (category_filter or "all").strip().lower()

        clauses = []
        params: list = []

        if cat == "pinned":
            clauses.append("pinned = 1")
        elif cat and cat != "all":
            clauses.append("category = ?")
            params.append(cat)

        if q:
            clauses.append("(LOWER(content) LIKE ? OR LOWER(source_app) LIKE ?)")
            like_pat = f"%{q}%"
            params.extend([like_pat, like_pat])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, int(limit)))

        rows = self._storage.query_all(
            f"""
            SELECT * FROM clipboard_items
            {where_sql}
            ORDER BY pinned DESC, updated_at DESC, id DESC
            LIMIT ?;
            """,
            tuple(params),
        )
        return [self._row_to_entry(r) for r in rows]

    def get_item(self, item_id: int) -> Optional[ClipboardEntry]:
        row = self._storage.query_one(
            "SELECT * FROM clipboard_items WHERE id = ?;",
            (int(item_id),),
        )
        return self._row_to_entry(row) if row else None

    def set_pinned(self, item_id: int, pinned: bool) -> bool:
        cur = self._storage.execute(
            "UPDATE clipboard_items SET pinned = ? WHERE id = ?;",
            (1 if pinned else 0, int(item_id)),
        )
        return cur.rowcount > 0

    def toggle_pinned(self, item_id: int) -> Optional[bool]:
        item = self.get_item(item_id)
        if item is None:
            return None
        new_state = not item.pinned
        self.set_pinned(item_id, new_state)
        return new_state

    def set_category(self, item_id: int, category: str) -> bool:
        valid_keys = {k for k, _ in CLIPBOARD_CATEGORIES if k not in ("all", "pinned")}
        cat = category if category in valid_keys else "general"
        cur = self._storage.execute(
            "UPDATE clipboard_items SET category = ? WHERE id = ?;",
            (cat, int(item_id)),
        )
        return cur.rowcount > 0

    def delete_item(self, item_id: int) -> bool:
        cur = self._storage.execute(
            "DELETE FROM clipboard_items WHERE id = ?;",
            (int(item_id),),
        )
        return cur.rowcount > 0

    def clear_all(self, keep_pinned: bool = False) -> int:
        if keep_pinned:
            cur = self._storage.execute("DELETE FROM clipboard_items WHERE pinned = 0;")
        else:
            cur = self._storage.execute("DELETE FROM clipboard_items;")
        self._last_captured_hash = ""
        if self._log:
            self._log.info(
                f"[Clipboard] Đã xóa lịch sử Clipboard ({'giữ mục ghim' if keep_pinned else 'toàn bộ'})."
            )
        return max(0, int(cur.rowcount))

    def count_items(self) -> int:
        row = self._storage.query_one("SELECT COUNT(*) AS cnt FROM clipboard_items;")
        return int(row["cnt"]) if row else 0

    # ------------------------------------------------------------------
    # Chính sách Giới hạn Dung lượng & Thời hạn Lưu trữ (TTL)
    # ------------------------------------------------------------------

    def enforce_max_items(self, max_items: int = 200) -> int:
        """Giữ tối đa `max_items` bản ghi không ghim mới nhất; các mục ghim luôn được giữ lại."""
        limit = max(1, int(max_items))
        cur = self._storage.execute(
            """
            DELETE FROM clipboard_items
            WHERE pinned = 0
              AND id NOT IN (
                  SELECT id FROM clipboard_items
                  WHERE pinned = 0
                  ORDER BY updated_at DESC, id DESC
                  LIMIT ?
              );
            """,
            (limit,),
        )
        return max(0, int(cur.rowcount))

    def purge_expired_items(self, retention_days: int = 30) -> int:
        """Tự động xóa các mục không ghim đã vượt quá số ngày lưu trữ."""
        days = max(1, int(retention_days))
        cutoff_iso = (self._now() - timedelta(days=days)).isoformat(timespec="microseconds")
        cur = self._storage.execute(
            "DELETE FROM clipboard_items WHERE pinned = 0 AND updated_at < ?;",
            (cutoff_iso,),
        )
        return max(0, int(cur.rowcount))
