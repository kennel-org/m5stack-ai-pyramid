#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# AI Pyramid Demo - Japanese voice assistant with automatic fallback
#
# Online:  KWS → ASR (on-device) → Ollama (x1ai) → VOICEVOX (x1ai) → Speaker
# Offline: KWS → ASR (on-device) → Local LLM (on-device) → MeloTTS (on-device) → Speaker
#
# Connectivity is checked per request. If external services are unreachable,
# the system automatically falls back to on-device processing.

import argparse
import json
import os
import socket
import subprocess
import tempfile
import time
import uuid
import threading
from typing import Any, Dict, Optional
from urllib.parse import quote, urlparse

WAKE_WAV_PATH = "/usr/local/m5stack/bin/wake_haai.wav"
DEFAULT_WAKE_WAV = "/opt/m5stack/data/audio/wakeup_en_us.wav"


# --- HTTP helpers ---

def _socks_http(method: str, url: str, socks_proxy: str,
                body: bytes = b"", content_type: str = "application/json",
                timeout: int = 120) -> bytes:
    """Make an HTTP request via SOCKS5 proxy, return raw response body."""
    import socks as _socks

    proxy_host, proxy_port = socks_proxy.replace(
        "socks5://", "").replace("socks5h://", "").split(":")
    proxy_port = int(proxy_port)

    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port or 80
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query

    s = _socks.socksocket()
    s.set_proxy(_socks.SOCKS5, proxy_host, proxy_port)
    s.settimeout(timeout)
    s.connect((host, port))

    headers = (
        f"{method} {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    ).encode("utf-8") + body
    s.sendall(headers)

    data = b""
    while True:
        try:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        except Exception:
            break
    s.close()

    return _parse_http_body(data)


def _local_http(method: str, url: str,
                body: bytes = b"", content_type: str = "application/json",
                timeout: int = 30) -> bytes:
    """Make a direct HTTP request (no proxy), return raw response body."""
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query

    s = socket.create_connection((host, port), timeout=timeout)
    s.settimeout(timeout)

    headers = (
        f"{method} {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    ).encode("utf-8") + body
    s.sendall(headers)

    data = b""
    while True:
        try:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        except Exception:
            break
    s.close()

    return _parse_http_body(data)


def _parse_http_body(data: bytes) -> bytes:
    """Extract body from raw HTTP response, handling chunked encoding."""
    parts = data.split(b"\r\n\r\n", 1)
    if len(parts) < 2:
        return b""
    raw_body = parts[1]
    hdr = parts[0].decode("utf-8", errors="replace").lower()
    if "transfer-encoding: chunked" in hdr:
        decoded = b""
        buf = raw_body
        while buf:
            line_end = buf.find(b"\r\n")
            if line_end == -1:
                break
            size_str = buf[:line_end].decode("utf-8").strip()
            if not size_str:
                buf = buf[line_end + 2:]
                continue
            chunk_size = int(size_str, 16)
            if chunk_size == 0:
                break
            decoded += buf[line_end + 2:line_end + 2 + chunk_size]
            buf = buf[line_end + 2 + chunk_size + 2:]
        raw_body = decoded
    return raw_body


# --- Connectivity check ---

NET_CARRIER_PATH = "/sys/class/net/eth1/carrier"


def check_network_available() -> bool:
    """Check if the network cable is physically connected (carrier detect)."""
    try:
        with open(NET_CARRIER_PATH) as f:
            return f.read().strip() == "1"
    except Exception:
        return False


# --- LLM clients ---

def ollama_chat(prompt: str, system_prompt: str, model: str,
                ollama_url: str, socks_proxy: str, max_tokens: int = 256) -> str:
    """Call Ollama chat API via SOCKS5 proxy."""
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": {"num_predict": max_tokens},
    }).encode("utf-8")

    body = _socks_http("POST", f"{ollama_url}/v1/chat/completions",
                       socks_proxy, payload)
    resp = json.loads(body.decode("utf-8", errors="replace"))
    return resp["choices"][0]["message"]["content"]


def local_llm_chat(prompt: str, system_prompt: str, model: str,
                   local_api_url: str, max_tokens: int = 128) -> str:
    """Call local OpenAI-compatible API (no proxy needed)."""
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
    }).encode("utf-8")

    body = _local_http("POST", f"{local_api_url}/v1/chat/completions", payload)
    resp = json.loads(body.decode("utf-8", errors="replace"))
    return resp["choices"][0]["message"]["content"]


# --- TTS clients ---

