#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  sudo ./scripts/setup_usb_wifi_8821cu.sh --ssid "<SSID>" --psk "<PSK>" [--iface wlan0]

What this script does:
  1. Verifies the 8821cu module is available
  2. Loads the module and enables auto-load on boot
  3. Creates /etc/wpa_supplicant/wpa_supplicant-<iface>.conf
  4. Installs /etc/systemd/system/wpa_supplicant@.service
  5. Adds DHCP lines for <iface> into /etc/network/interfaces
  6. Enables and starts wpa_supplicant@<iface>.service

Backups:
  Existing target files are backed up to:
    /var/backups/pyramid-usb-wifi/<timestamp>/
EOF
}

SSID=""
PSK=""
IFACE="wlan0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --ssid)
      SSID="${2:-}"
      shift 2
      ;;
    --psk)
      PSK="${2:-}"
      shift 2
      ;;
    --iface)
      IFACE="${2:-}"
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

if [[ -z "$SSID" || -z "$PSK" ]]; then
  echo "Error: --ssid and --psk are required." >&2
  usage
  exit 1
fi

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: run as root (sudo)." >&2
  exit 1
fi

if ! modinfo 8821cu >/dev/null 2>&1; then
  echo "Error: module '8821cu' is not available on this host." >&2
  echo "Install driver first (prebuilt .ko or DKMS), then rerun." >&2
  exit 1
fi

timestamp="$(date +%Y%m%d-%H%M%S)"
backup_dir="/var/backups/pyramid-usb-wifi/${timestamp}"
mkdir -p "${backup_dir}"

backup_if_exists() {
  local target="$1"
  if [[ -e "$target" ]]; then
    cp -a "$target" "${backup_dir}/"
  fi
}

backup_if_exists "/etc/modules-load.d/8821cu.conf"
backup_if_exists "/etc/systemd/system/wpa_supplicant@.service"
backup_if_exists "/etc/wpa_supplicant/wpa_supplicant-${IFACE}.conf"
backup_if_exists "/etc/network/interfaces"

apt-get install -y wpasupplicant rfkill iw

depmod -a
modprobe 8821cu
install -d -m 755 /etc/modules-load.d
printf '%s\n' "8821cu" > /etc/modules-load.d/8821cu.conf

install -d -m 755 /etc/wpa_supplicant
cat > "/etc/wpa_supplicant/wpa_supplicant-${IFACE}.conf" <<EOF
ctrl_interface=DIR=/var/run/wpa_supplicant
update_config=1

network={
  ssid="${SSID}"
  psk="${PSK}"
  key_mgmt=WPA-PSK
  scan_ssid=1
}
EOF
chmod 600 "/etc/wpa_supplicant/wpa_supplicant-${IFACE}.conf"

cat > /etc/systemd/system/wpa_supplicant@.service <<'EOF'
[Unit]
Description=WPA supplicant for %I
After=sys-subsystem-net-devices-%i.device
BindsTo=sys-subsystem-net-devices-%i.device
Wants=network-pre.target
Before=network-pre.target

[Service]
Type=simple
ExecStart=/sbin/wpa_supplicant -i %i -c /etc/wpa_supplicant/wpa_supplicant-%i.conf -D nl80211,wext
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

if ! grep -qE "^[[:space:]]*allow-hotplug[[:space:]]+${IFACE}[[:space:]]*$" /etc/network/interfaces 2>/dev/null; then
  printf '\n%s\n' "allow-hotplug ${IFACE}" >> /etc/network/interfaces
fi
if ! grep -qE "^[[:space:]]*iface[[:space:]]+${IFACE}[[:space:]]+inet[[:space:]]+dhcp[[:space:]]*$" /etc/network/interfaces 2>/dev/null; then
  printf '%s\n' "iface ${IFACE} inet dhcp" >> /etc/network/interfaces
fi

systemctl daemon-reload
systemctl enable "wpa_supplicant@${IFACE}.service"
systemctl restart "wpa_supplicant@${IFACE}.service"

echo "Applied successfully."
echo "Backup dir: ${backup_dir}"
echo "Recommended checks:"
echo "  lsmod | grep 8821cu"
echo "  systemctl status wpa_supplicant@${IFACE}.service --no-pager"
echo "  iw dev"
echo "  ip -4 addr show ${IFACE}"
