# M5Stack AI Pyramid — USB Wi-Fi (RTL8821CU) 初期セットアップ手順

> **参考記事**: タカヲ さん (X: [@mongonta555](https://x.com/mongonta555)) による Zenn 記事
> [M5Stack AI PyramidでUSB-WiFiを有効にする。(未完成)](https://zenn.dev/mongonta/articles/2f72bc9da2bec7)
> 本手順は上記記事を基に、クロスコンパイル環境での再現手順を追記・補完したものです。
> タカヲさん、核心的な情報を公開いただきありがとうございます。

---

## 動作確認環境

| 項目 | 内容 |
|------|------|
| デバイス | M5Stack AI Pyramid Pro |
| OS | Ubuntu 22.04.5 LTS (arm64) |
| カーネル | Linux 5.15.73 (Axera AX8850) |
| Wi-Fi ドングル製品名 | [TP-Link Archer T2UB Nano/A](https://www.tp-link.com/jp/home-networking/adapter/archer-t2ub-nano/) |
| Wi-Fi ドングル | TP-Link Archer T2UB Nano/A (Realtek RTL8821CU) |
| USB ID | `0bda:c820` |
| ビルドマシン | Ubuntu 22.04 x86_64 |
| ドライバソース | [morrownr/8821cu-20210916](https://github.com/morrownr/8821cu-20210916) |

---

## 全体の流れ

```
[1] 有線LAN経由で初回SSH接続
[2] Tailscaleインストール・ユーザースペース設定
[3] ビルドマシンにクロスコンパイラ準備
[4] カーネルソース取得・ヘッダ準備
[5] 8821cuドライバをビルド・転送・インストール
[6] Wi-Fi設定スクリプト実行
[7] 再起動して動作確認
```

---

## 前提条件

**STEP 1 を始める前に、以下を準備してください。**

| 必要なもの | 説明 |
|-----------|------|
| **有線LANケーブル** | **初回接続は有線LAN必須。** Wi-Fiドングルのセットアップが完了するまで、デバイスへの接続はすべて有線LAN経由で行います。Tailscaleはまだ不要です |
| **USB Wi-Fi ドングル** | RTL8821CU チップ搭載のもの (例: TP-Link Archer T2UB Nano/A) |
| **ビルドマシン** | Ubuntu x86_64 の PC またはサーバー (クロスコンパイルに使用) |
| **電源アダプター** | PD対応 DC 9V@3A (27W) 以上。DC 5V では起動しません |

> **注意**: Tailscale のセットアップ (STEP 2) が完了するまでは、有線LANケーブルを抜かないでください。

---

## STEP 1: 有線LANで初回SSH接続

> **公式ドキュメント**: [AI Pyramid Quick Start](https://docs.m5stack.com/en/stackflow/ai_pyramid/getting_started)

工場出荷時は有線LAN (eth1) でDHCPにより自動でIPアドレスを取得します。
**IPアドレスは起動後にデバイス前面のOLED画面に表示されます。**

| 項目 | 値 |
|------|-----|
| デフォルトユーザー | `root` |
| デフォルトパスワード | `123456` |
| ホスト名 | `m5stack-AI-Pyramid` |

```
ssh root@<PYRAMID_LAN_IP>
# パスワード: 123456
```

> **セキュリティ**: 初回ログイン後に必ずパスワードを変更してください。
> ```
> passwd
> ```

IPアドレスがOLEDで確認できない場合は、ルーターのDHCPリース一覧、または同一LAN上からnmapでスキャンして調べます:

```
nmap -sn <LAN_CIDR> | grep -A1 "M5"
# 例: nmap -sn 192.168.0.0/24 | grep -A1 "M5"
```

---

## STEP 2: Tailscaleのインストールと設定

### 2-1. インストール

```
curl -fsSL https://tailscale.com/install.sh | sh
```

### 2-2. ユーザースペースネットワーク設定

このデバイスには `/dev/net/tun` がないため、通常モードでは Tailscale が動作しません。
`--tun=userspace-networking` オプションで起動するよう systemd のオーバーライドを作成します。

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

オプションの説明:

| オプション | 説明 |
|-----------|------|
| `--tun=userspace-networking` | `/dev/net/tun` なしで動作するユーザースペースモード |
| `--socks5-server=localhost:1055` | Tailscaleピアへの通信用 SOCKS5 プロキシ |
| `--outbound-http-proxy-listen=localhost:1088` | 同 HTTP プロキシ |

> **重要**: ユーザースペースモードでは、デバイスから Tailscale ピアへの直接接続ができません。
> Tailscale ピア (外部 Ollama サーバーなど) へ接続するには、必ず SOCKS5 プロキシ経由を使用します。
> 例: `curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:11434/`

### 2-3. Tailscaleにログイン

```
tailscale up --accept-routes=false
```

表示される URL をブラウザで開き、Tailscale アカウントで認証します。

### 2-4. 動作確認

```
tailscale status
tailscale ip
```

以降は Tailscale IP または MagicDNS 名でSSH接続できます。

```
# 以降の接続コマンド例
ssh root@<PYRAMID_TAILSCALE_IP>
```

### 2-5. SOCKS5プロキシの疎通確認

```
# Tailscale ピアへの到達確認 (SOCKS5 プロキシ経由)
curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:<PORT>/
```

---

## STEP 3: ビルドマシンの準備

以下の操作は **ビルドマシン (x86_64 Ubuntu)** で行います。

> **前提**: STEP 3 以降のコマンドは `<PYRAMID_TAILSCALE_IP>` 経由でデバイスにアクセスします。
> ビルドマシンも同じ Tailscale ネットワークに参加している必要があります。
> Tailscale に参加していない場合は、`<PYRAMID_TAILSCALE_IP>` の代わりに `<PYRAMID_LAN_IP>` を使用してください (有線LAN接続を維持すること)。

### 3-1. クロスコンパイラのインストール

```
sudo apt install -y gcc-aarch64-linux-gnu flex bison libssl-dev libelf-dev bc git
```

### 3-2. SSH鍵の設定 (必要な場合)

パスワードなしで SSH できるよう公開鍵を登録します (STEP 1 でパスワードを変更した場合は新しいパスワードを入力):

```
ssh-copy-id root@<PYRAMID_TAILSCALE_IP>
```

---

## STEP 4: カーネルソースの準備 (ビルドマシン上)

### 4-1. `module_650_linux` をデバイスから取得

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'cd /usr/src && tar czf /tmp/module_650_linux.tar.gz module_650_linux/'

scp root@<PYRAMID_TAILSCALE_IP>:/tmp/module_650_linux.tar.gz /tmp/
tar xzf /tmp/module_650_linux.tar.gz -C /tmp/
```

### 4-2. カーネルソースのダウンロード・設定・ヘッダ準備

linux-5.15.73 ソースを自動ダウンロードし、Axera パッチを適用します
(約 120 MB のダウンロード、数分かかります)。

```
cd /tmp/module_650_linux
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- m5stack_AX650C_emmc_arm64_defconfig
```

続けて `modules_prepare` を実行します。このとき、ビルドシステムがパッチを二重適用しようとするため、スタンプファイルを先に更新して防止します:

```
touch build/.stamp_extract build/.stamp_patching build/.stamp_dtsing build/.stamp_config
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- modules_prepare
```

> **補足**: `touch` でスタンプを更新するのは、前の `make ...defconfig` 実行後にパッチ系スタンプのタイムスタンプがソースファイルより古くなるためです。これを省略すると `Reversed patch detected` エラーが出ます。

---

## STEP 5: 8821cu ドライバのビルド (ビルドマシン上)

### 5-1. ドライバソースの取得

```
git clone --depth=1 https://github.com/morrownr/8821cu-20210916.git /tmp/8821cu
```

### 5-2. クロスコンパイル

```
make -C /tmp/module_650_linux/build/linux-5.15.73 \
ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
M=/tmp/8821cu modules
```

> **補足**: `undefined symbol` の警告が多数出ますが問題ありません。
> このカーネルは `CONFIG_MODVERSIONS=n` / `CONFIG_MODULE_SIG=n` のため、
> シンボル解決は実機ロード時にランタイムで行われます。

### 5-3. ビルド確認

```
file /tmp/8821cu/8821cu.ko
# → ELF 64-bit LSB relocatable, ARM aarch64  ← これが出れば成功
```

---

## STEP 6: ドライバのインストール (AI Pyramid 上)

### 6-1. USBドングルを挿す

AI Pyramid の USB ポートに Wi-Fi ドングルを挿し、認識を確認します:

```
ssh root@<PYRAMID_TAILSCALE_IP> 'dmesg | tail -5'
```

以下が表示されれば USB 認識成功です:

```
usb 1-1.2: New USB device found, idVendor=0bda, idProduct=c820
usb 1-1.2: Product: 802.11ac NIC
usb 1-1.2: Manufacturer: Realtek
```

### 6-2. .ko を転送してインストール

```
scp /tmp/8821cu/8821cu.ko root@<PYRAMID_TAILSCALE_IP>:/tmp/

ssh root@<PYRAMID_TAILSCALE_IP> '
mkdir -p /lib/modules/5.15.73/extra
cp /tmp/8821cu.ko /lib/modules/5.15.73/extra/
depmod -a
'
```

### 6-3. ロードテスト

```
ssh root@<PYRAMID_TAILSCALE_IP> 'insmod /tmp/8821cu.ko && iw dev'
```

`wlan0` インターフェースが表示されれば成功です。

---

## STEP 7: Wi-Fi 設定スクリプトの実行 (AI Pyramid 上)

このリポジトリの `scripts/setup_usb_wifi_8821cu.sh` を事前に転送しておきます:

```
scp scripts/setup_usb_wifi_8821cu.sh scripts/rollback_usb_wifi_8821cu.sh \
root@<PYRAMID_TAILSCALE_IP>:/usr/local/m5stack/bin/
```

スクリプトを実行します:

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'bash /usr/local/m5stack/bin/setup_usb_wifi_8821cu.sh \
--ssid "<SSID>" --psk "<PASSWORD>" --iface wlan0'
```

スクリプトが行う処理:

| 処理 | 内容 |
|------|------|
| パッケージインストール | `wpasupplicant`, `rfkill`, `iw` |
| モジュール設定 | `depmod -a`, `modprobe 8821cu` |
| 自動ロード | `/etc/modules-load.d/8821cu.conf` に `8821cu` を記載 |
| WPA設定 | `/etc/wpa_supplicant/wpa_supplicant-wlan0.conf` 作成 (mode 600) |
| systemdサービス | `/etc/systemd/system/wpa_supplicant@.service` 作成・有効化 |
| DHCP設定 | `/etc/network/interfaces` に `allow-hotplug wlan0` / `iface wlan0 inet dhcp` 追記 |

実行ログの末尾に以下が表示されれば成功です:

```
Applied successfully.
Backup dir: /var/backups/pyramid-usb-wifi/20260221-XXXXXX
```

---

## STEP 8: 接続確認

スクリプト実行直後は `allow-hotplug` がまだ機能していないため、手動でDHCPリースを取得します:

```
ssh root@<PYRAMID_TAILSCALE_IP> 'dhclient wlan0'
```

接続状態を確認します:

```
ssh root@<PYRAMID_TAILSCALE_IP> '
iw dev wlan0 link
ip -4 addr show wlan0
ping -c 3 8.8.8.8
'
```

期待される出力:

```
Connected to XX:XX:XX:XX:XX:XX (on wlan0)
        SSID: <your-ssid>
        signal: -5X dBm

inet 192.168.X.X/24 ...

3 packets transmitted, 3 received, 0% packet loss
```

> **補足**: `allow-hotplug` は再起動後のホットプラグイベントで機能します。現在のセッションでは `dhclient` で手動取得が必要です。

---

## STEP 9: 再起動テスト

```
ssh root@<PYRAMID_TAILSCALE_IP> 'reboot'
```

30秒ほど待って再接続:

```
ssh root@<PYRAMID_TAILSCALE_IP> '
lsmod | grep 8821cu
systemctl status wpa_supplicant@wlan0.service --no-pager
iw dev wlan0 link
ip -4 addr show wlan0
'
```

全て正常に動作していれば完了です。

---

## ロールバック

設定を元に戻すには:

```
ssh root@<PYRAMID_TAILSCALE_IP> \
'bash /usr/local/m5stack/bin/rollback_usb_wifi_8821cu.sh \
--iface wlan0 --backup-dir /var/backups/pyramid-usb-wifi/<timestamp>'
```

`<timestamp>` は `setup_usb_wifi_8821cu.sh` 実行時に表示されたディレクトリ名です。

---

## トラブルシューティング

| 症状 | 確認コマンド | 対処 |
|------|------------|------|
| `wlan0` が出ない | `lsmod \| grep 8821cu` | `modprobe 8821cu` を手動実行 |
| IP アドレスが取得できない | `systemctl status wpa_supplicant@wlan0` | パスワード確認後 `wpa_cli -i wlan0 reconfigure` |
| 再起動後 Wi-Fi が繋がらない | `journalctl -u wpa_supplicant@wlan0 -n 20` | サービスの状態を確認 |
| Tailscale が繋がらない | `systemctl status tailscaled` | override.conf の内容を確認 |
| Tailscale ピアへ接続できない | `curl --proxy socks5h://localhost:1055 http://<TAILSCALE_PEER_IP>:<PORT>/` | SOCKS5プロキシ経由で接続 |
| ドライバロード失敗 | `dmesg \| tail -20` | カーネルバージョン (`uname -r`) と .ko の一致を確認 |

---

## 謝辞

本手順の基礎となる情報を公開してくださった **タカヲ さん (X: [@mongonta555](https://x.com/mongonta555))** に深く感謝いたします。

> [M5Stack AI PyramidでUSB-WiFiを有効にする。(未完成)](https://zenn.dev/mongonta/articles/2f72bc9da2bec7)

「未完成」と銘打ちながらも核心的な情報を共有いただいたおかげで、
クロスコンパイル環境での完全な再現手順を確立することができました。
