# -*- coding: utf-8 -*-
"""
Bộ kiểm tra và nạp an toàn `telex_engine.py` (tương thích cả chế độ Python Source và PyInstaller EXE).
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
from typing import Optional, Tuple, Type

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def resolve_telex_buffer_class() -> Tuple[Optional[Type], str]:
    """
    Trả về `(TelexBufferClass, status_message)`.
    Tương thích hoàn toàn với cả `PyiFrozenImporter` khi đóng gói thành EXE.
    """
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    for mod_name in ("telex_engine", "core.telex_engine"):
        try:
            mod = importlib.import_module(mod_name)
            cls = getattr(mod, "TelexBuffer", None)
            if cls is not None:
                return cls, f"Đã nạp ({mod_name})"
            return None, f"Module '{mod_name}' không chứa lớp TelexBuffer"
        except ModuleNotFoundError:
            continue
        except Exception as exc:
            return None, f"Lỗi khi nạp '{mod_name}': {exc}"

    return None, "Thiếu file gốc telex_engine.py"
