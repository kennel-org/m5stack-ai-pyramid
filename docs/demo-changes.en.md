# AI_Pyramid_Demo_ollama.py — Changes from the Original

> **Author**: [@kennel_org](https://x.com/kennel_org)

`AI_Pyramid_Demo_ollama.py` is a derivative script based on the M5Stack official sample
`AI_Pyramid_Demo.py`, extended with Japanese language support, external service integration,
and automatic online/offline switching.

> **Where to find the original script**:
> `AI_Pyramid_Demo.py` is included in the official firmware image distributed by M5Stack.
> The image can be downloaded from [AI Pyramid Image Flashing — docs.m5stack.com](https://docs.m5stack.com/en/stackflow/ai_pyramid/image).
>
> | Item | Detail |
> |------|--------|
> | Download page | https://docs.m5stack.com/en/stackflow/ai_pyramid/image |
> | Verified version | `AI_Pyramid_emmc_ubuntu_rootfs_desktop_V3.6.4` |
> | Verified on | 2026-02-21 |
> | Script path | Inside `.axp` ZIP: `rootfs_sparse.ext4` → `/usr/local/m5stack/bin/AI_Pyramid_Demo.py` |

---

## Prerequisites

### Online Mode

| Type | Requirement | Notes |
|------|-------------|-------|
| **External API** | Ollama server with `dsasai/llama3-elyza-jp-8b` (or any model) | Must be reachable via Tailscale |
| **External API** | VOICEVOX engine (speaker_id=2: Shikoku Metan Normal) | Same |
| **On-device** | Tailscale in userspace networking mode, SOCKS5 proxy at `localhost:1055` | Required — `/dev/net/tun` is absent on this device |
| **Env var** | `OLLAMA_URL` — Ollama server URL | Set in `/usr/local/m5stack/bin/.env.local`, sourced with `set -a` |
| **Env var** | `VOICEVOX_URL` — VOICEVOX server URL | Same |

Minimal `.env.local` example:
```sh
OLLAMA_URL=http://<OLLAMA_SERVER_TAILSCALE_IP>:11434
VOICEVOX_URL=http://<VOICEVOX_SERVER_TAILSCALE_IP>:50021
```

> **Note**: `.env.local` is loaded by `start_ollama_demo.sh` via `set -a && source .env.local`,
> not by the Python script itself. For manual runs, source the file beforehand.

### Offline Mode

| Type | Requirement | Notes |
|------|-------------|-------|
| **StackFlow** | `llm-sys` (port 10001) | `start_ollama_demo.sh` waits for this |
| **StackFlow** | `llm-openai-api` (port 8000) — local OpenAI-compatible API | Requires `qwen2.5-0.5B-Int4-ax650` model |
| **StackFlow** | `llm-melotts` + `melotts-ja-jp-ax650` model | Required for Japanese TTS |

### System Packages and Python Libraries

| Type | Package | Purpose |
|------|---------|---------|
| **apt** | `ffmpeg` | Convert VOICEVOX WAV (mono 24 kHz) to stereo 48 kHz |
| **apt** | `alsa-utils` (`aplay`, `amixer`) | Audio playback and volume control (used by `start_ollama_demo.sh`) |
| **apt** | `iproute2` (`ss`) | Port readiness check (used by `start_ollama_demo.sh`) |
| **pip** | `pysocks` | SOCKS5 socket transport (`import socks` used directly) |

---

## Pipeline Comparison

| Item | Original (`AI_Pyramid_Demo.py`) | This Script (`AI_Pyramid_Demo_ollama.py`) |
|------|---------------------------------|------------------------------------------|
| **Language** | English only | Japanese (both online and offline) |
| **KWS** | `kws-ax650` NPU | Same |
| **Wake word** | Code default `"HI PYRAMID"`, but NPU bakes in `"HI M FIVE"` — effective value was always fixed | Code default updated to `"HI M FIVE"` to match reality |
| **ASR** | `sense-voice-small-10s-ax650` | Same |
| **LLM (online)** | *(none)* | Ollama external server (via SOCKS5 proxy) |
| **LLM (offline)** | `qwen2.5-0.5B-Int4-ax650` (StackFlow ZMQ) | `qwen2.5-0.5B-Int4-ax650` (OpenAI-compatible API) |
| **TTS (online)** | *(none)* | VOICEVOX (via SOCKS5 proxy, WAV playback) |
| **TTS (offline)** | `melotts-en-default-ax650` (English, ZMQ) | `melotts-ja-jp-ax650` (Japanese, direct TCP) |
| **Transport** | All via StackFlow ZMQ internal pipeline | KWS/ASR via StackFlow; LLM/TTS via direct HTTP |
| **Auto-start** | Direct from rc.local | Via `start_ollama_demo.sh` |

---

## Change Details

### 1. Code Default Wake Word Aligned with Reality

**Original**:
```python
def make_setup_kws(kws_text="HI PYRAMID") -> Dict[str, Any]:
    ...
    "kws": kws_text,
```
The `--kws` CLI option allows changing the string, but it has no effect in practice.
The `kws-ax650` NPU model has `"HI M FIVE"` baked in as its wake word; any text passed
via the `kws` parameter is silently ignored by the NPU.
This means even in the original script, the effective wake word was always `"HI M FIVE"`.

**After**:
```python
def make_setup_kws(kws_text="HI M FIVE") -> Dict[str, Any]:
    ...
    "kws": kws_text,
```
The code default is updated to `"HI M FIVE"` to match the actual NPU behavior.
The NPU model itself is unchanged.

---

### 2. Wake Audio Change

**Original**:
```python
"enwake_audio": True,   # Use StackFlow built-in wake sound
```

**After**:
```python
"enwake_audio": False,  # Disable StackFlow built-in wake sound (controlled by script)
```

The script controls the wake sound itself, allowing different sounds for online and offline:

| State | Wake Sound | How Generated |
|-------|-----------|---------------|
| Online (first time) | VOICEVOX "はい" (Shikoku Metan Normal) | Generated via VOICEVOX, cached as `wake_haai.wav` |
| Online (subsequent) | `wake_haai.wav` (cached) | File playback |
| Offline | `wakeup_en_us.wav` (StackFlow default) | File playback |

Playback uses `aplay -D plughw:0,0` to output directly to the ES8311 speaker (onboard DAC, not HDMI).

---

### 3. Automatic Online/Offline Switching

This feature does not exist in the original. Network availability is determined by the carrier
state of `eth1`:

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

Since the check runs on every request, the system automatically switches to offline mode on the
next request if the network is disconnected mid-session.

**Fallback behavior**:
1. No carrier on eth1 → that request is handled offline; the next request re-checks, so the system returns online automatically once connectivity is restored
2. Ollama connection failure → falls back to local LLM
3. VOICEVOX failure → falls back to MeloTTS

---

### 4. LLM Changed to Direct HTTP Call

**Original**: Connects to local LLM via StackFlow ZMQ (automatically handled inside the pipeline)
```python
def make_setup_llm(kws_work_id, asr_work_id):
    ...
    "input": [kws_work_id, asr_work_id],  # Auto-routed via ZMQ
```

**After**: Direct HTTP call using the OpenAI-compatible API
- **Online**: Ollama external server → via SOCKS5 proxy (`socks5h://localhost:1055`)
- **Offline**: Local OpenAI-compatible API (base URL: `http://127.0.0.1:8000`; `/v1/chat/completions` is appended by the script)

This allows using a high-performance external LLM while automatically falling back to local
inference when the network is unavailable.

---

### 5. TTS Changed from ZMQ Auto-Pipeline to Direct Calls (HTTP + TCP)

**Original**: MeloTTS (English) via ZMQ (LLM output automatically routed to TTS)
```python
def make_setup_melotts(kws_work_id, llm_work_id):
    ...
    "input": [kws_work_id, llm_work_id],  # ZMQ auto-routing
    "model": "melotts-en-default-ax650",  # English
```

**After**:
- **Online TTS**: VOICEVOX (HTTP via SOCKS5 proxy) → WAV converted to stereo 48 kHz with ffmpeg → `aplay`
- **Offline TTS**: MeloTTS Japanese (direct TCP inference)
  - `input: "tts.utf-8"` (direct TCP mode — array of work_ids does not work)
  - `data` is a raw text string (not a `{"delta":...}` dict)

---

### 6. ASR Duplicate Output Bug Fix

**Original**: Unconditionally appends `delta` on `finish=True` events, which could cause the final
text to be lost when an empty `delta` arrives.

**After**:
```python
if obj == "asr.utf-8.stream" and isinstance(data, dict):
    delta = data.get("delta", "")
    finish = data.get("finish", False)
    if delta and not finish:
        self._asr_text = delta          # Keep intermediate result
    if finish:
        if delta:
            self._asr_text = delta      # Update if finish delta is non-empty
        # If delta is empty, use the last intermediate result (_asr_text) as-is
```

When the `delta` in a `finish=True` event is empty, the last intermediate result is used as a
fallback.

---

### 7. Threading

**Original**: All processing runs serially on the main thread. KWS/ASR messages cannot be
received while LLM/TTS is running.

**After**:
- LLM + TTS calls after ASR completion run in a separate thread (`threading.Thread`)
- A lock (`threading.Lock`) is added to `TcpJsonClient.send_json` for thread safety

```python
t = threading.Thread(target=self._call_and_speak, args=(self._asr_text,), daemon=True)
t.start()
```

---

### 8. Expanded CLI Options

**Original**: `--host`, `--port`, `--kws` only

**After**: The following options are added

| Option | Default | Description |
|--------|---------|-------------|
| `--ollama-url` | `$OLLAMA_URL` or `http://localhost:11434` | Ollama server URL |
| `--ollama-model` | `dsasai/llama3-elyza-jp-8b` | Ollama model to use |
| `--socks-proxy` | `socks5h://localhost:1055` | Tailscale SOCKS5 proxy |
| `--voicevox-url` | `$VOICEVOX_URL` or `http://localhost:50021` | VOICEVOX URL |
| `--speaker-id` | `2` (Shikoku Metan Normal) | VOICEVOX speaker ID |
| `--local-api-url` | `http://127.0.0.1:8000` | Local OpenAI-compatible API |
| `--local-model` | `qwen2.5-0.5B-Int4-ax650` | Offline LLM model |
| `--system-prompt` | Japanese assistant instruction | LLM system prompt |

Environment variables `OLLAMA_URL` and `VOICEVOX_URL` are also supported. They can be set by
sourcing `.env.local` with `set -a`.

---

### 9. Auto-Start Script Added (`start_ollama_demo.sh`)

**Original**: `rc.local` calls `AI_Pyramid_Demo.py` directly.

**After**: `start_ollama_demo.sh` performs the following preparation before launching:

1. Reset the ES8311 audio codec
2. Set DAC volume to 60%
3. Wait for the tailscaled SOCKS5 proxy (port 1055) to come up (up to 60 seconds; continues regardless on timeout)
4. Wait for llm-sys (port 10001) to come up (up to 60 seconds; continues regardless on timeout)
5. Source `.env.local` with `set -a` (exports all variables)
6. Start `AI_Pyramid_Demo_ollama.py`, logging output to `/tmp/demo_ollama.log`

---

## How to Run and Verify

### Manual Run (for debugging)

```sh
cd /usr/local/m5stack/bin
set -a && source .env.local && set +a
python3 AI_Pyramid_Demo_ollama.py
```

### Via Auto-Start Script

```sh
bash /usr/local/m5stack/bin/start_ollama_demo.sh
```

### Log Monitoring

```sh
tail -f /tmp/demo_ollama.log
```

### Health Checks

```sh
# Verify StackFlow services are listening
ss -lntp | grep -E '10001|8000'

# Verify Tailscale SOCKS5 proxy is up
ss -lntp | grep 1055

# Verify audio device (card 0 = ES8311 should appear)
aplay -l
```

---

## Known Limitations

| Item | Detail |
|------|--------|
| Wake word | Fixed at `"HI M FIVE"` (baked into the NPU model, cannot be changed) |
| Offline quality | `qwen2.5-0.5B-Int4-ax650` is a 0.5B model; Japanese response quality is limited |
| SOCKS5 proxy | Required due to Tailscale userspace networking constraints |
| Audio device | `aplay -D plughw:0,0` must be specified explicitly for ES8311 (card 0); `default` maps to HDMI (card 2) |
| VOICEVOX WAV conversion | `ffmpeg` is required to convert mono 24 kHz → stereo 48 kHz |
| Network detection interfaces | Online if either `eth1` or `wlan0` has a carrier. Either interface alone is sufficient |
| HTTP timeouts | SOCKS5 connections (Ollama / VOICEVOX): 120 s; local API direct connections: 30 s |
| Log content | Full ASR text and LLM responses are logged verbatim to stdout and `/tmp/demo_ollama.log` |
