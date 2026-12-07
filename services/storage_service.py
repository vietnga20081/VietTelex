# -*- coding: utf-8 -*-
"""
Dịch vụ lưu trữ cục bộ (SQLite WAL + JSON nguyên tử + Sao lưu/Phục hồi) cho VietTelex 2.0.

Nguyên tắc thiết kế (Mục 7, 8 & 10 VIETTELEX_2_MASTER_PROMPT.md):
- Chỉ sử dụng `sqlite3` chuẩn có sẵn của Python (không cài thư viện nặng bên ngoài).
- Tuyệt đối KHÔNG gọi truy vấn SQLite từ bên trong callback `WH_KEYBOARD_LL`.
- Bảng `daily_metrics` chỉ lưu số đếm tổng hợp theo ngày, KHÔNG lưu nội dung phím gõ.
- Lưu trữ an toàn trong `%APPDATA%\\VietTelex` hoặc `./data` (khi chạy Portable).
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import sqlite3
import threading
from typing import Any, Dict, List, Optional
import zipfile

from services.logging_service import LoggingService, get_default_app_data_dir

CURRENT_SCHEMA_VERSION = 1


class StorageService:
    """Quản lý cơ sở dữ liệu SQLite cục bộ, tệp dữ liệu JSON và gói sao lưu ZIP."""

    DB_FILENAME = "viettelex.db"

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        logging_service: Optional[LoggingService] = None,
    ):
        self.base_dir = Path(base_dir) if base_dir is not None else get_default_app_data_dir()
        self.storage_dir = self.base_dir / "storage"
        self.config_dir = self.base_dir / "config"
        self.backup_dir = self.base_dir / "backups"

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

        self.db_path = self.storage_dir / self.DB_FILENAME
        self._log = logging_service
        self._db_lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None

        self._initialize_database()

    def _get_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(
                str(self.db_path),
                check_same_thread=False,
                timeout=10.0,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            self._conn = conn
        return self._conn

    def _initialize_database(self) -> None:
        with self._db_lock:
            conn = self._get_connection()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );
                """
            )
            cur = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations;")
            current_ver = int(cur.fetchone()[0])

            if current_ver < 1:
                self._apply_migration_v1(conn)
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                    (1, datetime.now().isoformat(timespec="seconds")),
                )
                conn.commit()
                if self._log:
                    self._log.info("Đã khởi tạo cơ sở dữ liệu cục bộ VietTelex 2.0 (Schema v1).")

    @staticmethod
    def _apply_migration_v1(conn: sqlite3.Connection) -> None:
        # Bảng lịch sử Clipboard cục bộ (chỉ hoạt động khi người dùng bật Opt-in)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS clipboard_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                pinned INTEGER NOT NULL DEFAULT 0,
                char_count INTEGER NOT NULL DEFAULT 0,
                source_app TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_clipboard_pinned_updated "
            "ON clipboard_items(pinned DESC, updated_at DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_clipboard_hash "
            "ON clipboard_items(content_hash);"
        )

        # Bảng thống kê năng suất tổng hợp theo ngày (TUYỆT ĐỐI không lưu nội dung phím gõ)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_metrics (
                metric_date TEXT PRIMARY KEY,
                active_seconds INTEGER NOT NULL DEFAULT 0,
                ime_transforms INTEGER NOT NULL DEFAULT 0,
                snippets_expanded INTEGER NOT NULL DEFAULT 0,
                clipboard_pastes INTEGER NOT NULL DEFAULT 0,
                text_ops INTEGER NOT NULL DEFAULT 0,
                chars_saved INTEGER NOT NULL DEFAULT 0
            );
            """
        )

    # ------------------------------------------------------------------
    # Thực thi truy vấn an toàn luồng cho các Service tầng trên
    # ------------------------------------------------------------------

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._db_lock:
            conn = self._get_connection()
            cur = conn.execute(sql, params)
            conn.commit()
            return cur

    def query_all(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        with self._db_lock:
            conn = self._get_connection()
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        with self._db_lock:
            conn = self._get_connection()
            cur = conn.execute(sql, params)
            row = cur.fetchone()
            return dict(row) if row is not None else None

    def get_schema_version(self) -> int:
        row = self.query_one("SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations;")
        return int(row["ver"]) if row else 0

    # ------------------------------------------------------------------
    # Lưu / Đọc nguyên tử các bộ sưu tập JSON (Snippets, App Profiles)
    # ------------------------------------------------------------------

    def read_json_file(self, filename: str, default_value: Any) -> Any:
        path = self.config_dir / filename
        if not path.exists():
            return default_value
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            if self._log:
                self._log.record_config_error(f"Lỗi đọc tệp dữ liệu '{filename}': {exc}")
            try:
                shutil.copy2(path, self.config_dir / f"{filename}.corrupt.bak")
            except OSError:
                pass
            return default_value

    def write_json_file(self, filename: str, payload: Any) -> bool:
        path = self.config_dir / filename
        tmp_path = self.config_dir / f"{filename}.tmp"
        try:
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            tmp_path.write_text(text, encoding="utf-8")
            tmp_path.replace(path)
            return True
        except OSError as exc:
            if self._log:
                self._log.record_config_error(f"Không thể ghi tệp dữ liệu '{filename}': {exc}")
            return False

    # ------------------------------------------------------------------
    # Sao lưu, Phục hồi & Xóa dữ liệu theo yêu cầu Quyền riêng tư
    # ------------------------------------------------------------------

    def create_backup_archive(self, destination_zip: Optional[Path] = None) -> Path:
        """Đóng gói cấu hình JSON và SQLite thành gói sao lưu ZIP an toàn."""
        if destination_zip is None:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            destination_zip = self.backup_dir / f"viettelex_backup_{stamp}.zip"
        else:
            destination_zip = Path(destination_zip)
            destination_zip.parent.mkdir(parents=True, exist_ok=True)

        temp_db_copy = self.backup_dir / "_snapshot_viettelex.db"
        with self._db_lock:
            src_conn = self._get_connection()
            dst_conn = sqlite3.connect(str(temp_db_copy))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()

        try:
            with zipfile.ZipFile(destination_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                if temp_db_copy.exists():
                    zf.write(temp_db_copy, arcname=f"storage/{self.DB_FILENAME}")
                for json_file in self.config_dir.glob("*.json"):
                    zf.write(json_file, arcname=f"config/{json_file.name}")
        finally:
            temp_db_copy.unlink(missing_ok=True)

        if self._log:
            self._log.info(f"Đã tạo bản sao lưu dữ liệu: {destination_zip.name}.")
        return destination_zip

    def restore_backup_archive(self, backup_zip: Path) -> bool:
        """Phục hồi cấu hình JSON và cơ sở dữ liệu từ gói sao lưu hợp lệ."""
        backup_zip = Path(backup_zip)
        if not backup_zip.exists():
            return False

        try:
            with zipfile.ZipFile(backup_zip, "r") as zf:
                names = zf.namelist()
                with self._db_lock:
                    self.close()
                    for member in names:
                        if member == f"storage/{self.DB_FILENAME}":
                            data = zf.read(member)
                            self.db_path.write_bytes(data)
                        elif member.startswith("config/") and member.endswith(".json"):
                            rel_name = Path(member).name
                            (self.config_dir / rel_name).write_bytes(zf.read(member))
                    self._initialize_database()
            if self._log:
                self._log.info(f"Đã phục hồi dữ liệu từ bản sao lưu: {backup_zip.name}.")
            return True
        except Exception as exc:
            if self._log:
                self._log.record_config_error(f"Phục hồi bản sao lưu thất bại: {exc}")
            self._initialize_database()
            return False

    def wipe_history_and_metrics(self, clear_clipboard: bool = True, clear_metrics: bool = True) -> None:
        """Xóa ngay lập tức lịch sử Clipboard và/hoặc dữ liệu thống kê tổng hợp."""
        with self._db_lock:
            conn = self._get_connection()
            if clear_clipboard:
                conn.execute("DELETE FROM clipboard_items;")
            if clear_metrics:
                conn.execute("DELETE FROM daily_metrics;")
            conn.commit()
            conn.execute("VACUUM;")
        if self._log:
            self._log.info("Đã xóa dữ liệu lịch sử cục bộ theo yêu cầu người dùng.")

    def is_healthy(self) -> bool:
        try:
            row = self.query_one("SELECT 1 AS ok;")
            return bool(row and row.get("ok") == 1)
        except Exception:
            return False

    def close(self) -> None:
        with self._db_lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
