# M5Stack AI Pyramid Pro

## 接続情報

- **ホスト**: `root@<PYRAMID_TAILSCALE_IP>` (Tailscale経由を前提)
- **認証**: SSH鍵
- **OS**: Ubuntu 22.04.5 LTS (arm64/aarch64), minimized
- **カーネル**: 5.15.73 (aarch64)
- **ホスト名**: m5stack-AI-Pyramid (工場出荷時デフォルト)

## ハードウェア

- **SoC**: Axera AX8850 (8コア Cortex-A55 @ 1.7GHz)
- **NPU**: 24 TOPS @ INT8
- **RAM**: 8GB LPDDR4x (4GB システム + 4GB NPU/HWアクセラレーション)
- **ストレージ**: 32GB eMMC (29G, 11G使用) + microSD 32GB + M.2 x2

## ネットワーク

- **LAN IP**: `<PYRAMID_LAN_IP>` (eth1) — 移設時に変わる可能性あり
- **Tailscale IP**: `<PYRAMID_TAILSCALE_IP>`
- OllamaサーバーへはLAN直接接続不可 → Tailscale経由
- `/etc/hosts`: `<OLLAMA_SERVER_TAILSCALE_IP> <OLLAMA_SERVER_FQDN> <OLLAMA_SERVER_HOST>`

## 既知の制約

- `/dev/net/tun`なし → Tailscaleはユーザースペースネットワーキングモードで動作
- **AI PyramidからTailscaleピアへの直接接続不可** (ユーザースペースネットワーキングの制限)
  - 回避策: tailscaled内蔵のSOCKS5プロキシ (`localhost:1055`) を使用
  - HTTPプロキシも利用可能 (`localhost:1088`)
  - 例: `curl --proxy socks5h://localhost:1055 http://<OLLAMA_SERVER_FQDN>:11434/`
- 内蔵Wi-Fi NICなし (USB Wi-Fi子機の追加は可能)
- `/dev/rfkill`なし

## USB Wi-Fi (8821cu) 追加手順

以下は Zenn 記事の手順を、このリポジトリで再現可能な形にしたもの。
未完成記事のコメント補足 (`wpa_supplicant-wlan0.conf`) も反映済み。

### 1) ドライバの事前確認

```bash
ssh root@<PYRAMID_TAILSCALE_IP> 'modinfo 8821cu >/dev/null && echo driver_ok || echo driver_missing'
```

`driver_missing` の場合は先に 8821cu ドライバを導入してから次へ進む。

### 2) 適用 (このリポジトリのスクリプトを使用)

```bash
ssh root@<PYRAMID_TAILSCALE_IP>
cd /usr/local/m5stack/bin
# 事前にこのリポジトリの scripts/ を配置しておく
sudo bash setup_usb_wifi_8821cu.sh --ssid "<SSID>" --psk "<PSK>" --iface wlan0
```

このスクリプトが行う処理:
- `8821cu` モジュール確認・`modprobe`
- `/etc/modules-load.d/8821cu.conf` 作成
- `/etc/wpa_supplicant/wpa_supplicant-wlan0.conf` 作成
- `/etc/systemd/system/wpa_supplicant@.service` 作成
- `/etc/network/interfaces` に `allow-hotplug wlan0` / `iface wlan0 inet dhcp` を追記
- `wpa_supplicant@wlan0.service` の有効化と起動

### 3) 検証コマンド

```bash
lsmod | grep 8821cu
systemctl status wpa_supplicant@wlan0.service --no-pager
iw dev
ip -4 addr show wlan0
```

### 4) ロールバック

```bash
sudo bash rollback_usb_wifi_8821cu.sh --iface wlan0 --backup-dir /var/backups/pyramid-usb-wifi/<timestamp>
```

`<timestamp>` は `setup_usb_wifi_8821cu.sh` の実行時に表示されるバックアップディレクトリを指定する。

## Tailscale設定

systemdオーバーライド: `/etc/systemd/system/tailscaled.service.d/override.conf`

