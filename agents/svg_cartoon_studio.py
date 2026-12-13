#!/usr/bin/env python3
"""
AIRA Studio OS v7.0 — Dynamic 2D SVG Cartoon Studio (Paper Billions / 1754.mp4 Engine)
--------------------------------------------------------------------------------------
Zero external image APIs. Zero rate limits. Zero melted faces. 100% 30fps animated 2D SVG:
  - 12 distinct animated 2D SVG worlds (Kael dynamically assigns per beat, auto-diversified)
  - 6 brand-isolated 2D cartoon casts with REAL audio-driven WAV RMS lip-sync,
    natural blinking eyes, 5 expressive moods, and gesturing arms
  - Pro video editing: whip-pan cuts, impact camera shake, 0.12s flash cuts, pop-up props
  - Real studio BGM with 0.25s dramatic twist silence-drop + beat-synced SFX
  - Pure Python stdlib CDP WebSocket + Headless Chromium + FFmpeg (zero pip/npm installs)
"""

import base64
import json
import math
import os
import re
import socket
import struct
import subprocess
import time
import urllib.request
import wave
from pathlib import Path
import numpy as np

W, H = 1080, 1920
FPS = 30
SR = 44100

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BGM_DIR = ASSETS_DIR / "bgm"
SFX_DIR = ASSETS_DIR / "sfx"

VALID_WORLDS = (
    "cozy_room",
    "city_street",
    "bank_vault",
    "mystery_desk",
    "anime_clash",
    "phone_alert",
    "night_forest",
    "campus_library",
    "world_map",
    "news_studio",
    "lab_machine",
    "cta_comment",
)

BRAND_THEMES = {
    "college_romance": {
        "bgm": "bgm_romance.mp3",
        "accent": "#f43f5e",
        "accent_soft": "#fda4af",
        "bg_top": "#1f121a",
        "bg_bot": "#0e0a12",
        "default_sfx": "chime",
        "tag": "KAHAANI & BOOKS",
        "cast_a": {"shirt": "#2563eb", "hair": "#1c1917", "skin": "#f1c27d", "glasses": False},
        "cast_b": {"shirt": "#be123c", "hair": "#292524", "skin": "#f5cba7", "glasses": False, "long_hair": True},
        "default_worlds": ["campus_library", "cozy_room", "city_street", "phone_alert", "anime_clash"],
        "cta_word": "KABIR OR MEERA",
    },
    "what_if_host": {
        "bgm": "bgm_whatif.mp3",
        "accent": "#f59e0b",
        "accent_soft": "#fde68a",
        "bg_top": "#1c1710",
        "bg_bot": "#0d0c14",
        "default_sfx": "pop",
        "tag": "KYA HOTA AGAR",
        "cast_a": {"shirt": "#eab308", "hair": "#1c1917", "skin": "#f1c27d", "glasses": True},
        "cast_b": {"shirt": "#0ea5e9", "hair": "#292524", "skin": "#e0ac69", "glasses": False},
        "default_worlds": ["cozy_room", "city_street", "world_map", "lab_machine", "news_studio", "anime_clash"],
        "cta_word": "YES OR NO",
    },
    "interactive_thriller": {
        "bgm": "bgm_thriller.mp3",
        "accent": "#ef4444",
        "accent_soft": "#fca5a5",
        "bg_top": "#161115",
        "bg_bot": "#08090f",
        "default_sfx": "boom",
        "tag": "AAGE KYA HOGA",
        "cast_a": {"shirt": "#78716c", "hair": "#1c1917", "skin": "#e0ac69", "glasses": False},
        "cast_b": {"shirt": "#1e293b", "hair": "#0f172a", "skin": "#d6a477", "glasses": False},
        "default_worlds": ["night_forest", "mystery_desk", "phone_alert", "cozy_room", "anime_clash"],
        "cta_word": "A OR B",
    },
    "finance_visual": {
        "bgm": "bgm_finance.mp3",
        "accent": "#10b981",
        "accent_soft": "#6ee7b7",
        "bg_top": "#0d1a16",
        "bg_bot": "#070d0c",
        "default_sfx": "ding",
        "tag": "PAISA & DIMAG",
        "cast_a": {"shirt": "#059669", "hair": "#1c1917", "skin": "#f1c27d", "glasses": True},
        "cast_b": {"shirt": "#dc2626", "hair": "#292524", "skin": "#e0ac69", "glasses": False},
        "default_worlds": ["bank_vault", "phone_alert", "cozy_room", "mystery_desk", "city_street", "anime_clash"],
        "cta_word": "SAFE",
    },
    "cinema_decode": {
        "bgm": "bgm_cinema.mp3",
        "accent": "#a855f7",
        "accent_soft": "#d8b4fe",
        "bg_top": "#191124",
        "bg_bot": "#0a0812",
        "default_sfx": "reveal",
        "tag": "CINEDECODE 2D",
        "cast_a": {"shirt": "#6d28d9", "hair": "#1c1917", "skin": "#f1c27d", "glasses": False},
        "cast_b": {"shirt": "#0f172a", "hair": "#27272a", "skin": "#e5b887", "glasses": True},
        "default_worlds": ["mystery_desk", "cozy_room", "news_studio", "anime_clash", "city_street", "phone_alert"],
        "cta_word": "GENIUS",
    },
    "engineering_cutaway": {
        "bgm": "bgm_engineering.mp3",
        "accent": "#38bdf8",
        "accent_soft": "#bae6fd",
        "bg_top": "#0c1826",
        "bg_bot": "#060b14",
        "default_sfx": "whoosh",
        "tag": "HOW THE WORLD WORKS",
        "cast_a": {"shirt": "#0284c7", "hair": "#1e293b", "skin": "#f3c69f", "glasses": True},
        "cast_b": {"shirt": "#f97316", "hair": "#292524", "skin": "#e5b887", "glasses": False},
        "default_worlds": ["lab_machine", "world_map", "city_street", "news_studio", "anime_clash"],
        "cta_word": "NEXT",
    },
}


