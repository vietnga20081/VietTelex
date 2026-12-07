# -*- coding: utf-8 -*-
"""
Dịch vụ kiểm tra phiên bản mới tùy chọn cho VietTelex 2.0 (Mục 12 Master Prompt).

Nguyên tắc Privacy First:
- TUYỆT ĐỐI KHÔNG tự động kết nối Internet khi khởi động ứng dụng.
- Chỉ truy vấn GitHub Releases API khi người dùng chủ động nhấn nút kiểm tra.
- Không bao giờ tự động tải hoặc tự động cài đặt nếu chưa có sự đồng ý của người dùng.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Tuple
import urllib.request

from viettelex_app import APP_VERSION

GITHUB_RELEASES_API = "https://api.github.com/repos/vietnga20081/VietTelex/releases/latest"


def _parse_semver(ver: str) -> Tuple[int, ...]:
    cleaned = (ver or "").strip().lstrip("vV")
    parts = []
    for token in cleaned.split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return _parse_semver(latest) > _parse_semver(current)


@dataclass(frozen=True)
class UpdateCheckResult:
    checked_ok: bool
    has_update: bool
    current_version: str
    latest_version: str
    release_url: str
    message: str


def check_for_updates_manual(timeout: float = 6.0) -> UpdateCheckResult:
    """Truy vấn thủ công phiên bản mới nhất trên GitHub Releases khi người dùng yêu cầu."""
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": f"VietTelex/{APP_VERSION}"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        tag = str(payload.get("tag_name") or APP_VERSION).lstrip("vV")
        html_url = str(payload.get("html_url") or "https://github.com/vietnga20081/VietTelex/releases")
        newer = is_newer_version(tag, APP_VERSION)
        msg = (
            f"Đã có phiên bản mới v{tag} (hiện tại v{APP_VERSION})."
            if newer
            else f"Bạn đang sử dụng phiên bản mới nhất (v{APP_VERSION})."
        )
        return UpdateCheckResult(
            checked_ok=True,
            has_update=newer,
            current_version=APP_VERSION,
            latest_version=tag,
            release_url=html_url,
            message=msg,
        )
    except Exception as exc:
        return UpdateCheckResult(
            checked_ok=False,
            has_update=False,
            current_version=APP_VERSION,
            latest_version=APP_VERSION,
            release_url="https://github.com/vietnga20081/VietTelex/releases",
            message=f"Không thể kiểm tra bản cập nhật (chế độ Offline): {exc}",
        )
