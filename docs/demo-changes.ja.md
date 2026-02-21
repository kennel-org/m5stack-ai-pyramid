# AI_Pyramid_Demo_ollama.py — オリジナルからの変更点

> **Author**: [@kennel_org](https://x.com/kennel_org)

`AI_Pyramid_Demo_ollama.py` は、M5Stack公式サンプル `AI_Pyramid_Demo.py` をベースに、
日本語対応・外部サービス連携・オンライン/オフライン自動切替を追加した派生スクリプトです。

> **オリジナルスクリプトの入手先**:
> `AI_Pyramid_Demo.py` は M5Stack が配布する公式ファームウェアイメージに含まれています。
> イメージは [AI Pyramid Image Flashing — docs.m5stack.com](https://docs.m5stack.com/en/stackflow/ai_pyramid/image)
> からダウンロードできます。
>
> | 項目 | 内容 |
> |------|------|
> | ダウンロードページ | https://docs.m5stack.com/en/stackflow/ai_pyramid/image |
> | 確認済みバージョン | `AI_Pyramid_emmc_ubuntu_rootfs_desktop_V3.6.4` |
> | 確認日 | 2026-02-21 |
> | スクリプトのパス | `.axp` ZIP 内 `rootfs_sparse.ext4` → `/usr/local/m5stack/bin/AI_Pyramid_Demo.py` |

---

## 前提条件

### オンラインモード

| 種別 | 内容 | 備考 |
|------|------|------|
| **外部API** | Ollama サーバー (`dsasai/llama3-elyza-jp-8b` または任意のモデル) | Tailscale ネットワーク上に配置 |
| **外部API** | VOICEVOX エンジン (speaker_id=2: 四国めたん ノーマル) | 同上 |
| **デバイス側** | Tailscale (userspace networking モード、SOCKS5 proxy `localhost:1055`) | `/dev/net/tun` 不在のため必須 |
| **環境変数** | `OLLAMA_URL` — OllamaサーバーURL | `/usr/local/m5stack/bin/.env.local` に記載し `set -a` で読み込む |
| **環境変数** | `VOICEVOX_URL` — VOICEVOXサーバーURL | 同上 |

`.env.local` の最小構成例 (`/usr/local/m5stack/bin/.env.local`):
```sh
OLLAMA_URL=http://<OLLAMA_SERVER_TAILSCALE_IP>:11434
VOICEVOX_URL=http://<VOICEVOX_SERVER_TAILSCALE_IP>:50021
```

> **注意**: `.env.local` はPythonスクリプト自体ではなく、`start_ollama_demo.sh` が
> `set -a && source .env.local` で読み込む。手動実行時は事前に `source` が必要。

### オフラインモード

| 種別 | 内容 | 備考 |
|------|------|------|
| **StackFlow** | `llm-sys` (port 10001) | `start_ollama_demo.sh` が起動を待機 |
| **StackFlow** | `llm-openai-api` (port 8000) — ローカルOpenAI互換API | `qwen2.5-0.5B-Int4-ax650` モデル必須 |
| **StackFlow** | `llm-melotts` + `melotts-ja-jp-ax650` モデル | 日本語TTSに必要 |

### システムパッケージ・Pythonライブラリ

| 種別 | パッケージ | 用途 |
|------|-----------|------|
| **apt** | `ffmpeg` | VOICEVOX WAV (モノラル24kHz) → ステレオ48kHz変換 |
| **apt** | `alsa-utils` (`aplay`, `amixer`) | オーディオ再生・ボリューム設定 (`start_ollama_demo.sh` が使用) |
| **apt** | `iproute2` (`ss`) | ポート待機確認 (`start_ollama_demo.sh` が使用) |
| **pip** | `pysocks` | SOCKS5ソケットトランスポート (`import socks` で直接使用) |

---

## パイプラインの比較

| 項目 | オリジナル (`AI_Pyramid_Demo.py`) | 本スクリプト (`AI_Pyramid_Demo_ollama.py`) |
|------|----------------------------------|------------------------------------------|
| **言語** | 英語のみ | 日本語 (オンライン・オフライン両方) |
| **KWS** | `kws-ax650` NPU | 同左 |
| **ウェイクワード** | コード上は `"HI PYRAMID"` だが、NPU焼き込みにより実効値は `"HI M FIVE"` 固定 | コード上も `"HI M FIVE"` に統一 (実態に合わせた修正) |
| **ASR** | `sense-voice-small-10s-ax650` | 同左 |
| **LLM (オンライン)** | *(なし)* | Ollama 外部サーバー (SOCKS5プロキシ経由) |
| **LLM (オフライン)** | `qwen2.5-0.5B-Int4-ax650` (StackFlow ZMQ) | `qwen2.5-0.5B-Int4-ax650` (OpenAI互換API) |
| **TTS (オンライン)** | *(なし)* | VOICEVOX (SOCKS5プロキシ経由、WAV再生) |
| **TTS (オフライン)** | `melotts-en-default-ax650` (英語、ZMQ) | `melotts-ja-jp-ax650` (日本語、TCP直接) |
| **接続方式** | 全てStackFlow ZMQ内部パイプライン | KWS・ASRのみStackFlow / LLM・TTSはHTTP直接呼び出し |
| **自動起動** | rc.local直接 | `start_ollama_demo.sh` 経由 |

---

## 変更点詳細

### 1. コード上のウェイクワードデフォルト値を実態に合わせて修正

**オリジナル**:
```python
def make_setup_kws(kws_text="HI PYRAMID") -> Dict[str, Any]:
    ...
    "kws": kws_text,
```
`--kws` CLIオプションで文字列を変更できるが、実際には無意味。
`kws-ax650` NPUモデルはウェイクワードが `"HI M FIVE"` として焼き込み済みであり、
`kws` パラメータで渡したテキストはNPUに無視される。
つまりオリジナルでも実効的なウェイクワードは常に `"HI M FIVE"` 固定だった。

**変更後**:
```python
def make_setup_kws(kws_text="HI M FIVE") -> Dict[str, Any]:
    ...
    "kws": kws_text,
```
コード上のデフォルト値を `"HI M FIVE"` に変更し、実態と一致させた。
NPUモデルの動作は変わらない。

---

### 2. ウェイク音の変更

**オリジナル**:
```python
"enwake_audio": True,   # StackFlow内蔵ウェイク音を使用
```

**変更後**:
```python
"enwake_audio": False,  # StackFlow内蔵ウェイク音を無効化 (スクリプト側で制御)
```

スクリプト側でウェイク音を制御することで、オンライン/オフラインで異なる音を使い分けます:

| 状態 | ウェイク音 | 生成方法 |
|------|-----------|---------|
| オンライン (初回) | VOICEVOX「はい」(四国めたん ノーマル) | VOICEVOXで生成し `wake_haai.wav` にキャッシュ |
| オンライン (2回目以降) | `wake_haai.wav` (キャッシュ) | ファイル再生 |
| オフライン | `wakeup_en_us.wav` (StackFlowデフォルト) | ファイル再生 |

再生は `aplay -D plughw:0,0` で直接ES8311スピーカーに出力 (HDMIではなくオンボードDAC)。

---

### 3. オンライン/オフライン自動切替

オリジナルには存在しない機能。`eth1` のキャリア状態でネットワーク接続を判定します:

```python
CARRIER_PATHS = [
    "/sys/class/net/eth1/carrier",
    "/sys/class/net/wlan0/carrier",
]

def check_network_available() -> bool:
    for path in CARRIER_PATHS:
        try:
            with open(path) as f:
                if f.read().strip() == "1":
                    return True
        except Exception:
            continue
    return False
```

リクエストごとに判定するため、ネットワークが途中で切断された場合でも次のリクエストから自動的にオフラインモードに切り替わります。

**フォールバック動作**:
1. ネットワーク断 → そのリクエストをオフラインで処理。次のリクエストで再チェックするため、ネットワーク復帰後は自動的にオンラインへ戻る
2. Ollamaへの接続失敗 → ローカルLLMにフォールバック
3. VOICEVOX失敗 → MeloTTSにフォールバック

---

### 4. LLMをHTTP直接呼び出しに変更

**オリジナル**: StackFlow ZMQ経由でローカルLLMに接続 (パイプライン内部で自動処理)
```python
def make_setup_llm(kws_work_id, asr_work_id):
    ...
    "input": [kws_work_id, asr_work_id],  # ZMQで自動ルーティング
```

**変更後**: HTTP (OpenAI互換API) で直接呼び出し
- **オンライン**: Ollama外部サーバー → SOCKS5プロキシ (`socks5h://localhost:1055`) 経由
- **オフライン**: ローカルOpenAI互換API (ベースURL: `http://127.0.0.1:8000`、`/v1/chat/completions` はスクリプトが付加)

これにより、外部の高性能LLMを利用しながら、ネットワーク断時は自動でローカルにフォールバックできます。

---

### 5. TTSをZMQ自動ルーティングから直接呼び出しに変更 (HTTP + TCP)

**オリジナル**: MeloTTS英語をZMQ経由で使用 (LLMの出力が自動的にTTSへルーティング)
```python
def make_setup_melotts(kws_work_id, llm_work_id):
    ...
    "input": [kws_work_id, llm_work_id],  # ZMQ自動ルーティング
    "model": "melotts-en-default-ax650",  # 英語
```

**変更後**:
- **オンライン TTS**: VOICEVOX (HTTP、SOCKS5プロキシ経由) → WAVをffmpegでステレオ48kHz変換 → `aplay`
- **オフライン TTS**: MeloTTS日本語 (TCP直接推論)
  - `input: "tts.utf-8"` (TCP直接モード。ZMQ配列では動作しない)
  - `data` は生のテキスト文字列 (`{"delta":...}` 辞書ではない)

---

### 6. ASR重複出力バグの修正

**オリジナル**: `finish=True` のイベントで `delta` を無条件に追記するため、空の `delta` が来ると最終テキストが欠落することがある。

**変更後**:
```python
if obj == "asr.utf-8.stream" and isinstance(data, dict):
    delta = data.get("delta", "")
    finish = data.get("finish", False)
    if delta and not finish:
        self._asr_text = delta          # 中間結果を保持
    if finish:
        if delta:
            self._asr_text = delta      # finishのdeltaが非空なら更新
        # delta空の場合は最後の中間結果(_asr_text)をそのまま使用
```

`finish=True` の `delta` が空の場合、最後の中間結果をフォールバックとして使用します。

---

### 7. スレッド化

**オリジナル**: 全処理をメインスレッドで直列実行。LLM/TTS処理中はKWS/ASRのメッセージを受信できない。

**変更後**:
- ASR完了後のLLM+TTS呼び出しを別スレッド (`threading.Thread`) で実行
- `TcpJsonClient.send_json` にロック (`threading.Lock`) を追加してスレッドセーフに

```python
t = threading.Thread(target=self._call_and_speak, args=(self._asr_text,), daemon=True)
t.start()
```

---

### 8. CLIオプションの拡充

**オリジナル**: `--host`, `--port`, `--kws` のみ

**変更後**: 以下を追加

| オプション | デフォルト | 説明 |
|-----------|----------|------|
| `--ollama-url` | `$OLLAMA_URL` or `http://localhost:11434` | Ollamaサーバー URL |
| `--ollama-model` | `dsasai/llama3-elyza-jp-8b` | Ollama使用モデル |
| `--socks-proxy` | `socks5h://localhost:1055` | Tailscale SOCKS5プロキシ |
| `--voicevox-url` | `$VOICEVOX_URL` or `http://localhost:50021` | VOICEVOX URL |
| `--speaker-id` | `2` (四国めたん ノーマル) | VOICEVOX話者ID |
| `--local-api-url` | `http://127.0.0.1:8000` | ローカルOpenAI互換API |
| `--local-model` | `qwen2.5-0.5B-Int4-ax650` | オフライン時LLMモデル |
| `--system-prompt` | 日本語アシスタント指示 | LLMシステムプロンプト |

環境変数 `OLLAMA_URL`, `VOICEVOX_URL` にも対応。`.env.local` を `set -a` で読み込むことで設定できます。

---

### 9. 自動起動スクリプトの追加 (`start_ollama_demo.sh`)

**オリジナル**: `rc.local` から直接 `AI_Pyramid_Demo.py` を呼び出し。

**変更後**: `start_ollama_demo.sh` を経由し、以下の準備を行ってから起動:

1. ES8311オーディオコーデックのリセット
2. DACボリュームを60%に設定
3. tailscaled SOCKS5プロキシ (port 1055) が起動するまで待機 (最大60秒、タイムアウト後も続行)
4. llm-sys (port 10001) が起動するまで待機 (最大60秒、タイムアウト後も続行)
5. `.env.local` を `set -a` で読み込み (全変数をexport)
6. `AI_Pyramid_Demo_ollama.py` を起動、ログを `/tmp/demo_ollama.log` に出力

---

## 実行・確認方法

### 手動実行

```sh
# デバイス上で直接実行 (デバッグ用)
cd /usr/local/m5stack/bin
set -a && source .env.local && set +a
python3 AI_Pyramid_Demo_ollama.py
```

### 自動起動経由

```sh
# rc.local から呼び出されるが、手動でも実行可能
bash /usr/local/m5stack/bin/start_ollama_demo.sh
```

### ログ確認

```sh
tail -f /tmp/demo_ollama.log
```

### 動作確認

```sh
# StackFlowサービスが起動しているか
ss -lntp | grep -E '10001|8000'

# Tailscale SOCKS5プロキシが起動しているか
ss -lntp | grep 1055

# オーディオデバイスの確認 (card 0 = ES8311 が表示されること)
aplay -l
```

---

## 既知の制約・注意事項

| 項目 | 内容 |
|------|------|
| ウェイクワード | `"HI M FIVE"` 固定 (NPUモデルに焼き込み済み、変更不可) |
| オフライン品質 | `qwen2.5-0.5B-Int4-ax650` は0.5Bモデルのため日本語品質に限界あり |
| SOCKS5プロキシ | Tailscaleのユーザースペースネットワーキング制限により必須 |
| オーディオデバイス | `aplay -D plughw:0,0` でES8311 (card 0) を明示指定必要。`default` はHDMI (card 2) になる |
| VOICEVOX WAV変換 | モノラル24kHz → ステレオ48kHz変換に `ffmpeg` が必要 |
| ネットワーク判定対象インターフェース | `eth1` または `wlan0` のいずれかに carrier があればオンライン判定。どちらか一方のみの接続でも動作する |
| HTTPタイムアウト | SOCKS5経由 (Ollama / VOICEVOX): 120秒、ローカルAPI直接接続: 30秒 |
| ログ記録内容 | ASRテキストとLLM応答全文が stdout および `/tmp/demo_ollama.log` に記録される |
