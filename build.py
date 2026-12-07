# -*- coding: utf-8 -*-
"""
Script đóng gói ứng dụng VietTelex và Bộ cài đặt tự động `VietTelex_Setup.exe`.

Sản phẩm đầu ra:
  1. `dist/VietTelex/VietTelex.exe`   : Bản ứng dụng độc lập (one-folder, không hiện CMD).
  2. `dist/VietTelex_Setup.exe`       : File cài đặt 1 chạm duy nhất cho người dùng tải về:
       - Tự động giải nén vào `%APPDATA%\\VietTelex\\app\\`
       - Tạo shortcut `VietTelex.lnk` ngoài màn hình Desktop
       - Luôn bật chế độ Khởi động cùng Windows (`HKCU\\...\\Run`)
       - Tự động mở `VietTelex.exe` ngay sau khi cài xong

Cách dùng:
  python build.py                     # Đóng gói cả bản ứng dụng + bộ cài đặt VietTelex_Setup.exe
  python build.py --app-only          # Chỉ đóng gói dist/VietTelex/VietTelex.exe
  python build.py --portable          # Kèm thêm portable.flag cho thư mục dist/VietTelex/
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from installer import PAYLOAD_ARCHIVE_NAME, stop_running_viettelex
from viettelex_app import APP_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent
ICON_PATH = PROJECT_ROOT / "assets" / "icons" / "viettelex.ico"
STYLES_DIR = PROJECT_ROOT / "ui" / "styles"
ICONS_DIR = PROJECT_ROOT / "assets" / "icons"

EXCLUDED_MODULES = [
    "PyQt6",
    "PyQt5",
    "tkinter",
    "pytest",
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "sklearn",
    "streamlit",
    "playwright",
    "pygame",
    "PIL",
    "cv2",
    "torch",
]


def ensure_icon_exists() -> None:
    if ICON_PATH.exists():
        return
    print("[Build] Chưa thấy viettelex.ico — đang tự động tạo từ bộ vẽ vector...")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    from ui.icon_factory import create_app_logo_pixmap

    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    _app = QApplication.instance() or QApplication([])
    px = create_app_logo_pixmap(256, active=True)
    try:
        import io
        from PIL import Image

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        px.save(buf, "PNG")
        img = Image.open(io.BytesIO(bytes(buf.data())))
        img.save(
            str(ICON_PATH),
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    except Exception:
        px.save(str(ICONS_DIR / "viettelex.png"), "PNG")


def create_payload_zip(bundle_dir: Path, output_zip: Path) -> Path:
    """Nén toàn bộ thư mục ứng dụng `dist/VietTelex/` thành `VietTelex_payload.zip`."""
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    if output_zip.exists():
        output_zip.unlink()

    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in bundle_dir.rglob("*"):
            rel = item.relative_to(bundle_dir)
            # Không đóng gói thư mục dữ liệu tạm hoặc portable.flag vào bộ cài chuẩn %APPDATA%
            if rel.parts[0] in ("data",) or rel.name == "portable.flag":
                continue
            if item.is_file():
                zf.write(item, arcname=str(rel))

    size_mb = output_zip.stat().st_size / (1024 * 1024)
    print(f"[Build] Đã đóng gói dữ liệu nén: {output_zip} ({size_mb:.2f} MB)")
    return output_zip


def create_portable_package_zip(bundle_dir: Path, dist_dir: Path) -> Path:
    """Đóng gói bản Portable hoàn chỉnh `dist/VietTelex_<version>_Portable.zip` kèm `portable.flag`."""
    portable_zip = dist_dir / f"VietTelex_{APP_VERSION}_Portable.zip"
    if portable_zip.exists():
        portable_zip.unlink()

    with zipfile.ZipFile(portable_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in bundle_dir.rglob("*"):
            rel = item.relative_to(bundle_dir)
            if rel.parts[0] in ("data",):
                continue
            if item.is_file():
                zf.write(item, arcname=str(Path("VietTelex") / rel))
        zf.writestr("VietTelex/portable.flag", "portable=1\n")

    size_mb = portable_zip.stat().st_size / (1024 * 1024)
    print(f"[Build] Đã tạo gói Portable: {portable_zip} ({size_mb:.2f} MB)")
    return portable_zip


def build_installer_exe(payload_zip: Path, dist_dir: Path, work_dir: Path) -> int:
    """Biên dịch `installer.py` + `VietTelex_payload.zip` thành 1 file `VietTelex_Setup.exe`."""
    installer_work = work_dir / "installer_work"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "VietTelex_Setup",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(installer_work),
        "--specpath",
        str(work_dir),
        "--add-data",
        f"{payload_zip};.",
    ]

    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])

    # Bộ cài chỉ dùng thư viện chuẩn của Python nên loại trừ cả PySide6 để siêu nhẹ & khởi chạy tức thì
    for mod in EXCLUDED_MODULES + ["PySide6", "shiboken6", "pynput"]:
        cmd.extend(["--exclude-module", mod])

    cmd.append(str(PROJECT_ROOT / "installer.py"))

    print("=" * 68)
    print("[Build] Đang đóng gói trình cài đặt độc lập VietTelex_Setup.exe...")
    print("=" * 68)
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if res.returncode != 0:
        print(f"[Build] Đóng gói VietTelex_Setup.exe THẤT BẠI (mã {res.returncode}).")
        return res.returncode

    setup_exe = dist_dir / "VietTelex_Setup.exe"
    if not setup_exe.exists():
        print(f"[Build] Không tìm thấy file bộ cài: {setup_exe}")
        return 1

    size_mb = setup_exe.stat().st_size / (1024 * 1024)
    print("=" * 68)
    print(f"[Build] HOÀN TẤT BỘ CÀI ĐẶT: {setup_exe} ({size_mb:.2f} MB)")
    print("=" * 68)
    return 0


def run_build(onefile_app: bool = False, make_portable: bool = False, build_installer: bool = True) -> int:
    stop_running_viettelex()
    ensure_icon_exists()

    dist_dir = PROJECT_ROOT / "dist"
    work_dir = PROJECT_ROOT / "build"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        "VietTelex",
        "--noconsole",
        "--onedir" if not onefile_app else "--onefile",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir / "app_work"),
        "--specpath",
        str(work_dir),
        "--add-data",
        f"{STYLES_DIR};ui/styles",
        "--add-data",
        f"{ICONS_DIR};assets/icons",
        "--hidden-import",
        "telex_engine",
        "--hidden-import",
        "sqlite3",
        "--hidden-import",
        "_sqlite3",
        "--hidden-import",
        "pynput.keyboard._win32",
        "--hidden-import",
        "pynput.mouse._win32",
        "--hidden-import",
        "pynput._util.win32",
    ]

    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])

    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])

    cmd.append(str(PROJECT_ROOT / "main.py"))

    print("=" * 68)
    print(f"[Build] Bắt đầu đóng gói ứng dụng VietTelex ({'one-file' if onefile_app else 'one-folder'})...")
    print("=" * 68)

    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if result.returncode != 0:
        print(f"[Build] Đóng gói ứng dụng THẤT BẠI (mã lỗi {result.returncode}).")
        return result.returncode

    if onefile_app:
        exe_target = dist_dir / "VietTelex.exe"
    else:
        bundle_dir = dist_dir / "VietTelex"
        exe_target = bundle_dir / "VietTelex.exe"
        readme_src = PROJECT_ROOT / "README.md"
        if readme_src.exists():
            shutil.copy2(readme_src, bundle_dir / "README.md")

        if build_installer:
            payload_zip = create_payload_zip(bundle_dir, work_dir / PAYLOAD_ARCHIVE_NAME)
            rc = build_installer_exe(payload_zip, dist_dir, work_dir)
            if rc != 0:
                return rc
            create_portable_package_zip(bundle_dir, dist_dir)

        if make_portable:
            (bundle_dir / "portable.flag").write_text("portable=1\n", encoding="utf-8")
            (bundle_dir / "data" / "config").mkdir(parents=True, exist_ok=True)
            (bundle_dir / "data" / "logs").mkdir(parents=True, exist_ok=True)

    if not exe_target.exists():
        print(f"[Build] Không tìm thấy file đầu ra mong đợi: {exe_target}")
        return 1

    size_mb = exe_target.stat().st_size / (1024 * 1024)
    print(f"[Build] Ứng dụng chính sẵn sàng: {exe_target} ({size_mb:.2f} MB)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Đóng gói VietTelex & Bộ cài đặt VietTelex_Setup.exe")
    parser.add_argument("--onefile", action="store_true", help="Đóng gói ứng dụng dạng 1 file VietTelex.exe")
    parser.add_argument("--app-only", action="store_true", help="Chỉ đóng gói ứng dụng, bỏ qua tạo VietTelex_Setup.exe")
    parser.add_argument("--portable", action="store_true", help="Tạo thêm portable.flag trong dist/VietTelex")
    args = parser.parse_args()
    return run_build(
        onefile_app=args.onefile,
        make_portable=args.portable,
        build_installer=(not args.app_only and not args.onefile),
    )


if __name__ == "__main__":
    sys.exit(main())
