# M5Stack AI Pyramid — USB Wi-Fi (RTL8821CU) Full Setup Guide

> **Reference**: This guide is based on the article by Takao (@mongonta555):
> [Enabling USB Wi-Fi on M5Stack AI Pyramid (WIP)](https://zenn.dev/mongonta/articles/2f72bc9da2bec7)
> The cross-compilation workflow described here extends and complements the original article.
> Huge thanks to Takao-san for sharing those key insights with the community!

---

## Verified Environment

| Item | Details |
|------|---------|
| Device | M5Stack AI Pyramid Pro |
| OS | Ubuntu 22.04.5 LTS (arm64) |
| Kernel | Linux 5.15.73 (Axera AX8850) |
| Wi-Fi Dongle Product Name | [TP-Link Archer T2UB Nano/A](https://www.tp-link.com/en/home-networking/adapter/archer-t2ub-nano/) |
| Wi-Fi Dongle | TP-Link Archer T2UB Nano/A (Realtek RTL8821CU) |
| USB ID | `0bda:c820` |
| Build Machine | Ubuntu 22.04 x86_64 |
| Driver Source | [morrownr/8821cu-20210916](https://github.com/morrownr/8821cu-20210916) |

---

## Overview

```
[1] Initial SSH connection over wired LAN
[2] Install Tailscale with userspace networking
[3] Prepare cross-compiler on build machine
[4] Download kernel source and prepare headers
[5] Build, transfer, and install 8821cu driver
[6] Run Wi-Fi setup script
[7] Reboot and verify
```

---

## Prerequisites

**Prepare the following before starting STEP 1.**

| Required | Notes |
|----------|-------|
| **Ethernet (LAN) cable** | **Wired LAN is required for the initial connection.** All access to the device must go over wired LAN until the Wi-Fi dongle setup is complete. Tailscale is not yet needed at this stage |
| **USB Wi-Fi dongle** | Must use an RTL8821CU-based adapter (e.g. TP-Link Archer T2UB Nano/A) |
| **Build machine** | An x86_64 Ubuntu PC or server (used for cross-compilation) |
| **Power adapter** | PD-capable DC 9V@3A (27W) or higher. The device will not start on DC 5V |

> **Note**: Do not unplug the Ethernet cable until Tailscale setup (STEP 2) is complete.

---

## STEP 1: Initial SSH Connection over Wired LAN

> **Official docs**: [AI Pyramid Quick Start](https://docs.m5stack.com/en/stackflow/ai_pyramid/getting_started)

On first boot, the device automatically obtains an IP address via DHCP on `eth1` (wired LAN).
**The IP address is shown on the OLED display on the front panel after boot.**

| Item | Value |
|------|-------|
| Default user | `root` |
| Default password | `123456` |
| Hostname | `m5stack-AI-Pyramid` |

```
ssh root@<PYRAMID_LAN_IP>
# Password: 123456
```

> **Security**: Change the default password immediately after first login:
> ```
> passwd
> ```

If the IP address is not visible on the OLED, check your router's DHCP lease table or scan the LAN:

```
nmap -sn <LAN_CIDR> | grep -A1 "M5"
# e.g.: nmap -sn 192.168.0.0/24 | grep -A1 "M5"
```

---

## STEP 2: Install and Configure Tailscale

### 2-1. Install Tailscale

```
curl -fsSL https://tailscale.com/install.sh | sh
```

### 2-2. Configure Userspace Networking

This device has no `/dev/net/tun`, so Tailscale must run in userspace networking mode.
Create a systemd override to pass the required flags:

```
mkdir -p /etc/systemd/system/tailscaled.service.d
cat > /etc/systemd/system/tailscaled.service.d/override.conf << 'EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/tailscaled --state=/var/lib/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --tun=userspace-networking --socks5-server=localhost:1055 --outbound-http-proxy-listen=localhost:1088
EOF

systemctl daemon-reload
systemctl restart tailscaled
```

Flag reference:

| Flag | Purpose |
|------|---------|
| `--tun=userspace-networking` | Operate without `/dev/net/tun` |
| `--socks5-server=localhost:1055` | SOCKS5 proxy for outbound connections to Tailscale peers |
| `--outbound-http-proxy-listen=localhost:1088` | HTTP proxy for the same purpose |

> **Important**: In userspace networking mode, the device cannot initiate direct connections
> to Tailscale peers. Always route such traffic through the SOCKS5 proxy.
> Example: `curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:11434/`

### 2-3. Log in to Tailscale

```
tailscale up --accept-routes=false
```

Open the URL shown in a browser and authenticate with your Tailscale account.

### 2-4. Verify

```
tailscale status
tailscale ip
```

You can now SSH using the Tailscale IP or MagicDNS name:

```
ssh root@<PYRAMID_TAILSCALE_IP>
```

### 2-5. Verify SOCKS5 Proxy Connectivity

```
# Reach a Tailscale peer via the SOCKS5 proxy
curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:<PORT>/
```

---

## STEP 3: Prepare the Build Machine

The following steps are performed on the **build machine (x86_64 Ubuntu)**.

> **Prerequisite**: From STEP 3 onwards, commands access the device via `<PYRAMID_TAILSCALE_IP>`.
> The build machine must also be joined to the same Tailscale network.
> If the build machine is not on Tailscale, replace `<PYRAMID_TAILSCALE_IP>` with `<PYRAMID_LAN_IP>` throughout (keep the Ethernet cable connected).

### 3-1. Install the Cross-Compiler and Build Tools

```
sudo apt install -y gcc-aarch64-linux-gnu flex bison libssl-dev libelf-dev bc git
```

### 3-2. Set Up SSH Key Access (if needed)

Register your public key for passwordless SSH (use the password set in STEP 1 if you changed it, otherwise `123456`):

```
ssh-copy-id root@<PYRAMID_TAILSCALE_IP>
```

---

## STEP 4: Prepare Kernel Headers (on the build machine)

### 4-1. Copy `module_650_linux` from the Device

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'cd /usr/src && tar czf /tmp/module_650_linux.tar.gz module_650_linux/'

scp root@<PYRAMID_TAILSCALE_IP>:/tmp/module_650_linux.tar.gz /tmp/
tar xzf /tmp/module_650_linux.tar.gz -C /tmp/
```

### 4-2. Download, Patch, and Prepare Kernel Headers

This downloads linux-5.15.73, applies Axera patches, and prepares module build headers
(~120 MB download, takes a few minutes):

```
cd /tmp/module_650_linux
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- m5stack_AX650C_emmc_arm64_defconfig
```

Next, run `modules_prepare`. The build system will attempt to re-apply patches because the previous `make ...defconfig` run leaves the patch stamp files older than the source files. Touch them first to prevent a `Reversed patch detected` error:

```
touch build/.stamp_extract build/.stamp_patching build/.stamp_dtsing build/.stamp_config
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- modules_prepare
```

> **Note**: Skipping the `touch` step will cause `Reversed patch detected` errors and the build will abort.

---

## STEP 5: Build the 8821cu Driver (on the build machine)

### 5-1. Clone the Driver Source

```
git clone --depth=1 https://github.com/morrownr/8821cu-20210916.git /tmp/8821cu
```

### 5-2. Cross-Compile

```
make -C /tmp/module_650_linux/build/linux-5.15.73 \
ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
M=/tmp/8821cu modules
```

> **Note**: Many `undefined symbol` warnings will appear from modpost. These are harmless.
> The running kernel has `CONFIG_MODVERSIONS=n` and `CONFIG_MODULE_SIG=n`,
> so symbol resolution happens at runtime against the live kernel's symbol table.

### 5-3. Verify the Output

```
file /tmp/8821cu/8821cu.ko
# Expected: ELF 64-bit LSB relocatable, ARM aarch64
```

---

## STEP 6: Install the Driver on the AI Pyramid

### 6-1. Insert the USB Dongle

Plug the USB Wi-Fi dongle into the AI Pyramid and verify it is detected:

```
ssh root@<PYRAMID_TAILSCALE_IP> 'dmesg | tail -5'
```

Expected output:

```
usb 1-1.2: New USB device found, idVendor=0bda, idProduct=c820
usb 1-1.2: Product: 802.11ac NIC
usb 1-1.2: Manufacturer: Realtek
```

### 6-2. Transfer and Install the Module

```
scp /tmp/8821cu/8821cu.ko root@<PYRAMID_TAILSCALE_IP>:/tmp/

ssh root@<PYRAMID_TAILSCALE_IP> '
mkdir -p /lib/modules/5.15.73/extra
cp /tmp/8821cu.ko /lib/modules/5.15.73/extra/
depmod -a
'
```

### 6-3. Test Load

```
ssh root@<PYRAMID_TAILSCALE_IP> 'insmod /tmp/8821cu.ko && iw dev'
```

If `wlan0` appears in the output, the driver is working.

---

## STEP 7: Run the Wi-Fi Setup Script

Copy the scripts from this repository to the device first:

```
scp scripts/setup_usb_wifi_8821cu.sh scripts/rollback_usb_wifi_8821cu.sh \
root@<PYRAMID_TAILSCALE_IP>:/usr/local/m5stack/bin/
```

Run the setup script:

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'bash /usr/local/m5stack/bin/setup_usb_wifi_8821cu.sh \
--ssid "<SSID>" --psk "<PASSWORD>" --iface wlan0'
```

What the script does:

| Action | Detail |
|--------|--------|
| Package install | `wpasupplicant`, `rfkill`, `iw` via apt |
| Module setup | `depmod -a`, `modprobe 8821cu` |
| Auto-load | Writes `8821cu` to `/etc/modules-load.d/8821cu.conf` |
| WPA config | Creates `/etc/wpa_supplicant/wpa_supplicant-wlan0.conf` (mode 600) |
| systemd service | Installs and enables `/etc/systemd/system/wpa_supplicant@.service` |
| DHCP config | Appends `allow-hotplug wlan0` / `iface wlan0 inet dhcp` to `/etc/network/interfaces` |

Successful completion looks like:

```
Applied successfully.
Backup dir: /var/backups/pyramid-usb-wifi/20260221-XXXXXX
```

---

## STEP 8: Verify the Connection

Right after the setup script, `allow-hotplug` has not yet fired for this session. Obtain a DHCP lease manually:

```
ssh root@<PYRAMID_TAILSCALE_IP> 'dhclient wlan0'
```

Then verify the connection:

```
ssh root@<PYRAMID_TAILSCALE_IP> '
iw dev wlan0 link
ip -4 addr show wlan0
ping -c 3 8.8.8.8
'
```

Expected output:

```
Connected to XX:XX:XX:XX:XX:XX (on wlan0)
        SSID: <your-ssid>
        signal: -5X dBm

inet 192.168.X.X/24 ...

3 packets transmitted, 3 received, 0% packet loss
```

> **Note**: `allow-hotplug` fires on hotplug events at boot. In the current session, `dhclient` is needed to obtain the lease manually. After reboot (STEP 9), it is handled automatically.

---

## STEP 9: Reboot Test

```
ssh root@<PYRAMID_TAILSCALE_IP> 'reboot'
```

Wait ~30 seconds, then reconnect and verify:

```
ssh root@<PYRAMID_TAILSCALE_IP> '
lsmod | grep 8821cu
systemctl status wpa_supplicant@wlan0.service --no-pager
iw dev wlan0 link
ip -4 addr show wlan0
'
```

All checks passing means the setup is complete and fully persistent.

---

## Rollback

To revert all Wi-Fi configuration changes:

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'bash /usr/local/m5stack/bin/rollback_usb_wifi_8821cu.sh \
--iface wlan0 --backup-dir /var/backups/pyramid-usb-wifi/<timestamp>'
```

`<timestamp>` is the backup directory name printed when `setup_usb_wifi_8821cu.sh` ran.

---

## Troubleshooting

| Symptom | Check | Fix |
|---------|-------|-----|
| `wlan0` does not appear | `lsmod \| grep 8821cu` | Run `modprobe 8821cu` manually |
| No IP address | `systemctl status wpa_supplicant@wlan0` | Check passphrase; run `wpa_cli -i wlan0 reconfigure` |
| Wi-Fi down after reboot | `journalctl -u wpa_supplicant@wlan0 -n 20` | Check service logs |
| Tailscale not connecting | `systemctl status tailscaled` | Verify `override.conf` contents |
| Cannot reach Tailscale peers | `curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:<PORT>/` | Must use SOCKS5 proxy in userspace mode |
| Module fails to load | `dmesg \| tail -20` | Confirm `uname -r` matches the compiled module |

---

## Acknowledgements

This guide would not exist without the pioneering work of **Takao-san (X: [@mongonta555](https://x.com/mongonta555))**, who published the original research:

> [M5Stack AI PyramidでUSB-WiFiを有効にする。(未完成)](https://zenn.dev/mongonta/articles/2f72bc9da2bec7)

Even though the article is marked as a work-in-progress, the key insights it contained were
exactly what was needed to establish a fully reproducible cross-compilation workflow.
Thank you, Takao-san!