```
[Service]
ExecStart=
ExecStart=/usr/sbin/tailscaled --state=/var/lib/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --tun=userspace-networking --socks5-server=localhost:1055 --outbound-http-proxy-listen=localhost:1088
```

## MicroSDカード

- **デバイス**: `/dev/mmcblk1p1`
- **フォーマット**: ext4 (ラベル: `sdcard`)
- **マウント**: `/mnt/sd` (fstabに`nofail`で登録)
- **用途**: 大容量モデルの格納
- **内容**: `qwen2.5-3B-Int4-ax650` (2.5GB)
  - `/opt/m5stack/data/qwen2.5-3B-Int4-ax650` → `/mnt/sd/m5stack-models/qwen2.5-3B-Int4-ax650` (symlink)

## StackFlow (AIサービス基盤)

TCP JSON-RPCサーバー (`llm_sys`) がポート10001でリッスンし、ZeroMQ IPCを通じてモジュールプロセス (KWS, ASR, LLM, TTS, Audio) にメッセージをルーティングする。

### APTリポジトリ

```
deb [arch=arm64 signed-by=/etc/apt/keyrings/StackFlow.gpg] https://repo.llm.m5stack.com/m5stack-apt-repo jammy ax650c
```

### インストール済みパッケージ

| カテゴリ | パッケージ | バージョン |
|----------|---------|---------|
| 基盤 | `lib-llm` | 1.9 |
| システム | `llm-sys` | 1.6 |
| 音声認識 (ASR) | `llm-asr` | 1.10 |
| キーワード検出 (KWS) | `llm-kws` | 1.11 |
| 言語モデル (LLM) | `llm-llm` | 1.12 |
| 音声合成 (TTS) | `llm-melotts` | 1.11 |
| オーディオ | `llm-audio` | 1.9 |
| API | `llm-openai-api` | 1.10 |

### インストール済みモデル

| モデル | 用途 | 備考 |
|-------|---------|-------|
| `qwen2.5-0.5B-Int4-ax650` | LLM | 日本語品質不足 |
| `qwen2.5-3B-Int4-ax650` | LLM | SDカード格納、日本語やや改善 |
| `sense-voice-small-10s-ax650` | ASR | 多言語対応 (日本語OK) |
| `kws-ax650` | KWS | NPUモデル、ウェイクワード "HI M FIVE" 固定、threshold=0.4 |
| `melotts-en-default-ax650` | TTS | 英語 |
| `melotts-ja-jp-ax650` | TTS | 日本語 |
| `melotts-zh-cn-ax650` | TTS | 中国語 |

### OpenAI互換API

- **エンドポイント**: `http://<PYRAMID_IP>:8000/v1/`
- `/v1/models` — モデル一覧
- `/v1/chat/completions` — チャット推論

### StackFlow TTS推論プロトコル

TCP経由でTTSに直接テキストを送る場合 (内部ZMQパイプラインをバイパス):

```python
# セットアップ: inputは文字列"tts.utf-8"でなければならない (work_idの配列ではない)
setup = {
    "request_id": "<uuid>", "work_id": "melotts", "action": "setup",
    "object": "melotts.setup",
    "data": {
        "model": "melotts-ja-jp-ax650",
        "response_format": "sys.pcm",  # デバイスのスピーカーで再生
        "input": "tts.utf-8",          # 文字列であること (配列不可)
        "enoutput": False,
    }
}
# -> work_id が返る (例: "melotts.1002")

# 推論: dataは生のテキスト文字列 ({"delta":..., "finish":...}の辞書ではない)
inference = {
    "request_id": "<uuid>", "work_id": "melotts.1002",
    "action": "inference", "object": "tts.utf-8",
    "data": "こんにちは、テストです。"  # 生文字列 (辞書ではない)
}
```

