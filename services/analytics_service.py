# -*- coding: utf-8 -*-
"""
AnalyticsService – Thống kê năng suất sử dụng cục bộ theo chuẩn Privacy First (Mốc 6 - Module F).

Nguyên tắc bắt buộc (Mục 4 Module F & Mục 8 VIETTELEX_2_MASTER_PROMPT.md):
- TUYỆT ĐỐI KHÔNG ghi nhận ký tự, từ ngữ hay nội dung phím bấm (0% keylogger).
- Chỉ cộng dồn các bộ đếm số nguyên trong bộ nhớ RAM (O(1), không truy vấn SQLite trong Hook)
  và đồng bộ định kỳ xuống bảng tổng hợp theo ngày `daily_metrics`.
- Cho phép người dùng tắt hoàn toàn thống kê (`analytics_enabled = False`) và xóa sạch dữ liệu.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import threading
from typing import Callable, Dict, List, Optional

from services.storage_service import StorageService


@dataclass(frozen=True)
class ProductivitySummary:
    period_days: int
    active_seconds: int
    ime_transforms: int
    snippets_expanded: int
    clipboard_pastes: int
    text_ops: int
    chars_saved: int
    estimated_seconds_saved: int


@dataclass(frozen=True)
class DailyMetricPoint:
    metric_date: str
    total_actions: int
    ime_transforms: int
    snippets_expanded: int
    clipboard_pastes: int
    text_ops: int


class AnalyticsService:
    """Bộ đếm năng suất siêu nhẹ trong RAM kèm đồng bộ theo lô xuống SQLite `daily_metrics`."""

    def __init__(
        self,
        storage: StorageService,
        enabled: bool = True,
        today_provider: Optional[Callable[[], date]] = None,
    ):
        self._storage = storage
        self._enabled = bool(enabled)
        self._today_fn = today_provider or (lambda: datetime.now().date())

        self._lock = threading.Lock()
        # Bộ đệm cộng dồn trong RAM chưa flush xuống đĩa: date_iso -> dict counters
        self._pending: Dict[str, Dict[str, int]] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            if not self._enabled:
                self._pending.clear()

    def _add_delta(self, field: str, delta: int = 1, extra_chars_saved: int = 0) -> None:
        if delta <= 0 and extra_chars_saved <= 0:
            return
        with self._lock:
            if not self._enabled:
                return
            day_key = self._today_fn().isoformat()
            bucket = self._pending.get(day_key)
            if bucket is None:
                bucket = {
                    "active_seconds": 0,
                    "ime_transforms": 0,
                    "snippets_expanded": 0,
                    "clipboard_pastes": 0,
                    "text_ops": 0,
                    "chars_saved": 0,
                }
                self._pending[day_key] = bucket
            if delta > 0:
                bucket[field] = bucket.get(field, 0) + int(delta)
            if extra_chars_saved > 0:
                bucket["chars_saved"] = bucket.get("chars_saved", 0) + int(extra_chars_saved)

    # ------------------------------------------------------------------
    # Các hàm ghi nhận O(1) trong RAM (An toàn gọi từ mọi luồng, kể cả Hook)
    # ------------------------------------------------------------------

    def record_active_seconds(self, seconds: int = 1) -> None:
        self._add_delta("active_seconds", seconds)

    def record_ime_transform(self) -> None:
        self._add_delta("ime_transforms", 1)

    def record_snippet_expanded(self, trigger_len: int, expanded_len: int) -> None:
        saved = max(0, int(expanded_len) - int(trigger_len))
        self._add_delta("snippets_expanded", 1, extra_chars_saved=saved)

    def record_clipboard_paste(self, pasted_len: int = 10) -> None:
        saved = max(1, min(200, int(pasted_len) // 2))
        self._add_delta("clipboard_pastes", 1, extra_chars_saved=saved)

    def record_text_operation(self) -> None:
        self._add_delta("text_ops", 1, extra_chars_saved=15)

    # ------------------------------------------------------------------
    # Đồng bộ xuống SQLite & Truy vấn Báo cáo
    # ------------------------------------------------------------------

    def flush(self) -> None:
        """Ghi toàn bộ số đếm tạm trong RAM xuống bảng `daily_metrics` (chạy trên luồng nền/UI)."""
        with self._lock:
            if not self._pending:
                return
            snapshot = self._pending
            self._pending = {}

        for day_key, vals in snapshot.items():
            self._storage.execute(
                """
                INSERT INTO daily_metrics(
                    metric_date, active_seconds, ime_transforms, snippets_expanded,
                    clipboard_pastes, text_ops, chars_saved
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(metric_date) DO UPDATE SET
                    active_seconds = active_seconds + excluded.active_seconds,
                    ime_transforms = ime_transforms + excluded.ime_transforms,
                    snippets_expanded = snippets_expanded + excluded.snippets_expanded,
                    clipboard_pastes = clipboard_pastes + excluded.clipboard_pastes,
                    text_ops = text_ops + excluded.text_ops,
                    chars_saved = chars_saved + excluded.chars_saved;
                """,
                (
                    day_key,
                    vals["active_seconds"],
                    vals["ime_transforms"],
                    vals["snippets_expanded"],
                    vals["clipboard_pastes"],
                    vals["text_ops"],
                    vals["chars_saved"],
                ),
            )

    def get_summary(self, days: int = 7) -> ProductivitySummary:
        self.flush()
        span = max(1, int(days))
        cutoff = (self._today_fn() - timedelta(days=span - 1)).isoformat()

        row = self._storage.query_one(
            """
            SELECT
                COALESCE(SUM(active_seconds), 0) AS active_seconds,
                COALESCE(SUM(ime_transforms), 0) AS ime_transforms,
                COALESCE(SUM(snippets_expanded), 0) AS snippets_expanded,
                COALESCE(SUM(clipboard_pastes), 0) AS clipboard_pastes,
                COALESCE(SUM(text_ops), 0) AS text_ops,
                COALESCE(SUM(chars_saved), 0) AS chars_saved
            FROM daily_metrics
            WHERE metric_date >= ?;
            """,
            (cutoff,),
        )
        act_sec = int(row["active_seconds"]) if row else 0
        ime_cnt = int(row["ime_transforms"]) if row else 0
        snp_cnt = int(row["snippets_expanded"]) if row else 0
        clp_cnt = int(row["clipboard_pastes"]) if row else 0
        txt_cnt = int(row["text_ops"]) if row else 0
        chr_sav = int(row["chars_saved"]) if row else 0

        # Ước tính thời gian tiết kiệm dựa trên tốc độ gõ chuẩn ~5 ký tự/giây + thao tác chuyển đổi
        est_saved = int(round(chr_sav / 5.0 + snp_cnt * 1.5 + clp_cnt * 1.2 + txt_cnt * 3.0))

        return ProductivitySummary(
            period_days=span,
            active_seconds=act_sec,
            ime_transforms=ime_cnt,
            snippets_expanded=snp_cnt,
            clipboard_pastes=clp_cnt,
            text_ops=txt_cnt,
            chars_saved=chr_sav,
            estimated_seconds_saved=est_saved,
        )

    def get_daily_series(self, days: int = 7) -> List[DailyMetricPoint]:
        self.flush()
        span = max(1, int(days))
        today = self._today_fn()
        start_day = today - timedelta(days=span - 1)

        rows = self._storage.query_all(
            "SELECT * FROM daily_metrics WHERE metric_date >= ? ORDER BY metric_date ASC;",
            (start_day.isoformat(),),
        )
        by_date = {str(r["metric_date"]): r for r in rows}

        series: List[DailyMetricPoint] = []
        for offset in range(span):
            d_iso = (start_day + timedelta(days=offset)).isoformat()
            r = by_date.get(d_iso)
            if r is None:
                series.append(DailyMetricPoint(d_iso, 0, 0, 0, 0, 0))
            else:
                ime_c = int(r["ime_transforms"])
                snp_c = int(r["snippets_expanded"])
                clp_c = int(r["clipboard_pastes"])
                txt_c = int(r["text_ops"])
                total = ime_c + snp_c + clp_c + txt_c
                series.append(DailyMetricPoint(d_iso, total, ime_c, snp_c, clp_c, txt_c))
        return series

    def clear_all_metrics(self) -> None:
        with self._lock:
            self._pending.clear()
        self._storage.wipe_history_and_metrics(clear_clipboard=False, clear_metrics=True)
