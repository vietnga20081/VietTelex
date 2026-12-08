#!/usr/bin/env bash
# Gỡ cài đặt VietTelex 2.0 cấp độ người dùng trên Linux
set -euo pipefail

pkill -f "VietTelex" >/dev/null 2>&1 || true

rm -rf "${HOME}/.local/opt/VietTelex"
rm -f "${HOME}/.local/bin/viettelex"
rm -f "${HOME}/.local/share/applications/viettelex.desktop"
rm -f "${HOME}/.local/share/icons/hicolor/256x256/apps/viettelex.png"
rm -f "${XDG_CONFIG_HOME:-${HOME}/.config}/autostart/viettelex.desktop"

echo "[VietTelex] Đã gỡ cài đặt ứng dụng thành công."
echo "(Dữ liệu cá nhân tại ~/.config/VietTelex được giữ lại an toàn; xóa thủ công nếu bạn muốn dọn sạch hoàn toàn)."