# ---------------------------------------------------------------------------
# Audio Helpers (WAV RMS Envelope + Pro Studio BGM/SFX with Twist Silence-Drop)
# ---------------------------------------------------------------------------
def load_wav_envelope(wav_path: Path, fps: int = FPS) -> tuple:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr, n_ch, n_frames = wf.getframerate(), wf.getnchannels(), wf.getnframes()
            raw = wf.readframes(n_frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if n_ch > 1:
            samples = samples.reshape(-1, n_ch).mean(axis=1)
        dur = len(samples) / float(sr)
        total_f = max(1, int(round(dur * fps)))
        hop = max(1, int(sr / fps))
        env = np.zeros(total_f, dtype=np.float32)
        for i in range(total_f):
            seg = samples[i * hop : (i + 1) * hop]
            if len(seg):
                env[i] = float(np.sqrt(np.mean(seg * seg)))
        peak = float(np.percentile(env, 95)) + 1e-5
        env = np.clip(env / peak, 0.0, 1.0)
        if len(env) >= 3:
            env = np.convolve(env, [0.25, 0.5, 0.25], mode="same")
        return env, dur
    except Exception:
        return np.zeros(90, dtype=np.float32), 3.0


def _decode_audio_mono(path: Path, sr: int = SR) -> np.ndarray:
    if not path or not path.exists():
        return np.zeros(0, dtype=np.float32)
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
            capture_output=True, check=True,
        )
        return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return np.zeros(0, dtype=np.float32)


def _build_bgm_sfx(total_dur: float, starts: list, beats: list, style: str, voice_wav: Path, out_wav: Path):
    theme = BRAND_THEMES.get(style, BRAND_THEMES["what_if_host"])
    n = max(1, int(round(total_dur * SR)))

    bgm_src = _decode_audio_mono(BGM_DIR / theme["bgm"], SR)
    if len(bgm_src) > SR:
        bed = np.tile(bgm_src, int(math.ceil(n / len(bgm_src))))[:n].copy()
    else:
        bed = np.zeros(n, dtype=np.float32)

    voice_arr = _decode_audio_mono(voice_wav, SR)
    if len(voice_arr) > 0:
        v_pad = np.zeros(n, dtype=np.float32)
        m = min(n, len(voice_arr))
        v_pad[:m] = np.abs(voice_arr[:m])
        win = int(0.11 * SR)
        v_env = np.convolve(v_pad, np.ones(win, dtype=np.float32) / win, mode="same")
        speech = np.clip((v_env - 0.015) / 0.055, 0.0, 1.0)
        bed *= (0.40 - 0.20 * speech)
    else:
        bed *= 0.22

    # Dramatic 0.28s BGM silence-drop right before the big twist beat (~60% mark)!
    twist_idx = max(1, int(len(beats) * 0.62))
    if twist_idx < len(starts):
        drop_end = int(starts[twist_idx] * SR)
        drop_start = max(0, drop_end - int(0.28 * SR))
        bed[drop_start:drop_end] *= 0.08

    sfx_cache = {}
    sfx_cycle = ("whoosh", "pop", "ding", "reveal", "boom", "chime")

    def get_sfx(name: str) -> np.ndarray:
        k = str(name or "").strip().lower()
        if k not in ("whoosh", "pop", "boom", "heartbeat", "ding", "reveal", "riser", "chime"):
            k = theme["default_sfx"]
        if k not in sfx_cache:
            sfx_cache[k] = _decode_audio_mono(SFX_DIR / f"{k}.wav", SR)
        return sfx_cache[k]

    def add_sfx(sec: float, sig: np.ndarray, gain: float = 0.48):
        if len(sig) == 0:
            return
        i0 = int(max(0.0, sec) * SR)
        if i0 >= n:
            return
        i1 = min(n, i0 + len(sig))
        bed[i0:i1] += sig[: i1 - i0] * gain

    for idx, (st, bt) in enumerate(zip(starts, beats)):
        sfx_name = str(bt.get("sfx") or "").strip().lower()
        if idx == 0:
            add_sfx(0.02, get_sfx("boom" if style in ("interactive_thriller", "cinema_decode") else "pop"), 0.56)
        elif idx == twist_idx:
            add_sfx(st, get_sfx("boom"), 0.58)
        else:
            if not sfx_name:
                sfx_name = sfx_cycle[idx % len(sfx_cycle)]
            add_sfx(st, get_sfx(sfx_name), 0.44)

    fi, fo = min(n, int(0.18 * SR)), min(n, int(0.75 * SR))
    if fi > 0:
        bed[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        bed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

    pcm = (np.clip(bed, -0.95, 0.95) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Smart World & Mood Auto-Inference (Guarantees Every Beat Feels Fresh!)
# ---------------------------------------------------------------------------
def _infer_world(beat: dict, idx: int, total: int, prev_world: str, theme: dict) -> str:
    if idx == total - 1:
        return "cta_comment"
    req = str(beat.get("scene_world") or beat.get("world") or "").strip().lower()
    if req in VALID_WORLDS and req != prev_world:
        return req

    txt = f"{beat.get('narration', '')} {beat.get('callout', '')} {beat.get('image_prompt', '')}".lower()
    rules = [
        ("phone_alert", ("phone", "qr", "sms", "otp", "screen", "app", "upi", "notification", "message", "call")),
        ("bank_vault", ("bank", "paisa", "rupee", "₹", "emi", "salary", "money", "account", "crore", "lakh", "loan", "credit", "vault", "cash")),
        ("mystery_desk", ("receipt", "clue", "file", "police", "inspector", "secret", "case", "evidence", "check", "cheque", "register", "note", "book", "page")),
        ("night_forest", ("forest", "watchtower", "night", "raat", "dark", "horror", "ghost", "shadow", "lantern", "knock", "door", "2 am")),
        ("campus_library", ("college", "library", "canteen", "exam", "professor", "hostel", "class", "kabir", "meera", "campus", "chai")),
        ("world_map", ("world", "india", "country", "global", "cable", "ocean", "flight", "train", "map", "city", "shehar", "space", "moon")),
        ("lab_machine", ("bridge", "dam", "tunnel", "engine", "wing", "machine", "science", "body", "stomach", "hospital", "doctor", "lab", "chemistry")),
        ("anime_clash", ("vs", "fight", "ego", "monster", "twist", "betray", "trap", "shock", "war", "choice", "decide", "genius")),
        ("news_studio", ("breaking", "news", "viral", "million", "report", "banned", "government", "rule")),
        ("city_street", ("street", "market", "shop", "mall", "supermarket", "stall", "road", "highway", "metro")),
    ]
    for world, kws in rules:
        if world != prev_world and any(kw in txt for kw in kws):
            return world

    pool = theme.get("default_worlds") or ["cozy_room", "city_street", "mystery_desk", "anime_clash"]
    for off in range(len(pool)):
        cand = pool[(idx + off) % len(pool)]
        if cand != prev_world:
            return cand
    return "cozy_room"


def _infer_mood(beat: dict, idx: int, total: int) -> str:
    req = str(beat.get("mood") or "").strip().lower()
    if req in ("neutral", "shocked", "angry", "happy", "thinking"):
        return req
    txt = f"{beat.get('narration', '')} {beat.get('callout', '')}".lower()
    if any(k in txt for k in ("shock", "trap", "khaali", "zero", "dead", "mara", "danger", "alert", "caught", "scam", "galti")):
        return "shocked"
    if any(k in txt for k in ("ego", "angry", "war", "fight", "monster", "jhoot", "fake")):
        return "angry"
    if any(k in txt for k in ("?", "kya", "why", "how", "secret", "raaz", "clue")):
        return "thinking"
    if idx == total - 1:
        return "happy"
    return "neutral"


def _clean_title(raw: str, fallback: str) -> str:
    s = re.sub(r"#\w+", "", str(raw or "")).strip()
    s = re.sub(r"\s+", " ", s)
    if len(s) > 48:
        cut = s[:48].rsplit(" ", 1)[0].rstrip(":,-–—")
        s = cut if len(cut) >= 12 else s[:48]
    return s or fallback


# ---------------------------------------------------------------------------
# Minimal Stdlib CDP WebSocket Client
# ---------------------------------------------------------------------------
class _CDPClient:
    def __init__(self, ws_url: str):
        rest = ws_url.replace("ws://", "")
        hp, path = rest.split("/", 1)
        h, p = hp.split(":")
        self.sock = socket.create_connection((h, int(p)), timeout=25)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET /{path} HTTP/1.1\r\nHost: {hp}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.mid = 0

    def _rx(self, n: int) -> bytes:
        while len(self.buf) < n:
            c = self.sock.recv(65536)
            if not c:
                raise EOFError("CDP closed")
            self.buf += c
        o, self.buf = self.buf[:n], self.buf[n:]
        return o

    def _rf(self) -> str:
        while True:
            h = self._rx(2)
            op, L = h[0] & 0x0F, h[1] & 0x7F
            if L == 126:
                L = struct.unpack("!H", self._rx(2))[0]
            elif L == 127:
                L = struct.unpack("!Q", self._rx(8))[0]
            p = self._rx(L)
            if op == 1:
                return p.decode("utf-8", errors="ignore")

    def call(self, m: str, params: dict = None) -> dict:
        self.mid += 1
        d = json.dumps({"id": self.mid, "method": m, "params": params or {}}).encode()
        mk = os.urandom(4)
        hdr = bytearray([0x81])
        L = len(d)
        if L < 126:
            hdr.append(0x80 | L)
        elif L < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", L))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", L))
        hdr.extend(mk)
        self.sock.sendall(bytes(hdr) + bytes(b ^ mk[i % 4] for i, b in enumerate(d)))
        while True:
            msg = json.loads(self._rf())
            if msg.get("id") == self.mid:
                return msg.get("result", {})

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def _find_chromium() -> str:
    for p in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"):
        if os.path.exists(p):
            return p
    raise RuntimeError("Headless Chromium not found")