**重要な注意点:**
- セットアップの`input`はTCP推論を機能させるために`"tts.utf-8"` (文字列) でなければならない。work_idの配列 (例: `[kws_work_id]`) を指定すると、TTSはそれらのモジュールからのZMQ経由データのみ受け付ける。
- 推論の`data`は生文字列でなければならない。`delta`/`finish`キーを持つ辞書ではない。`{"delta":..., "finish":...}` 形式は内部モジュール間のZMQルーティングストリーミング専用。

## 音声アシスタント デモスクリプト

### オリジナル (英語)

- **ファイル**: `/usr/local/m5stack/bin/AI_Pyramid_Demo.py`
- **パイプライン**: KWS → ASR(SenseVoice) → LLM(Qwen 0.5B, ローカル) → TTS(MeloTTS 英語)
- **起動**: rc.local経由の自動起動 (オリジナル、現在は置き換え済み)
- **トークナイザー**: `tokenizer_qwen2.5-0.5B-Int4-ax650.py` (port 8080)

### 日本語版 (ローカルLLM)

- **ファイル**: `/usr/local/m5stack/bin/AI_Pyramid_Demo_ja.py`
- **パイプライン**: KWS → ASR(SenseVoice) → LLM(Qwen 3B, ローカル) → TTS(MeloTTS 日本語)
- **トークナイザー**: `tokenizer_qwen2.5-3B-Int4-ax650.py` (port 8080) に日本語システムプロンプト
- **課題**: 3Bモデルでも日本語品質に難あり

### 日本語版 (オンライン/オフライン自動切替) ← 現在稼働中

- **ファイル**: `/usr/local/m5stack/bin/AI_Pyramid_Demo_ollama.py`
- **アーキテクチャ**: リクエストごとにオンライン・オフラインを自動判定し切替。
  eth1のキャリア状態 (`/sys/class/net/eth1/carrier`) でネットワーク接続を判定。

#### ウェイクワード
- **キーワード**: "HI M FIVE" (NPUモデル `kws-ax650` に焼き込み済み、変更不可)
- `kws` パラメータで渡すテキストはNPUモデルでは無視される
- カスタムウェイクワードが必要な場合は `sherpa-onnx-kws-zipformer-gigaspeech` (CPU) への切替が必要
- **threshold**: 0.4 (デフォルト0.9は騒がしい環境向け。静かな環境では0.4推奨)

#### ウェイク音
- **オンライン時**: VOICEVOX生成「はい」(四国めたん ノーマル, speaker_id=2、キャッシュ: `/usr/local/m5stack/bin/wake_haai.wav`、初回オンライン起動時に生成、以降再利用)
- **オフライン時**: デフォルトのStackFlowウェイク音 (`/opt/m5stack/data/audio/wakeup_en_us.wav`)
- StackFlow内蔵の`enwake_audio`は無効化し、スクリプト側で`aplay`再生

#### オンラインモード
- **パイプライン**: KWS → ASR(SenseVoice, デバイス上) → **Ollama(ELYZA 8B, 外部サーバー)** → **VOICEVOX(四国めたん ノーマル, 外部サーバー)** → スピーカー
- **LLM**: `dsasai/llama3-elyza-jp-8b` (`<OLLAMA_SERVER_FQDN>:11434`、SOCKS5プロキシ経由)
- **TTS**: VOICEVOX (speaker_id=2, 四国めたん ノーマル) (`<OLLAMA_SERVER_FQDN>:50021`、SOCKS5プロキシ経由)
- **オーディオ**: VOICEVOX WAV (モノラル 24kHz) → ffmpegでステレオ 48kHz変換 → `aplay -D plughw:0,0`

#### オフラインモード (フォールバック)
- **パイプライン**: KWS → ASR(SenseVoice, デバイス上) → **ローカルLLM(Qwen 0.5B, デバイス上)** → **MeloTTS(日本語, デバイス上)** → スピーカー
- **LLM**: `qwen2.5-0.5B-Int4-ax650` (ローカルOpenAI API `localhost:8000` 経由)
- **TTS**: MeloTTS (`melotts-ja-jp-ax650`、StackFlow TCP推論経由)
- **注意**: 0.5Bモデルでは日本語品質に限界あり

