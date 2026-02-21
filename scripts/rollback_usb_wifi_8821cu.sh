#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  sudo ./scripts/rollback_usb_wifi_8821cu.sh [--iface wlan0] [--backup-dir /var/backups/pyramid-usb-wifi/<timestamp>]

Default behavior:
  - Stops/disables wpa_supplicant@<iface>.service
  - Removes created config files
  - Removes added <iface> lines from /etc/network/interfaces
  - Unloads 8821cu module (if possible)
  - If --backup-dir is set, restores backed-up files from that directory
EOF
}

IFACE="wlan0"
BACKUP_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --iface)
      IFACE="${2:-}"
      shift 2
      ;;
    --backup-dir)
      BACKUP_DIR="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: run as root (sudo)." >&2
  exit 1
fi

systemctl disable --now "wpa_supplicant@${IFACE}.service" >/dev/null 2>&1 || true
systemctl daemon-reload

rm -f "/etc/wpa_supplicant/wpa_supplicant-${IFACE}.conf"
rm -f "/etc/systemd/system/wpa_supplicant@.service"
rm -f "/etc/modules-load.d/8821cu.conf"

if [[ -f /etc/network/interfaces ]]; then
  tmp_file="$(mktemp)"
  grep -vE "^[[:space:]]*(allow-hotplug ${IFACE}|iface ${IFACE} inet dhcp)[[:space:]]*$" /etc/network/interfaces > "${tmp_file}" || true
  mv "${tmp_file}" /etc/network/interfaces
fi

if lsmod | grep -q '^8821cu'; then
  modprobe -r 8821cu || true
fi

restore_if_present() {
  local base="$1"
  local target="$2"
  if [[ -n "${BACKUP_DIR}" && -e "${BACKUP_DIR}/${base}" ]]; then
    cp -a "${BACKUP_DIR}/${base}" "${target}"
    echo "Restored: ${target} (from ${BACKUP_DIR}/${base})"
  fi
}

restore_if_present "8821cu.conf" "/etc/modules-load.d/8821cu.conf"
restore_if_present "wpa_supplicant@.service" "/etc/systemd/system/wpa_supplicant@.service"
restore_if_present "wpa_supplicant-${IFACE}.conf" "/etc/wpa_supplicant/wpa_supplicant-${IFACE}.conf"
restore_if_present "interfaces" "/etc/network/interfaces"

systemctl daemon-reload
echo "Rollback finished."
echo "Recommended checks:"
echo "  systemctl status wpa_supplicant@${IFACE}.service --no-pager"
echo "  lsmod | grep 8821cu"
