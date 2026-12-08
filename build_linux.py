# -*- coding: utf-8 -*-
"""
Script đóng gói ứng dụng VietTelex 2.0 cho hệ điều hành Linux (`build_linux.py`).

Tạo phẩm đầu ra trên máy Linux / GitHub Actions Ubuntu CI:
  1. `dist/VietTelex/VietTelex`                               : Bản thực thi ELF độc lập (one-folder).
  2. `dist/VietTelex-<version>-linux-<arch>-portable.tar.gz`  : Gói Portable giải nén chạy ngay kèm `portable.flag` & `install_linux.sh`.
  3. `dist/viettelex_<version>_<deb_arch>.deb`                : Gói cài đặt chuẩn Debian / Ubuntu / Linux Mint (nếu máy có `dpkg-deb`).

Cách dùng trên Linux:
  python3 build_linux.py
  python3 build_linux.py --skip-deb
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tarfile

from viettelex_app import APP_NAME, APP_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent
STYLES_DIR = PROJECT_ROOT / "ui" / "styles"
ICONS_DIR = PROJECT_ROOT / "assets" / "icons"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
PNG_ICON_PATH = ICONS_DIR / "viettelex.png"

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


def ensure_png_icon_exists() -> None:
    if PNG_ICON_PATH.exists():
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from ui.icon_factory import create_app_logo_pixmap

    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    _app = QApplication.instance() or QApplication([])
    px = create_app_logo_pixmap(256, active=True)
    px.save(str(PNG_ICON_PATH), "PNG")


def _mark_executable(path: Path) -> None:
    if path.exists():
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def build_linux_bundle(dist_dir: Path, work_dir: Path) -> Path:
    ensure_png_icon_exists()
    sep = os.pathsep

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--onedir",
        "--name",
        APP_NAME,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir / "app_work"),
        "--specpath",
        str(work_dir),
        "--add-data",
        f"{STYLES_DIR}{sep}ui/styles",
        "--add-data",
        f"{ICONS_DIR}{sep}assets/icons",
        "--hidden-import",
        "telex_engine",
        "--hidden-import",
        "sqlite3",
        "--hidden-import",
        "_sqlite3",
        "--hidden-import",
        "pynput.keyboard._xorg",
        "--hidden-import",
        "pynput.mouse._xorg",
    ]

    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])

    cmd.append(str(PROJECT_ROOT / "main.py"))

    print("====================================================================")
    print("[Build-Linux] Đang biên dịch gói thực thi ELF VietTelex bằng PyInstaller...")
    print("====================================================================")
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller thất bại với mã lỗi {res.returncode}")

    bundle_dir = dist_dir / APP_NAME
    exe_file = bundle_dir / APP_NAME
    _mark_executable(exe_file)

    readme = PROJECT_ROOT / "README.md"
    if readme.exists():
        shutil.copy2(readme, bundle_dir / "README.md")

    for script_name in ("install_linux.sh", "uninstall_linux.sh"):
        src_script = SCRIPTS_DIR / script_name
        if src_script.exists():
            dst_script = bundle_dir / script_name
            shutil.copy2(src_script, dst_script)
            _mark_executable(dst_script)

    return bundle_dir


def create_portable_tar_gz(bundle_dir: Path, dist_dir: Path) -> Path:
    arch = platform.machine().lower() or "x86_64"
    tar_path = dist_dir / f"VietTelex-{APP_VERSION}-linux-{arch}-portable.tar.gz"
    if tar_path.exists():
        tar_path.unlink()

    flag_file = bundle_dir / "portable.flag"
    flag_file.write_text("portable=1\n", encoding="utf-8")

    try:
        with tarfile.open(tar_path, "w:gz") as tf:
            tf.add(bundle_dir, arcname=APP_NAME)
    finally:
        flag_file.unlink(missing_ok=True)

    size_mb = tar_path.stat().st_size / (1024 * 1024)
    print(f"[Build-Linux] Đã tạo gói Portable: {tar_path} ({size_mb:.2f} MB)")
    return tar_path


def create_deb_package(bundle_dir: Path, dist_dir: Path, work_dir: Path) -> Path | None:
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        print("[Build-Linux] Bỏ qua đóng gói .deb (không tìm thấy công cụ dpkg-deb).")
        return None

    machine = platform.machine().lower()
    deb_arch = "amd64" if machine in ("x86_64", "amd64") else ("arm64" if machine in ("aarch64", "arm64") else machine)
    deb_root = work_dir / f"deb_stage_{deb_arch}"
    if deb_root.exists():
        shutil.rmtree(deb_root)

    opt_app = deb_root / "opt" / APP_NAME
    usr_bin = deb_root / "usr" / "bin"
    apps_dir = deb_root / "usr" / "share" / "applications"
    icons_dir = deb_root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    debian_dir = deb_root / "DEBIAN"

    for d in (opt_app.parent, usr_bin, apps_dir, icons_dir, debian_dir):
        d.mkdir(parents=True, exist_ok=True)

    shutil.copytree(bundle_dir, opt_app)
    (opt_app / "portable.flag").unlink(missing_ok=True)
    _mark_executable(opt_app / APP_NAME)

    # Tạo wrapper /usr/bin/viettelex
    launcher = usr_bin / "viettelex"
    launcher.write_text(
        "#!/usr/bin/env bash\nexec /opt/VietTelex/VietTelex \"$@\"\n",
        encoding="utf-8",
    )
    _mark_executable(launcher)

    if PNG_ICON_PATH.exists():
        shutil.copy2(PNG_ICON_PATH, icons_dir / "viettelex.png")

    desktop_entry = apps_dir / "viettelex.desktop"
    desktop_entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=VietTelex\n"
        "GenericName=Vietnamese Input & Productivity Platform\n"
        "Comment=Smart Vietnamese Input & Productivity Platform for Linux\n"
        "Exec=/opt/VietTelex/VietTelex\n"
        "Icon=viettelex\n"
        "Terminal=false\n"
        "Categories=Utility;TextTools;\n"
        "StartupNotify=true\n",
        encoding="utf-8",
    )

    installed_kb = sum(f.stat().st_size for f in opt_app.rglob("*") if f.is_file()) // 1024
    control_file = debian_dir / "control"
    control_file.write_text(
        f"Package: viettelex\n"
        f"Version: {APP_VERSION}\n"
        f"Section: utils\n"
        f"Priority: optional\n"
        f"Architecture: {deb_arch}\n"
        f"Installed-Size: {installed_kb}\n"
        f"Depends: libxcb-cursor0 | libxcb1, libx11-6, libglib2.0-0\n"
        f"Recommends: xdotool, wtype\n"
        f"Maintainer: VietPR <support@viettelex.local>\n"
        f"Description: VietTelex 2.0 - Smart Vietnamese Input & Productivity Platform\n"
        f" Offline-first Vietnamese Telex input method, Smart Text snippet studio,\n"
        f" opt-in Clipboard Intelligence, Smart App Profiles, and Writing Assistant.\n",
        encoding="utf-8",
    )

    deb_out = dist_dir / f"viettelex_{APP_VERSION}_{deb_arch}.deb"
    if deb_out.exists():
        deb_out.unlink()

    res = subprocess.run([dpkg_deb, "--build", "--root-owner-group", str(deb_root), str(deb_out)])
    if res.returncode != 0:
        raise RuntimeError(f"dpkg-deb thất bại với mã lỗi {res.returncode}")

    size_mb = deb_out.stat().st_size / (1024 * 1024)
    print(f"[Build-Linux] Đã đóng gói bộ cài Debian/Ubuntu: {deb_out} ({size_mb:.2f} MB)")
    return deb_out


def main() -> int:
    if not sys.platform.startswith("linux"):
        print(
            "[Build-Linux] Lưu ý: PyInstaller không hỗ trợ biên dịch chéo từ Windows sang ELF Linux.\n"
            "Hãy chạy `python3 build_linux.py` trên máy Linux hoặc để GitHub Actions (.github/workflows/build-release.yml) tự động biên dịch.",
            file=sys.stderr,
        )
        return 1

    parser = argparse.ArgumentParser(description="Đóng gói VietTelex 2.0 cho Linux (.tar.gz + .deb)")
    parser.add_argument("--skip-deb", action="store_true", help="Chỉ đóng gói .tar.gz Portable, bỏ qua gói .deb")
    args = parser.parse_args()

    dist_dir = PROJECT_ROOT / "dist"
    work_dir = PROJECT_ROOT / "build_linux"

    bundle_dir = build_linux_bundle(dist_dir=dist_dir, work_dir=work_dir)
    create_portable_tar_gz(bundle_dir=bundle_dir, dist_dir=dist_dir)
    if not args.skip_deb:
        create_deb_package(bundle_dir=bundle_dir, dist_dir=dist_dir, work_dir=work_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