def voicevox_speak(text: str, voicevox_url: str, socks_proxy: str,
                   speaker_id: int = 0) -> Optional[bytes]:
    """Synthesize speech via VOICEVOX API, return WAV bytes."""
    query_url = f"{voicevox_url}/audio_query?text={quote(text)}&speaker={speaker_id}"
    query_body = _socks_http("POST", query_url, socks_proxy, timeout=30)
    if not query_body:
        return None

    synth_url = f"{voicevox_url}/synthesis?speaker={speaker_id}"
    wav_data = _socks_http("POST", synth_url, socks_proxy,
                           body=query_body, timeout=60)
    if not wav_data or len(wav_data) < 44:
        return None

    return wav_data


def play_wav_on_device(wav_data: bytes):
    """Play WAV data on the device speaker via ffmpeg (stereo convert) + aplay."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(wav_data)
        src_path = f.name
    dst_path = src_path.replace(".wav", "_stereo.wav")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", src_path, "-ac", "2", "-ar", "48000", dst_path],
            capture_output=True, timeout=30,
        )
        result = subprocess.run(
            ["aplay", "-D", "plughw:0,0", dst_path],
            capture_output=True, timeout=60,
        )
        if result.returncode != 0:
            print(f"[aplay stderr] {result.stderr.decode(errors='replace')}")
    except Exception as e:
        print(f"[play error] {e}")
    finally:
        for p in (src_path, dst_path):
            try:
                os.unlink(p)
            except OSError:
                pass


# --- StackFlow TCP client ---

class TcpJsonClient:
    def __init__(self, host="127.0.0.1", port=10001, timeout=60.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self._rx_buf = b""
        self._lock = threading.Lock()

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(None)

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def send_json(self, payload: Dict[str, Any]):
        assert self.sock is not None
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            self.sock.sendall(data)

    def recv_json(self) -> Dict[str, Any]:
        assert self.sock is not None
        while True:
            if b"\n" in self._rx_buf:
                line, self._rx_buf = self._rx_buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                return json.loads(line.decode("utf-8", errors="replace"))
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Server closed connection")
            self._rx_buf += chunk

    def recv_json_stream(self):
        while True:
            yield self.recv_json()


def new_request_id() -> str:
    return str(uuid.uuid4())


def assert_ok(resp: Dict[str, Any]):
    err = resp.get("error") or {}
    code = err.get("code", 0)
    msg = err.get("message", "")
    if code != 0:
        raise RuntimeError(f"Server error code={code}, message={msg}")


# --- StackFlow setup messages ---

def make_setup_kws(kws_text="HI M FIVE") -> Dict[str, Any]:
    return {
        "request_id": new_request_id(),
        "work_id": "kws",
        "action": "setup",
        "object": "kws.setup",
        "data": {
            "model": "kws-ax650",
            "response_format": "kws.bool",
            "input": ["buttons_thread", "sys.pcm"],
            "enoutput": True,
            "kws": kws_text,
            "enwake_audio": False,
        },
    }


def make_setup_asr(kws_work_id: str) -> Dict[str, Any]:
    return {
        "request_id": new_request_id(),
        "work_id": "asr",
        "action": "setup",
        "object": "asr.setup",
        "data": {
            "model": "sense-voice-small-10s-ax650",
            "response_format": "asr.utf-8.stream",
            "input": [kws_work_id, "sys.pcm"],
            "enoutput": True,
        },
    }


def make_exit(work_id: str) -> Dict[str, Any]:
    return {"request_id": new_request_id(), "work_id": work_id, "action": "exit"}


# --- Main App ---

class App:
    def __init__(self, host: str, port: int, kws_text: str,
                 ollama_url: str, ollama_model: str, socks_proxy: str,
                 system_prompt: str, voicevox_url: str, speaker_id: int,
                 local_api_url: str, local_model: str):
        self.client = TcpJsonClient(host, port)
        self.kws_text = kws_text
        self.ollama_url = ollama_url
        self.ollama_model = ollama_model
        self.socks_proxy = socks_proxy
        self.system_prompt = system_prompt
        self.voicevox_url = voicevox_url
        self.speaker_id = speaker_id
        self.local_api_url = local_api_url
        self.local_model = local_model
        self.workids: Dict[str, Optional[str]] = {
            "kws": None, "asr": None, "melotts": None
        }
        self.created = []
        self._asr_text = ""
        self._wake_wav_ready = False

    def _add_created(self, wid: Optional[str]):
        if wid and wid not in self.created:
            self.created.append(wid)

    def setup_pipeline(self):
        # KWS — built-in wake audio always disabled; we handle it ourselves
        online = check_network_available()
        self.client.send_json(make_setup_kws(self.kws_text))
        resp = self.client.recv_json()
        assert_ok(resp)
        self.workids["kws"] = resp.get("work_id")
        self._add_created(self.workids["kws"])
        print(f"[setup] KWS: {self.workids['kws']}")

        # ASR
        self.client.send_json(make_setup_asr(self.workids["kws"]))
        resp = self.client.recv_json()
        assert_ok(resp)
        self.workids["asr"] = resp.get("work_id")
        self._add_created(self.workids["asr"])
        print(f"[setup] ASR: {self.workids['asr']}")

        # MeloTTS (always available for fallback)
        self.client.send_json({
            "request_id": new_request_id(),
            "work_id": "melotts",
            "action": "setup",
            "object": "melotts.setup",
            "data": {
                "model": "melotts-ja-jp-ax650",
                "response_format": "sys.pcm",
                "input": "tts.utf-8",
                "enoutput": False,
            },
        })
        resp = self.client.recv_json()
        assert_ok(resp)
        self.workids["melotts"] = resp.get("work_id")
        self._add_created(self.workids["melotts"])
        print(f"[setup] MeloTTS: {self.workids['melotts']} (fallback)")

        mode = "ONLINE" if online else "OFFLINE"

        # Prepare VOICEVOX wake sound ("はい") — generate once, reuse from file
        if os.path.isfile(WAKE_WAV_PATH):
            self._wake_wav_ready = True
            print(f"[setup] Wake sound: {WAKE_WAV_PATH} (cached)")
        elif online:
            try:
                wav = voicevox_speak("はい", self.voicevox_url,
                                     self.socks_proxy, self.speaker_id)
                if wav and len(wav) > 44:
                    # Convert to stereo 48kHz and save
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                        f.write(wav)
                        tmp_path = f.name
                    ret = subprocess.run(
                        ["ffmpeg", "-y", "-i", tmp_path,
                         "-ac", "2", "-ar", "48000", WAKE_WAV_PATH],
                        capture_output=True, timeout=30,
                    )
                    os.unlink(tmp_path)
                    if ret.returncode == 0:
                        self._wake_wav_ready = True
                        print(f"[setup] Wake sound: generated and saved to {WAKE_WAV_PATH}")
                    else:
                        print(f"[setup] Wake sound: ffmpeg failed: {ret.stderr.decode(errors='replace')}")
                else:
                    print("[setup] Wake sound: VOICEVOX returned empty audio")
            except Exception as e:
                print(f"[setup] Wake sound: generation failed: {e}")
        else:
            print("[setup] Wake sound: offline, using default StackFlow wake audio")

        print(f"[setup] Pipeline ready. Mode: {mode}")
        print(f"[setup] Say '{self.kws_text}' or press button.")
        print(f"[setup] Online:  LLM={self.ollama_model} TTS=VOICEVOX(speaker={self.speaker_id})")
        print(f"[setup] Offline: LLM={self.local_model} TTS=MeloTTS")

    def _is_online(self) -> bool:
        return check_network_available()

    def _speak_voicevox(self, text: str) -> bool:
        """Try VOICEVOX TTS. Returns True if successful."""
        try:
            wav = voicevox_speak(text, self.voicevox_url, self.socks_proxy,
                                self.speaker_id)
            if wav:
                print(f"[VOICEVOX] Got {len(wav)} bytes, playing...")
                play_wav_on_device(wav)
                return True
        except Exception as e:
            print(f"[VOICEVOX error] {e}")
        return False

    def _speak_melotts(self, text: str):
        """Speak via on-device MeloTTS."""
        if self.workids.get("melotts"):
            self.client.send_json({
                "request_id": new_request_id(),
                "work_id": self.workids["melotts"],
                "action": "inference",
                "object": "tts.utf-8",
                "data": text,
            })
            print("[MeloTTS] Sent to on-device synthesis")

    def _call_and_speak(self, user_text: str):
        """Get LLM response and speak it, with automatic fallback."""
        online = self._is_online()
        mode = "ONLINE" if online else "OFFLINE"
        print(f"\n[{mode}] Processing: {user_text}")

        # --- LLM ---
        response = ""
        if online:
            try:
                print(f"[LLM] Calling Ollama ({self.ollama_model})...")
                response = ollama_chat(
                    prompt=user_text,
                    system_prompt=self.system_prompt,
                    model=self.ollama_model,
                    ollama_url=self.ollama_url,
                    socks_proxy=self.socks_proxy,
                    max_tokens=128,
                )
                print(f"[LLM] Ollama: {response}")
            except Exception as e:
                print(f"[LLM] Ollama failed: {e}, falling back to local")
                online = False

        if not online:
            try:
                print(f"[LLM] Calling local ({self.local_model})...")
                response = local_llm_chat(
                    prompt=user_text,
                    system_prompt=self.system_prompt,
                    model=self.local_model,
                    local_api_url=self.local_api_url,
                    max_tokens=128,
                )
                print(f"[LLM] Local: {response}")
            except Exception as e:
                print(f"[LLM] Local also failed: {e}")
                response = "すみません、応答を取得できませんでした。"

        if not response:
            return

        # --- TTS ---
        if online:
            print("[TTS] Trying VOICEVOX...")
            if not self._speak_voicevox(response):
                print("[TTS] VOICEVOX failed, falling back to MeloTTS")
                self._speak_melotts(response)
        else:
            self._speak_melotts(response)

    def handle_message(self, msg: Dict[str, Any]):
        assert_ok(msg)
        obj = msg.get("object")
        data = msg.get("data")

        if obj == "kws.bool" and data is True:
            self._asr_text = ""
            online = self._is_online()
            if self._wake_wav_ready and online:
                wav_path = WAKE_WAV_PATH
                label = "VOICEVOX"
            else:
                wav_path = DEFAULT_WAKE_WAV
                label = "default"
            print(f"\n[KWS] Triggered! (online={online}, wake={label}) Listening...")

            def _play_wake(p, l):
                r = subprocess.run(
                    ["aplay", "-D", "plughw:0,0", p],
                    capture_output=True, timeout=10,
                )
                if r.returncode != 0:
                    print(f"[KWS] wake aplay failed ({l}): {r.stderr.decode(errors='replace')}")

            threading.Thread(target=_play_wake, args=(wav_path, label), daemon=True).start()
            return

        if obj == "asr.utf-8.stream" and isinstance(data, dict):
            delta = data.get("delta", "")
            finish = data.get("finish", False)
            if delta and not finish:
                # Intermediate result — keep latest as fallback
                self._asr_text = delta
                print(f"\r[ASR] ... {delta}", end="", flush=True)
            if finish:
                # Final result — use delta if non-empty, otherwise keep last intermediate
                if delta:
                    self._asr_text = delta
                print(f"\n[ASR] Complete: {self._asr_text}")
                if self._asr_text.strip():
                    t = threading.Thread(
                        target=self._call_and_speak,
                        args=(self._asr_text,),
                        daemon=True,
                    )
                    t.start()
            return

    def run(self):
        self.client.connect()
        try:
            self.setup_pipeline()
            for msg in self.client.recv_json_stream():
                self.handle_message(msg)
        finally:
            for wid in reversed(self.created):
                try:
                    self.client.send_json(make_exit(wid))
                except Exception:
                    pass
            self.client.close()


def main():
    ap = argparse.ArgumentParser(
        description="AI Pyramid Japanese Voice Assistant (online/offline)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=10001)
    ap.add_argument("--kws", default="HI M FIVE")
    # Online (external) settings
    ap.add_argument("--ollama-url",
                     default=os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ap.add_argument("--ollama-model", default="dsasai/llama3-elyza-jp-8b")
    ap.add_argument("--socks-proxy", default="socks5h://localhost:1055")
    ap.add_argument("--voicevox-url",
                     default=os.environ.get("VOICEVOX_URL", "http://localhost:50021"))
    ap.add_argument("--speaker-id", type=int, default=2,
                     help="VOICEVOX speaker ID (default: 2 = 四国めたん ノーマル)")
    # Offline (local) settings
    ap.add_argument("--local-api-url", default="http://127.0.0.1:8000")
    ap.add_argument("--local-model", default="qwen2.5-0.5B-Int4-ax650")
    # Common
    ap.add_argument("--system-prompt",
                     default="あなたは音声アシスタントです。ユーザーの質問に日本語で簡潔に回答してください。回答は2〜3文程度にまとめてください。")
    args = ap.parse_args()

    App(
        host=args.host,
        port=args.port,
        kws_text=args.kws,
        ollama_url=args.ollama_url,
        ollama_model=args.ollama_model,
        socks_proxy=args.socks_proxy,
        system_prompt=args.system_prompt,
        voicevox_url=args.voicevox_url,
        speaker_id=args.speaker_id,
        local_api_url=args.local_api_url,
        local_model=args.local_model,
    ).run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
