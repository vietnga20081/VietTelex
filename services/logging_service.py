# -*- coding: utf-8 -*-
"""
Dịch vụ nhật ký và theo dõi chẩn đoán hệ thống cho VietTelex.

Nguyên tắc bảo mật bắt buộc (Mục 5.4 & 12 Master Prompt):
- TUYỆT ĐỐI KHÔNG ghi lại ký tự, từ ngữ hoặc nội dung người dùng đang nhập.
- Chỉ ghi nhận sự kiện trạng thái hệ thống, cấu hình, vòng đời và lỗi kỹ thuật.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys
import threading
from typing import Deque, List, Optional


def _get_runtime_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_default_app_data_dir(force_portable: bool = False) -> Path:
    """
    Trả về thư mục lưu cấu hình & nhật ký của VietTelex:
    - Nếu bật chế độ Portable (`--portable` hoặc có file `portable.flag` cạnh EXE)
      VÀ thư mục chạy có quyền ghi -> dùng `<thư_mục_ứng_dụng>/data/`.
    - Mặc định (hoặc khi đặt trong thư mục không có quyền ghi như Program Files)
      -> dùng `%APPDATA%/VietTelex/`.
    """
    runtime_root = _get_runtime_root()
    is_portable_requested = force_portable or (runtime_root / "portable.flag").exists()

    if is_portable_requested:
        portable_dir = runtime_root / "data"
        try:
            portable_dir.mkdir(parents=True, exist_ok=True)
            probe = portable_dir / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return portable_dir
        except OSError:
            # Không có quyền ghi tại thư mục cài đặt -> tự động chuyển an toàn về %APPDATA%
            pass

    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "VietTelex"

    if sys.platform.startswith("linux"):
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME")
        if xdg_cfg:
            return Path(xdg_cfg) / "VietTelex"
        return Path.home() / ".config" / "VietTelex"

    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "VietTelex"
    return Path.home() / ".viettelex"


@dataclass(frozen=True)
class DiagnosticCounters:
    hook_errors: int = 0
    config_errors: int = 0
    unicode_errors: int = 0


class PrivacyRedactionFilter(logging.Filter):
    """
    Bộ lọc bảo vệ quyền riêng tư: ngăn chặn vô tình đưa các trường nhạy cảm
    như raw_text / typed_text / insert_text vào bản ghi log.
    """

    _SENSITIVE_PATTERN = re.compile(
        r"(insert_text|typed_text|raw_input|keystroke|snippet_body|clipboard_text|assistant_input|expanded_text)\s*=\s*['\"].*?['\"]",
        re.IGNORECASE,
    )

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if self._SENSITIVE_PATTERN.search(msg):
            record.msg = self._SENSITIVE_PATTERN.sub(r"\1='[REDACTED]'", msg)
            record.args = ()
        return True


class LoggingService:
    """Quản lý ghi file log xoay vòng, bộ đệm hiển thị UI và bộ đếm lỗi chẩn đoán."""

    LOG_FILENAME = "viettelex.log"
    MAX_BYTES = 1 * 1024 * 1024  # 1 MB mỗi file
    BACKUP_COUNT = 5

    def __init__(self, log_dir: Optional[Path] = None, max_memory_entries: int = 300):
        self.log_dir = Path(log_dir) if log_dir is not None else (get_default_app_data_dir() / "logs")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / self.LOG_FILENAME

        self._lock = threading.Lock()
        self._entries: Deque[str] = deque(maxlen=max_memory_entries)
        self._hook_errors = 0
        self._config_errors = 0
        self._unicode_errors = 0

        self.logger = logging.getLogger(f"viettelex.{id(self)}")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False

        self._privacy_filter = PrivacyRedactionFilter()
        self._formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-7s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        self._file_handler: Optional[RotatingFileHandler] = None
        self._setup_handlers()

    def _setup_handlers(self) -> None:
        for h in list(self.logger.handlers):
            self.logger.removeHandler(h)
            h.close()

        file_handler = RotatingFileHandler(
            self.log_file,
            maxBytes=self.MAX_BYTES,
            backupCount=self.BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(self._formatter)
        file_handler.addFilter(self._privacy_filter)
        self.logger.addHandler(file_handler)
        self._file_handler = file_handler

        mem_handler = _MemoryRingHandler(self._append_entry, self._formatter)
        mem_handler.addFilter(self._privacy_filter)
        self.logger.addHandler(mem_handler)

    def _append_entry(self, formatted_line: str) -> None:
        with self._lock:
            self._entries.append(formatted_line)

    # ------------------------------------------------------------------
    # Ghi log chuẩn & phân loại lỗi chẩn đoán
    # ------------------------------------------------------------------

    def info(self, message: str) -> None:
        self.logger.info(message)

    def warning(self, message: str) -> None:
        self.logger.warning(message)

    def error(self, message: str, category: Optional[str] = None) -> None:
        with self._lock:
            if category == "hook":
                self._hook_errors += 1
            elif category == "config":
                self._config_errors += 1
            elif category == "unicode":
                self._unicode_errors += 1
        self.logger.error(message)

    def record_hook_error(self, detail: str) -> None:
        self.error(f"[KeyboardHook] {detail}", category="hook")

    def record_config_error(self, detail: str) -> None:
        self.error(f"[Config] {detail}", category="config")

    def record_unicode_error(self, detail: str) -> None:
        self.error(f"[UnicodeSend] {detail}", category="unicode")

    # ------------------------------------------------------------------
    # Truy xuất dữ liệu cho trang Diagnostics
    # ------------------------------------------------------------------

    def get_counters(self) -> DiagnosticCounters:
        with self._lock:
            return DiagnosticCounters(
                hook_errors=self._hook_errors,
                config_errors=self._config_errors,
                unicode_errors=self._unicode_errors,
            )

    def get_recent_entries(self, limit: int = 200) -> List[str]:
        with self._lock:
            items = list(self._entries)
        if items:
            return items[-limit:]
        # Nếu mới khởi tạo, nạp thêm các dòng cuối từ file log hiện có (nếu có)
        if self.log_file.exists():
            try:
                lines = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
                return lines[-limit:]
            except OSError:
                return []
        return []

    def cleanup_old_logs(self, max_age_days: int = 7, clear_current: bool = True) -> int:
        """
        Xóa các file log xoay vòng cũ (.log.1, .log.2, ...) hoặc quá hạn lưu trữ,
        đồng thời làm sạch log cũ theo thao tác của người dùng.
        Trả về số lượng file/mục đã dọn dẹp.
        """
        removed_count = 0
        cutoff = datetime.now() - timedelta(days=max_age_days)

        for path in self.log_dir.glob(f"{self.LOG_FILENAME}.*"):
            try:
                mtime = datetime.fromtimestamp(path.stat().st_mtime)
                if max_age_days <= 0 or mtime <= cutoff or clear_current:
                    path.unlink()
                    removed_count += 1
            except OSError:
                continue

        if clear_current and self.log_file.exists():
            try:
                if self._file_handler is not None:
                    self.logger.removeHandler(self._file_handler)
                    self._file_handler.close()
                    self._file_handler = None
                self.log_file.write_text("", encoding="utf-8")
                with self._lock:
                    self._entries.clear()
                self._setup_handlers()
                removed_count += 1
                self.info("Đã dọn dẹp nhật ký cũ theo chính sách lưu trữ.")
            except OSError as exc:
                self._setup_handlers()
                self.warning(f"Không thể làm trống file nhật ký hiện tại: {exc}")

        return removed_count

    def close(self) -> None:
        for h in list(self.logger.handlers):
            self.logger.removeHandler(h)
            h.close()


class _MemoryRingHandler(logging.Handler):
    def __init__(self, sink_callback, formatter: logging.Formatter):
        super().__init__()
        self._sink = sink_callback
        self.setFormatter(formatter)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._sink(self.format(record))
        except Exception:
            self.handleError(record)