#### フォールバック動作
- eth1キャリアなし (LANケーブル未接続) → 全体オフライン
- Ollama失敗 (ネットワーク接続あり) → LLMのみローカルにフォールバック、TTSはVOICEVOXを試行
- VOICEVOX失敗 → MeloTTSにフォールバック

#### 設定
- **ログ**: `/tmp/demo_ollama.log`
- **依存パッケージ**: `pysocks` (pip), `ffmpeg`, tailscaled SOCKS5プロキシ
- **環境変数** (`/usr/local/m5stack/bin/.env.local`):
  - `OLLAMA_URL` — OllamaサーバーURL (例: `http://<OLLAMA_SERVER_FQDN>:11434`)
  - `VOICEVOX_URL` — VOICEVOXサーバーURL (例: `http://<OLLAMA_SERVER_FQDN>:50021`)
- **CLIオプション**: `--ollama-model`, `--ollama-url`, `--voicevox-url`, `--speaker-id`, `--local-api-url`, `--local-model`, `--system-prompt`, `--socks-proxy`
- **重要**: 環境変数はスクリプト起動前に`export`が必要。`set -a`で`source`するか明示的に`export`すること。

#### LLMモデル比較

外部Ollamaサーバーで「おはようございます、自己紹介してください」で検証。

| モデル | サイズ | 速度 | 日本語品質 | 備考 |
|-------|------|------|----------|------|
| `dsasai/llama3-elyza-jp-8b` | 8B Q4_K_M | 高速 (~2s) | 良好 | **現在使用中。** 日本語特化、自然な応答。 |
| `gpt-oss:20b` | 20.9B MXFP4 | 中速 (~2s) | 良好 | 品質良好、やや重い。 |
| `qwen2.5:14b` | 14.8B Q4_K_M | 中速 (~3s) | 良好 | 丁寧な日本語、ELYZA 8Bより遅い。 |
| `qwen3:32b` | 32.8B Q4_K_M | 低速 (~10s+) | 非常に良い | thinkingモードで遅延。音声アシスタントには遅すぎる。 |
| `lfm25jp-q4_0` | 1.2B Q4_0 | 非常に高速 | 不良 | 入力をオウム返し、支離滅裂な応答。使用不可。 |
| `qwen2.5-0.5B` (ローカル) | 0.5B INT4 | 高速 (ローカル) | 不良 | オフラインフォールバック専用。日本語品質に限界。 |

### 自動起動設定

- **スクリプト**: `/usr/local/m5stack/bin/start_ollama_demo.sh`
  - オーディオコーデック (ES8311) リセット
  - DACボリュームを60%に設定
  - tailscaled SOCKS5プロキシ (port 1055) 待機 (最大60秒)
  - llm-sys (port 10001) 待機 (最大60秒)
  - `.env.local`を`set -a`で読み込み (全変数export)
  - `AI_Pyramid_Demo_ollama.py`を起動
- **エントリポイント**: `/etc/rc.local` から `start_ollama_demo.sh &` を呼び出し
- **ロールバック**: `cp /etc/rc.local.bak.20260213 /etc/rc.local`

## 解決済みの課題

- **KWS音声ウェイクワード** (Issue #1): NPUモデル `kws-ax650` のウェイクワードは "HI M FIVE" 固定（モデルに焼き込み済み）。`kws` パラメータで渡すテキストはNPUモデルでは無視される。threshold=0.4に調整して解決。
- **ASR重複出力** (Issue #2): ASRストリーミングで `finish=True` の `delta` が空になるケースがあった。最後の中間結果をフォールバックとして使用するように修正。

## 既知の課題

- **ALSAデバイス選択** (Issue #3): `aplay -D default`はHDMI出力 (card 2) になるため、ES8311スピーカー (card 0) には`plughw:0,0`の明示指定が必要。VOICEVOX WAV (モノラル 24kHz) はffmpegでステレオ 48kHz変換が必要。
