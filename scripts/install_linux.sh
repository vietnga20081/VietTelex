#!/usr/bin/env bash
# Trình cài đặt VietTelex 2.0 cấp độ người dùng trên Linux (~/.local/opt/VietTelex)
# Hỗ trợ cả bản đóng gói ELF Portable lẫn bản chạy từ mã nguồn Python.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "${SCRIPT_DIR}/VietTelex" || -f "${SCRIPT_DIR}/main.py" ]]; then
    SRC_ROOT="${SCRIPT_DIR}"
else
    SRC_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
fi

INSTALL_DIR="${HOME}/.local/opt/VietTelex"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/autostart"

echo "===================================================================="
echo "[VietTelex] Bắt đầu cài đặt VietTelex 2.0 cho Linux (User-mode)..."
echo "===================================================================="

mkdir -p "${INSTALL_DIR}" "${BIN_DIR}" "${APPS_DIR}" "${ICON_DIR}" "${AUTOSTART_DIR}"

if [[ -f "${SRC_ROOT}/VietTelex" ]]; then
    echo "[VietTelex] Phát hiện bản thực thi độc lập ELF — đang sao chép vào ${INSTALL_DIR}..."
    rm -rf "${INSTALL_DIR:?}/"*
    cp -a "${SRC_ROOT}/." "${INSTALL_DIR}/"
    rm -f "${INSTALL_DIR}/portable.flag"
    chmod +x "${INSTALL_DIR}/VietTelex"
    EXEC_CMD="\"${INSTALL_DIR}/VietTelex\""
elif [[ -f "${SRC_ROOT}/main.py" ]]; then
    echo "[VietTelex] Phát hiện mã nguồn Python — đang thiết lập môi trường ảo tại ${INSTALL_DIR}/.venv..."
    cp -a "${SRC_ROOT}/." "${INSTALL_DIR}/"
    python3 -m venv "${INSTALL_DIR}/.venv"
    "${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
    "${INSTALL_DIR}/.venv/bin/pip" install -r "${INSTALL_DIR}/requirements.txt"
    cat > "${INSTALL_DIR}/viettelex-runner.sh" <<EOF
#!/usr/bin/env bash
exec "${INSTALL_DIR}/.venv/bin/python" "${INSTALL_DIR}/main.py" "\$@"
EOF
    chmod +x "${INSTALL_DIR}/viettelex-runner.sh"
    EXEC_CMD="\"${INSTALL_DIR}/viettelex-runner.sh\""
else
    echo "[Lỗi] Không tìm thấy tệp thực thi VietTelex hoặc main.py tại ${SRC_ROOT}" >&2
    exit 1
fi

# Tạo lệnh tắt ~/.local/bin/viettelex
cat > "${BIN_DIR}/viettelex" <<EOF
#!/usr/bin/env bash
exec ${EXEC_CMD} "\$@"
EOF
chmod +x "${BIN_DIR}/viettelex"

# Cài đặt biểu tượng ứng dụng
if [[ -f "${INSTALL_DIR}/assets/icons/viettelex.png" ]]; then
    cp -f "${INSTALL_DIR}/assets/icons/viettelex.png" "${ICON_DIR}/viettelex.png"
elif [[ -f "${INSTALL_DIR}/_internal/assets/icons/viettelex.png" ]]; then
    cp -f "${INSTALL_DIR}/_internal/assets/icons/viettelex.png" "${ICON_DIR}/viettelex.png"
fi

# Tạo mục menu ứng dụng chuẩn Freedesktop (.desktop)
DESKTOP_CONTENT="[Desktop Entry]
Type=Application
Name=VietTelex
GenericName=Vietnamese Input & Productivity Platform
Comment=Bộ gõ Tiếng Việt Telex thông minh & công cụ năng suất cho Linux
Exec=${EXEC_CMD}
Icon=viettelex
Terminal=false
Categories=Utility;TextTools;
StartupNotify=true
"

printf "%s" "${DESKTOP_CONTENT}" > "${APPS_DIR}/viettelex.desktop"
chmod +x "${APPS_DIR}/viettelex.desktop"

# Bật khởi động cùng Linux Desktop (XDG Autostart)
AUTOSTART_CONTENT="[Desktop Entry]
Type=Application
Name=VietTelex
Comment=Smart Vietnamese Input & Productivity Platform
Exec=${EXEC_CMD} --minimized
Icon=viettelex
Terminal=false
Categories=Utility;TextTools;
X-GNOME-Autostart-enabled=true
"
printf "%s" "${AUTOSTART_CONTENT}" > "${AUTOSTART_DIR}/viettelex.desktop"

if ! command -v xdotool >/dev/null 2>&1 && ! command -v wtype >/dev/null 2>&1; then
    echo "[Gợi ý] Để gõ Unicode mượt nhất trên Linux, bạn nên cài thêm công cụ hỗ trợ:"
    echo "  - X11 (Ubuntu/Debian/Mint): sudo apt install xdotool"
    echo "  - Wayland                 : sudo apt install wtype"
fi

echo "===================================================================="
echo "[VietTelex] Cài đặt hoàn tất!"
echo "  - Khởi chạy từ Terminal : ${BIN_DIR}/viettelex"
echo "  - Hoặc mở 'VietTelex' trực tiếp từ Menu ứng dụng Linux."
echo "===================================================================="