# ---------------------------------------------------------------------------
# 12-World Dynamic 2D SVG Cartoon Studio HTML/JS Renderer
# ---------------------------------------------------------------------------
STUDIO_HTML = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1080px; height: 1920px; overflow: hidden;
    background: #0e0c14;
    font-family: 'Noto Sans', 'Noto Sans Devanagari', 'DejaVu Sans', sans-serif;
    color: #fff;
  }
  .stage {
    position: relative; width: 1080px; height: 1920px; overflow: hidden;
  }
  .top-header {
    position: absolute; top: 88px; left: 54px; right: 54px; text-align: center; z-index: 20;
  }
  .kicker {
    display: inline-block; padding: 10px 28px; border-radius: 999px;
    font-size: 24px; font-weight: 800; letter-spacing: 3px;
    margin-bottom: 16px;
  }
  .title {
    font-size: 56px; font-weight: 900; line-height: 1.15; color: #fff;
    text-shadow: 0 6px 24px rgba(0,0,0,0.85);
  }
  .tv-frame {
    position: absolute; top: 332px; left: 40px; width: 1000px; height: 1020px;
    border-radius: 36px; overflow: hidden;
    background: #141824;
    box-shadow: 0 30px 90px rgba(0,0,0,0.78);
  }
  .scene-layer {
    width: 1000px; height: 1020px; transform-origin: center center;
  }
  .flash-layer {
    position: absolute; inset: 0; background: #fff; pointer-events: none; opacity: 0;
  }
  .sub-area {
    position: absolute; bottom: 240px; left: 60px; right: 60px;
    text-align: center; font-size: 54px; font-weight: 900; line-height: 1.32;
    text-shadow: 0 6px 22px rgba(0,0,0,0.95);
    z-index: 20;
  }
  .sub-area .w { display: inline-block; margin: 0 6px; padding: 2px 10px; border-radius: 12px; color: #f8fafc; }
  .sub-area .w.active { color: #fff; transform: scale(1.06); }
  .prog-track {
    position: absolute; bottom: 132px; left: 84px; right: 84px; height: 6px;
    border-radius: 3px; background: rgba(255,255,255,0.14); overflow: hidden;
  }
  .prog-fill { height: 100%; }
</style>
</head>
<body>
<div class="stage" id="stage">
  <div class="top-header">
    <div class="kicker" id="kicker"></div>
    <div class="title" id="title"></div>
  </div>
  <div class="tv-frame" id="tvFrame">
    <div class="scene-layer" id="sceneLayer"></div>
    <div class="flash-layer" id="flashLayer"></div>
  </div>
  <div class="sub-area" id="subArea"></div>
  <div class="prog-track"><div class="prog-fill" id="progFill"></div></div>
</div>
<script>
const CFG = __CFG_JSON__;
const stage = document.getElementById('stage');
stage.style.background = `linear-gradient(180deg, ${CFG.bg_top} 0%, ${CFG.bg_bot} 100%)`;
const kickerEl = document.getElementById('kicker');
kickerEl.style.border = `2px solid ${CFG.accent}`;
kickerEl.style.background = `${CFG.accent}24`;
kickerEl.style.color = CFG.accent_soft;
document.getElementById('title').textContent = CFG.title;
const tvFrame = document.getElementById('tvFrame');
tvFrame.style.border = `5px solid ${CFG.accent}`;
tvFrame.style.boxShadow = `0 30px 90px rgba(0,0,0,0.78), 0 0 42px ${CFG.accent}44`;
document.getElementById('progFill').style.background = CFG.accent;

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function easeOutBack(t){ t=Math.max(0,Math.min(1,t)); const c1=1.70158,c3=c1+1; return 1+c3*Math.pow(t-1,3)+c1*Math.pow(t-1,2); }
function easeOutCubic(t){ t=Math.max(0,Math.min(1,t)); return 1-Math.pow(1-t,3); }

function svgChar(x, y, scale, opts) {
  const { shirt, hair, skin, glasses, long_hair, mouthOpen, blink, mood, waveAngle, facing } = opts;
  const flip = facing === 'left' ? -1 : 1;
  const eyeH = blink ? 2 : (mood === 'shocked' ? 16 : 13);
  let mouthEl;
  if (mouthOpen > 0.52) {
    mouthEl = `<ellipse cx="0" cy="-98" rx="14" ry="12" fill="#450a0a" stroke="#1e1b18" stroke-width="3.5"/><path d="M-8 -93 Q0 -88 8 -93" stroke="#f87171" stroke-width="4" fill="none"/>`;
  } else if (mouthOpen > 0.20) {
    mouthEl = `<ellipse cx="0" cy="-98" rx="11" ry="6" fill="#450a0a" stroke="#1e1b18" stroke-width="3.5"/>`;
  } else if (mood === 'shocked') {
    mouthEl = `<circle cx="0" cy="-96" r="8" fill="#450a0a" stroke="#1e1b18" stroke-width="3.5"/>`;
  } else if (mood === 'angry') {
    mouthEl = `<path d="M-12 -93 Q0 -101 12 -93" stroke="#1e1b18" stroke-width="4" fill="none" stroke-linecap="round"/>`;
  } else {
    mouthEl = `<path d="M-12 -98 Q0 -90 12 -98" stroke="#1e1b18" stroke-width="4" fill="none" stroke-linecap="round"/>`;
  }
  const browY = mood === 'shocked' ? -138 : -131;
  const browTilt = mood === 'angry' ? 5 : (mood === 'thinking' ? -3 : 0);
  const longHairBack = long_hair ? `<rect x="-50" y="-128" width="100" height="72" rx="28" fill="${hair}" stroke="#1e1b18" stroke-width="4"/>` : '';
  const glassEl = glasses
    ? `<circle cx="-18" cy="-118" r="15" fill="rgba(255,255,255,0.22)" stroke="#1e1b18" stroke-width="4"/>
       <circle cx="18" cy="-118" r="15" fill="rgba(255,255,255,0.22)" stroke="#1e1b18" stroke-width="4"/>
       <line x1="-3" y1="-118" x2="3" y2="-118" stroke="#1e1b18" stroke-width="4"/>`
    : '';
  return `
    <g transform="translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${(scale * flip).toFixed(3)},${scale.toFixed(3)})">
      <ellipse cx="0" cy="4" rx="54" ry="11" fill="rgba(0,0,0,0.25)"/>
      <rect x="-25" y="-26" width="18" height="28" rx="8" fill="#1e293b" stroke="#1e1b18" stroke-width="4"/>
      <rect x="7" y="-26" width="18" height="28" rx="8" fill="#1e293b" stroke="#1e1b18" stroke-width="4"/>
      ${longHairBack}
      <rect x="-43" y="-92" width="86" height="74" rx="28" fill="${shirt}" stroke="#1e1b18" stroke-width="4.5"/>
      <path d="M-14 -90 L0 -68 L14 -90" fill="#fff" stroke="#1e1b18" stroke-width="3.5"/>
      <g transform="translate(-39,-76) rotate(${(-18 + waveAngle).toFixed(1)})">
        <rect x="-11" y="0" width="22" height="56" rx="11" fill="${shirt}" stroke="#1e1b18" stroke-width="4"/>
        <circle cx="0" cy="58" r="11" fill="${skin}" stroke="#1e1b18" stroke-width="4"/>
      </g>
      <g transform="translate(39,-76) rotate(${(16 - waveAngle * 0.5).toFixed(1)})">
        <rect x="-11" y="0" width="22" height="56" rx="11" fill="${shirt}" stroke="#1e1b18" stroke-width="4"/>
        <circle cx="0" cy="58" r="11" fill="${skin}" stroke="#1e1b18" stroke-width="4"/>
      </g>
      <circle cx="0" cy="-124" r="47" fill="${skin}" stroke="#1e1b18" stroke-width="4.5"/>
      <path d="M-47 -130 C-47 -176, 47 -176, 47 -130 C32 -148, -32 -148, -47 -130 Z" fill="${hair}" stroke="#1e1b18" stroke-width="4"/>
      <line x1="-26" y1="${browY}" x2="-10" y2="${browY + browTilt}" stroke="#1e1b18" stroke-width="4" stroke-linecap="round"/>
      <line x1="10" y1="${browY + browTilt}" x2="26" y2="${browY}" stroke="#1e1b18" stroke-width="4" stroke-linecap="round"/>
      <ellipse cx="-18" cy="-118" rx="6" ry="${(eyeH/2).toFixed(1)}" fill="#1e1b18"/>
      <ellipse cx="18" cy="-118" rx="6" ry="${(eyeH/2).toFixed(1)}" fill="#1e1b18"/>
      ${blink ? '' : '<circle cx="-16" cy="-121" r="2.2" fill="#fff"/><circle cx="20" cy="-121" r="2.2" fill="#fff"/>'}
      ${glassEl}
      ${mouthEl}
    </g>`;
}

function renderSub(text, p) {
  const words = String(text || '').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return '';
  const ai = Math.min(words.length - 1, Math.floor(p * words.length));
  const cs = Math.floor(ai / 5) * 5;
  const sl = words.slice(cs, cs + 5);
  const rel = ai - cs;
  return sl.map((w, i) => `<span class="w ${i===rel?'active':''}" style="${i===rel ? 'background:'+CFG.accent : ''}">${esc(w)}</span>`).join('');
}

window.renderAt = function(bIdx, lt, dur, rms, totalP) {
  const bt = CFG.beats[bIdx];
  const p = Math.max(0, Math.min(1, lt / Math.max(0.12, dur)));
  const pop = easeOutBack(Math.min(1, lt / 0.34));
  const whip = easeOutCubic(Math.min(1, lt / 0.24));

  kickerEl.textContent = `${CFG.tag} • ${bt.badge}`;
  document.getElementById('subArea').innerHTML = renderSub(bt.narration, p);
  document.getElementById('progFill').style.width = (totalP * 100).toFixed(2) + '%';

  // Pro editing: crisp 0.12s flash + whip-pan or impact shake!
  document.getElementById('flashLayer').style.opacity = lt < 0.12 ? ((1 - lt / 0.12) * 0.38).toFixed(3) : '0';
  const shake = (bt.mood === 'shocked' || bt.sfx === 'boom') && lt < 0.34 ? Math.sin(lt * 72) * (1 - lt / 0.34) * 14 : 0;
  const slideX = (bIdx % 2 === 1 ? 1 : -1) * (1 - whip) * 90 + shake;
  const zoom = 1.0 + 0.04 * p;
  const sl = document.getElementById('sceneLayer');
  sl.style.transform = `translate(${slideX.toFixed(1)}px, 0px) scale(${zoom.toFixed(4)})`;

  const blink = (lt % 2.7) > 2.56;
  const bob = Math.sin(lt * 5.2) * 6;
  const wave = Math.sin(lt * 7.2) * (12 + rms * 24);
  const mouthA = bt.speaker === 'speaker_b' ? 0.08 : Math.min(1, rms * 1.45);
  const mouthB = bt.speaker === 'speaker_b' ? Math.min(1, rms * 1.45) : 0.08;
  const cA = Object.assign({}, CFG.cast_a, { mouthOpen: mouthA, blink, mood: bt.mood, waveAngle: wave, facing: 'right' });
  const cB = Object.assign({}, CFG.cast_b, { mouthOpen: mouthB, blink, mood: bt.mood === 'neutral' ? 'thinking' : bt.mood, waveAngle: -wave * 0.4, facing: 'left' });
  const callout = esc((bt.callout || '').toUpperCase().slice(0, 26));
  const w = bt.world;

  let svg = '';
  if (w === 'cozy_room') {
    const floatY = Math.sin(lt * 4) * 8;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#d9a066"/>
      <rect y="740" width="1000" height="280" fill="#8b5a2b"/>
      <line x1="0" y1="740" x2="1000" y2="740" stroke="#3b2313" stroke-width="6"/>
      <rect x="80" y="120" width="320" height="260" rx="12" fill="#f59e0b" stroke="#3b2313" stroke-width="8"/>
      <rect x="80" y="240" width="320" height="140" fill="#ea580c"/>
      <circle cx="240" cy="235" r="46" fill="#fef08a"/>
      <line x1="240" y1="120" x2="240" y2="380" stroke="#3b2313" stroke-width="7"/>
      <line x1="80" y1="255" x2="400" y2="255" stroke="#3b2313" stroke-width="7"/>
      <circle cx="150" cy="540" r="${(115 + floatY).toFixed(1)}" fill="rgba(254,240,138,0.24)"/>
      <polygon points="105,530 195,530 175,460 125,460" fill="#fef08a" stroke="#3b2313" stroke-width="5"/>
      <rect x="144" y="530" width="12" height="210" fill="#3b2313"/>
      <rect x="755" y="280" width="185" height="460" rx="10" fill="#6d4c41" stroke="#3b2313" stroke-width="6"/>
      <rect x="405" y="610" width="190" height="130" rx="10" fill="#e6c39c" stroke="#3b2313" stroke-width="6"/>
      ${callout ? `<g transform="translate(500,${(175 + floatY*0.4).toFixed(1)}) scale(${pop.toFixed(3)})"><rect x="-310" y="-44" width="620" height="84" rx="22" fill="#1c1917" stroke="${CFG.accent}" stroke-width="5"/><text x="0" y="12" text-anchor="middle" font-size="34" font-weight="900" fill="#fff">${callout}</text></g>` : ''}
      ${svgChar(285, 845 + bob, 1.85, cA)}
      ${svgChar(715, 845 - bob * 0.6, 1.85, cB)}
    </svg>`;
  } else if (w === 'city_street') {
    const cx = (lt * 48) % 1100;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#38bdf8"/>
      <rect y="760" width="1000" height="260" fill="#334155"/>
      <g transform="translate(${(cx - 100).toFixed(1)}, 115)"><ellipse cx="0" cy="0" rx="80" ry="34" fill="#fff" opacity="0.9"/></g>
      <g transform="translate(${((cx + 480) % 1100 - 100).toFixed(1)}, 195)"><ellipse cx="0" cy="0" rx="95" ry="38" fill="#fff" opacity="0.85"/></g>
      <rect x="35" y="340" width="175" height="420" fill="#f59e0b" stroke="#1e293b" stroke-width="6"/>
      <rect x="220" y="250" width="190" height="510" fill="#10b981" stroke="#1e293b" stroke-width="6"/>
      <rect x="420" y="385" width="160" height="375" fill="#ec4899" stroke="#1e293b" stroke-width="6"/>
      <rect x="590" y="280" width="180" height="480" fill="#6366f1" stroke="#1e293b" stroke-width="6"/>
      <rect x="780" y="360" width="185" height="400" fill="#f97316" stroke="#1e293b" stroke-width="6"/>
      ${callout ? `<g transform="translate(500, 175) scale(${pop.toFixed(3)})"><rect x="-330" y="-52" width="660" height="100" rx="26" fill="#fff" stroke="#0f172a" stroke-width="6"/><text x="0" y="10" text-anchor="middle" font-size="36" font-weight="900" fill="#0f172a">${callout}</text></g>` : ''}
      ${svgChar(310, 865 + bob, 1.9, cA)}
      ${svgChar(700, 865 - bob * 0.5, 1.9, cB)}
    </svg>`;
  } else if (w === 'bank_vault') {
    const rot = (lt * 45) % 360;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#06281e"/>
      <rect y="750" width="1000" height="270" fill="#041712"/>
      <!-- Glowing Vault Door -->
      <circle cx="500" cy="400" r="235" fill="#0f3d2e" stroke="#10b981" stroke-width="14"/>
      <g transform="translate(500,400) rotate(${rot.toFixed(1)})">
        <line x1="-130" y1="0" x2="130" y2="0" stroke="#34d399" stroke-width="16" stroke-linecap="round"/>
        <line x1="0" y1="-130" x2="0" y2="130" stroke="#34d399" stroke-width="16" stroke-linecap="round"/>
        <circle cx="0" cy="0" r="42" fill="#064e3b" stroke="#6ee7b7" stroke-width="10"/>
      </g>
      <!-- Floating Rupee Coins -->
      <circle cx="180" cy="${(260 + Math.sin(lt*4)*18).toFixed(1)}" r="42" fill="#facc15" stroke="#854d0e" stroke-width="6"/>
      <text x="180" y="${(275 + Math.sin(lt*4)*18).toFixed(1)}" text-anchor="middle" font-size="40" font-weight="900" fill="#713f12">₹</text>
      <circle cx="820" cy="${(280 + Math.cos(lt*4)*18).toFixed(1)}" r="42" fill="#facc15" stroke="#854d0e" stroke-width="6"/>
      <text x="820" y="${(295 + Math.cos(lt*4)*18).toFixed(1)}" text-anchor="middle" font-size="40" font-weight="900" fill="#713f12">₹</text>
      ${callout ? `<g transform="translate(500, 115) scale(${pop.toFixed(3)})"><rect x="-320" y="-42" width="640" height="80" rx="20" fill="#052e16" stroke="#34d399" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="34" font-weight="900" fill="#6ee7b7">${callout}</text></g>` : ''}
      ${svgChar(500, 895 + bob, 2.0, cA)}
    </svg>`;
  } else if (w === 'mystery_desk') {
    const mx = 640 + Math.sin(lt * 3.6) * 48;
    const my = 560 + Math.cos(lt * 3.6) * 30;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#261f18"/>
      <g transform="translate(500,510) scale(${(0.90 + 0.10*pop).toFixed(3)}) translate(-500,-510)">
        <rect x="85" y="180" width="830" height="660" rx="22" fill="#e7d3ad" stroke="#443322" stroke-width="8"/>
        <line x1="500" y1="180" x2="500" y2="840" stroke="#bfa477" stroke-width="6"/>
        <rect x="140" y="250" width="305" height="360" fill="#fff" stroke="#333" stroke-width="5"/>
        <rect x="160" y="270" width="265" height="250" fill="#334155"/>
        ${svgChar(292, 515, 1.15, cA)}
        <text x="292" y="575" text-anchor="middle" font-size="28" font-weight="900" fill="#1e1b18">FILE #0${bIdx+1}</text>
        <text x="540" y="295" font-size="25" font-weight="900" fill="#991b1b">CLASSIFIED CLUE</text>
        <text x="540" y="365" font-size="36" font-weight="900" fill="#1e1b18">${callout || 'HIDDEN PROOF'}</text>
        <rect x="540" y="405" width="310" height="14" rx="7" fill="#a89068"/>
        <rect x="540" y="445" width="260" height="14" rx="7" fill="#a89068"/>
        <rect x="540" y="485" width="290" height="14" rx="7" fill="#a89068"/>
        <rect x="540" y="565" width="280" height="72" rx="12" fill="none" stroke="#dc2626" stroke-width="7" transform="rotate(-6 680 600)"/>
        <text x="680" y="612" text-anchor="middle" font-size="38" font-weight="900" fill="#dc2626" transform="rotate(-6 680 600)">EXPOSED!</text>
      </g>
      <g transform="translate(${mx.toFixed(1)}, ${my.toFixed(1)})">
        <line x1="65" y1="65" x2="155" y2="155" stroke="#1c1917" stroke-width="24" stroke-linecap="round"/>
        <circle cx="0" cy="0" r="88" fill="rgba(56,189,248,0.22)" stroke="#1c1917" stroke-width="14"/>
      </g>
    </svg>`;
  } else if (w === 'anime_clash') {
    const fl = Math.sin(lt * 18) > 0.15 ? 1 : 0.65;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="500" height="1020" fill="#6d28d9"/>
      <rect x="500" width="500" height="1020" fill="#be123c"/>
      <polygon points="0,0 500,510 0,240" fill="rgba(255,255,255,0.10)"/>
      <polygon points="1000,0 500,510 1000,260" fill="rgba(255,255,255,0.10)"/>
      ${svgChar(245, 810 + bob, 2.0, cA)}
      ${svgChar(760, 810 - bob, 2.0, cB)}
      <polygon points="520,0 440,360 535,380 435,720 530,740 465,1020 555,700 475,680 570,340 490,320" fill="#facc15" opacity="${fl}" stroke="#fff" stroke-width="5"/>
      <circle cx="500" cy="510" r="76" fill="#0f172a" stroke="#facc15" stroke-width="10"/>
      <text x="500" y="534" text-anchor="middle" font-size="62" font-weight="900" fill="#facc15">VS</text>
      ${callout ? `<g transform="translate(500,120) scale(${pop.toFixed(3)})"><rect x="-320" y="-42" width="640" height="80" rx="20" fill="#0f172a" stroke="#facc15" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="34" font-weight="900" fill="#facc15">${callout}</text></g>` : ''}
    </svg>`;
  } else if (w === 'phone_alert') {
    const pulseR = 14 + Math.sin(lt * 10) * 6;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#0f172a"/>
      <circle cx="640" cy="440" r="280" fill="${CFG.accent}22"/>
      <!-- Smartphone Mockup -->
      <g transform="translate(460, 120) scale(${(0.92 + 0.08*pop).toFixed(3)})">
        <rect x="0" y="0" width="420" height="720" rx="48" fill="#1e293b" stroke="#64748b" stroke-width="10"/>
        <rect x="145" y="24" width="130" height="24" rx="12" fill="#020617"/>
        <text x="210" y="150" text-anchor="middle" font-size="88" font-weight="900" fill="#fff">09:41</text>
        <rect x="30" y="220" width="360" height="165" rx="24" fill="#450a0a" stroke="#f87171" stroke-width="5"/>
        <circle cx="72" cy="264" r="${pulseR.toFixed(1)}" fill="#ef4444"/>
        <text x="102" y="274" font-size="24" font-weight="900" fill="#fca5a5">LIVE ALERT</text>
        <text x="210" y="338" text-anchor="middle" font-size="30" font-weight="900" fill="#fff">${callout || 'CHECK SCREEN NOW'}</text>
        <rect x="40" y="440" width="340" height="78" rx="20" fill="${CFG.accent}"/>
        <text x="210" y="490" text-anchor="middle" font-size="32" font-weight="900" fill="#020617">TAP TO VERIFY</text>
      </g>
      ${svgChar(245, 865 + bob, 1.95, cA)}
    </svg>`;
  } else if (w === 'night_forest') {
    const ff1 = 220 + Math.sin(lt * 3) * 40;
    const ff2 = 760 + Math.cos(lt * 2.5) * 45;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#09101f"/>
      <circle cx="780" cy="180" r="88" fill="#fef08a" opacity="0.92"/>
      <!-- Watchtower & Pine Trees -->
      <polygon points="0,780 140,420 280,780" fill="#0f1d32"/>
      <polygon points="680,780 840,390 1000,780" fill="#0f1d32"/>
      <rect x="430" y="270" width="140" height="480" fill="#1e293b" stroke="#475569" stroke-width="5"/>
      <rect x="458" y="310" width="84" height="76" fill="#fbbf24"/>
      <rect y="750" width="1000" height="270" fill="#050a14"/>
      <circle cx="${ff1.toFixed(1)}" cy="460" r="8" fill="#fde047"/>
      <circle cx="${ff2.toFixed(1)}" cy="520" r="7" fill="#fde047"/>
      ${callout ? `<g transform="translate(320,160) scale(${pop.toFixed(3)})"><rect x="-250" y="-42" width="500" height="80" rx="20" fill="#450a0a" stroke="#ef4444" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="32" font-weight="900" fill="#fecaca">${callout}</text></g>` : ''}
      ${svgChar(500, 890 + bob, 1.95, cA)}
    </svg>`;
  } else if (w === 'campus_library') {
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#3b2316"/>
      <rect y="750" width="1000" height="270" fill="#5c3824"/>
      <!-- Bookshelves -->
      <rect x="55" y="160" width="260" height="590" fill="#26150c" stroke="#784b31" stroke-width="6"/>
      <rect x="685" y="160" width="260" height="590" fill="#26150c" stroke="#784b31" stroke-width="6"/>
      <rect x="355" y="160" width="290" height="320" rx="14" fill="#fbbf24" stroke="#26150c" stroke-width="8"/>
      <circle cx="500" cy="310" r="65" fill="#fef3c7" opacity="0.65"/>
      ${callout ? `<g transform="translate(500,100) scale(${pop.toFixed(3)})"><rect x="-320" y="-40" width="640" height="78" rx="20" fill="#4c0519" stroke="#fb7185" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="33" font-weight="900" fill="#ffe4e6">${callout}</text></g>` : ''}
      ${svgChar(315, 865 + bob, 1.88, cA)}
      ${svgChar(685, 865 - bob * 0.5, 1.88, cB)}
    </svg>`;
  } else if (w === 'world_map') {
    const r1 = (lt * 90) % 160;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#071324"/>
      <circle cx="500" cy="450" r="320" fill="#0c2647" stroke="#38bdf8" stroke-width="6"/>
      <ellipse cx="500" cy="450" rx="160" ry="320" fill="none" stroke="#38bdf855" stroke-width="3"/>
      <line x1="180" y1="450" x2="820" y2="450" stroke="#38bdf855" stroke-width="3"/>
      <line x1="220" y1="310" x2="780" y2="310" stroke="#38bdf844" stroke-width="2"/>
      <line x1="220" y1="590" x2="780" y2="590" stroke="#38bdf844" stroke-width="2"/>
      <!-- Pulsing Radar Pin -->
      <circle cx="570" cy="420" r="${(20 + r1).toFixed(1)}" fill="none" stroke="#facc15" stroke-width="5" opacity="${(1 - r1/160).toFixed(2)}"/>
      <circle cx="570" cy="420" r="16" fill="#ef4444" stroke="#fff" stroke-width="4"/>
      <path d="M340 370 Q460 240 570 420" fill="none" stroke="#facc15" stroke-width="6" stroke-dasharray="14 10"/>
      ${callout ? `<g transform="translate(500,110) scale(${pop.toFixed(3)})"><rect x="-320" y="-42" width="640" height="80" rx="20" fill="#0c2647" stroke="#38bdf8" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="34" font-weight="900" fill="#e0f2fe">${callout}</text></g>` : ''}
      ${svgChar(240, 895 + bob, 1.75, cA)}
    </svg>`;
  } else if (w === 'lab_machine') {
    const g1 = (lt * 70) % 360;
    const g2 = (-lt * 95) % 360;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#0b192c"/>
      <!-- Blueprint Grid -->
      <g stroke="#38bdf822" stroke-width="2">
        <line x1="0" y1="200" x2="1000" y2="200"/><line x1="0" y1="400" x2="1000" y2="400"/><line x1="0" y1="600" x2="1000" y2="600"/>
        <line x1="250" y1="0" x2="250" y2="1020"/><line x1="500" y1="0" x2="500" y2="1020"/><line x1="750" y1="0" x2="750" y2="1020"/>
      </g>
      <g transform="translate(360,390) rotate(${g1.toFixed(1)})">
        <circle cx="0" cy="0" r="125" fill="#1e3a5f" stroke="#38bdf8" stroke-width="14" stroke-dasharray="28 18"/>
        <circle cx="0" cy="0" r="46" fill="#0b192c" stroke="#facc15" stroke-width="8"/>
      </g>
      <g transform="translate(620,450) rotate(${g2.toFixed(1)})">
        <circle cx="0" cy="0" r="95" fill="#1e3a5f" stroke="#f59e0b" stroke-width="12" stroke-dasharray="22 16"/>
        <circle cx="0" cy="0" r="32" fill="#0b192c" stroke="#38bdf8" stroke-width="8"/>
      </g>
      ${callout ? `<g transform="translate(500,120) scale(${pop.toFixed(3)})"><rect x="-320" y="-42" width="640" height="80" rx="20" fill="#0f2942" stroke="#38bdf8" stroke-width="4"/><text x="0" y="10" text-anchor="middle" font-size="34" font-weight="900" fill="#bae6fd">${callout}</text></g>` : ''}
      ${svgChar(500, 900 + bob, 1.85, cA)}
    </svg>`;
  } else if (w === 'news_studio') {
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#14182b"/>
      <rect x="80" y="130" width="840" height="320" rx="24" fill="#0b0f1e" stroke="#ef4444" stroke-width="6"/>
      <rect x="80" y="130" width="840" height="72" rx="18" fill="#dc2626"/>
      <text x="500" y="178" text-anchor="middle" font-size="36" font-weight="900" fill="#fff">🔴 BREAKING REPORT</text>
      <text x="500" y="330" text-anchor="middle" font-size="52" font-weight="900" fill="#facc15">${callout || 'SHOCKING TRUTH'}</text>
      ${svgChar(500, 845 + bob, 1.9, cA)}
      <rect x="110" y="795" width="780" height="145" rx="24" fill="#1e293b" stroke="${CFG.accent}" stroke-width="6"/>
      <text x="500" y="882" text-anchor="middle" font-size="38" font-weight="900" fill="#fff">${CFG.tag}</text>
    </svg>`;
  } else {
    // cta_comment (1754.mp4 style live typing comment CTA!)
    const kw = CFG.cta_word || 'COMMENT';
    const typedLen = Math.min(kw.length, Math.floor(Math.max(0, lt - 0.35) / 0.16));
    const typed = kw.slice(0, typedLen) + (typedLen < kw.length ? '|' : '');
    const done = typedLen >= kw.length;
    svg = `<svg viewBox="0 0 1000 1020" width="1000" height="1020">
      <rect width="1000" height="1020" fill="#12101d"/>
      <circle cx="500" cy="360" r="340" fill="${CFG.accent}1f"/>
      ${svgChar(500, 445 + bob, 1.55, cA)}
      <text x="500" y="540" text-anchor="middle" font-size="40" font-weight="800" fill="#cbd5e1" letter-spacing="5">COMMENT BELOW</text>
      <text x="500" y="645" text-anchor="middle" font-size="74" font-weight="900" fill="#facc15">${esc(kw)}</text>
      <rect x="110" y="705" width="780" height="104" rx="52" fill="#0f172a" stroke="${CFG.accent}" stroke-width="5"/>
      <text x="165" y="772" font-size="44" font-weight="800" fill="#fff">${esc(typed)}</text>
      <circle cx="835" cy="757" r="38" fill="${CFG.accent}"/>
      <text x="835" y="772" text-anchor="middle" font-size="38" font-weight="900" fill="#020617">➤</text>
      ${done ? `<rect x="260" y="855" width="480" height="74" rx="37" fill="#10b981"/><text x="500" y="904" text-anchor="middle" font-size="34" font-weight="900" fill="#022c22">✓ VOTE RECORDED</text>` : ''}
    </svg>`;
  }
  sl.innerHTML = svg;
};
</script>
</body>
</html>
"""


def render_svg_cartoon_video(
    brand: dict,
    plan: dict,
    beats: list,
    wav_paths: list,
    work_dir: Path,
    out_mp4: Path,
) -> float:
    """
    Renders a full 1080x1920 30fps v7.0 Dynamic 2D SVG Cartoon Short with
    audio-driven lip-sync, 12 animated 2D worlds, and real BGM+SFX.
    """
    style = str(brand.get("motion_style") or "what_if_host").strip()
    if style not in BRAND_THEMES:
        style = "what_if_host"
    theme = BRAND_THEMES[style]

    # 1. Load per-beat WAV RMS envelopes & durations
    envelopes, durs, starts = [], [], []
    t_cur = 0.0
    for wp in wav_paths:
        env, dur = load_wav_envelope(Path(wp), fps=FPS)
        envelopes.append(env)
        durs.append(dur)
        starts.append(t_cur)
        t_cur += dur
    total_dur = max(1.0, t_cur)

    # 2. Concatenate voice WAVs + mix studio BGM & SFX (with twist silence-drop!)
    v_list = work_dir / "voice_concat.txt"
    v_list.write_text("\n".join(f"file '{Path(wp).resolve()}'" for wp in wav_paths), encoding="utf-8")
    voice_full = work_dir / "voice_full.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list),
         "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1", str(voice_full)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    bgm_bed = work_dir / "studio_bgm_sfx.wav"
    _build_bgm_sfx(total_dur, starts, beats, style, voice_full, bgm_bed)

    mixed_audio = work_dir / "final_audio.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(voice_full), "-i", str(bgm_bed),
            "-filter_complex",
            "[0:a]loudnorm=I=-14:TP=-1.5:LRA=8[v];[1:a]volume=0.90[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), str(mixed_audio),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 3. Assign varied 2D worlds & expressive moods per beat (zero consecutive repeats!)
    norm_beats = []
    prev_world = ""
    n_b = len(beats)
    for idx, bt in enumerate(beats):
        w = _infer_world(bt, idx, n_b, prev_world, theme)
        prev_world = w
        mood = _infer_mood(bt, idx, n_b)
        norm_beats.append({
            "narration": str(bt.get("narration") or "").strip(),
            "callout": str(bt.get("callout") or "").strip(),
            "speaker": str(bt.get("speaker") or "speaker_a").strip(),
            "sfx": str(bt.get("sfx") or "").strip(),
            "world": w,
            "mood": mood,
            "badge": f"SCENE {idx + 1}/{n_b}",
        })

    opt_a = str(plan.get("option_a") or "").strip()
    opt_b = str(plan.get("option_b") or "").strip()
    cta_word = f"{opt_a[:8]} OR {opt_b[:8]}".upper() if (opt_a and opt_b) else theme["cta_word"]

    cfg_payload = {
        "tag": theme["tag"],
        "title": _clean_title(plan.get("hook_title") or plan.get("title") or plan.get("topic"), theme["tag"]),
        "accent": theme["accent"],
        "accent_soft": theme["accent_soft"],
        "bg_top": theme["bg_top"],
        "bg_bot": theme["bg_bot"],
        "cast_a": theme["cast_a"],
        "cast_b": theme["cast_b"],
        "cta_word": cta_word,
        "beats": norm_beats,
    }

    html_path = work_dir / "svg_studio.html"
    html_path.write_text(STUDIO_HTML.replace("__CFG_JSON__", json.dumps(cfg_payload, ensure_ascii=False)), encoding="utf-8")

    # 4. Launch Headless Chromium CDP & pipe 30fps JPEG frames cleanly to FFmpeg
    chrome_bin = _find_chromium()
    port = 9255 + (os.getpid() % 40)
    chrome = subprocess.Popen(
        [
            chrome_bin, "--headless=new", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check", "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={port}", f"--user-data-dir={work_dir.resolve()}/chrome_cdp_profile",
            f"--window-size={W},{H}", f"file://{html_path.resolve()}",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1.8)
    try:
        targets = None
        for _ in range(10):
            try:
                targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3).read().decode())
                break
            except Exception:
                time.sleep(0.5)
        if not targets:
            raise RuntimeError("Chromium CDP target failed to start")
        ws_url = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")
        cdp = _CDPClient(ws_url)
        cdp.call("Emulation.setDeviceMetricsOverride", {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.25)

        ff = subprocess.Popen(
            [
                "ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-r", str(FPS), "-i", "-",
                "-i", str(mixed_audio),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "copy",
                str(out_mp4),
            ],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        total_frames = max(1, int(round(total_dur * FPS)))
        for f_idx in range(total_frames):
            t_sec = f_idx / float(FPS)
            b_idx = n_b - 1
            for i in range(n_b):
                if t_sec < starts[i] + durs[i]:
                    b_idx = i
                    break
            lt = max(0.0, t_sec - starts[b_idx])
            env = envelopes[b_idx]
            rms = float(env[min(len(env) - 1, int(lt * FPS))]) if len(env) else 0.0
            tp = t_sec / max(0.1, total_dur)
            cdp.call("Runtime.evaluate", {"expression": f"window.renderAt({b_idx}, {lt:.4f}, {durs[b_idx]:.4f}, {rms:.3f}, {tp:.4f})"})
            jb = base64.b64decode(cdp.call("Page.captureScreenshot", {"format": "jpeg", "quality": 86})["data"])
            ff.stdin.write(jb)

        ff.stdin.close()
        err = ff.stderr.read().decode("utf-8", errors="ignore") if ff.stderr else ""
        ret = ff.wait()
        cdp.close()
        if ret != 0:
            raise RuntimeError(f"FFmpeg v7.0 SVG Cartoon render failed ({ret}): {err[-350:]}")
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=5)
        except Exception:
            chrome.kill()

    return round(total_dur, 2)
