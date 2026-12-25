#!/usr/bin/env python3
"""
AIRA Studio OS v6.0 — Programmatic Motion-Graphics Engine (Remotion-Style)
--------------------------------------------------------------------------
Zero AI-image glitches, zero deformed hands, zero double-heads.
Renders 1080x1920 30fps razor-sharp vector HTML5/CSS3/SVG motion graphics
using pure stdlib Python Chrome DevTools Protocol (CDP) + Headless Chromium
+ FFmpeg, synced to exact voiceover durations, real sidechain-ducked studio
BGM loops, and crisp studio SFX hits.
"""

import base64
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import time
import urllib.request
import wave
from pathlib import Path
import numpy as np

from motion_drama_engine import build_studio_bgm_sfx_bed, load_wav_envelope

W, H = 1080, 1920
FPS = 30
SR = 44100

THEME_PALETTES = {
    "what_if_host": {
        "brand_tag": "KYA HOTA AGAR",
        "accent": "#fbbf24",
        "accent2": "#38bdf8",
        "glow1": "rgba(251, 191, 36, 0.16)",
        "glow2": "rgba(56, 189, 248, 0.12)",
        "bg1": "#0b1120",
        "bg2": "#050814",
    },
    "finance_visual": {
        "brand_tag": "PAISA & DIMAG",
        "accent": "#34d399",
        "accent2": "#fbbf24",
        "glow1": "rgba(16, 185, 129, 0.16)",
        "glow2": "rgba(245, 158, 11, 0.12)",
        "bg1": "#071412",
        "bg2": "#040a0a",
    },
    "cinema_decode": {
        "brand_tag": "CINEDECODE 2D",
        "accent": "#c084fc",
        "accent2": "#fb923c",
        "glow1": "rgba(192, 132, 252, 0.16)",
        "glow2": "rgba(251, 146, 60, 0.12)",
        "bg1": "#130b20",
        "bg2": "#07050f",
    },
    "engineering_cutaway": {
        "brand_tag": "HOW THE WORLD WORKS",
        "accent": "#38bdf8",
        "accent2": "#a3e635",
        "glow1": "rgba(56, 189, 248, 0.16)",
        "glow2": "rgba(163, 230, 53, 0.12)",
        "bg1": "#081424",
        "bg2": "#040a14",
    },
}


class _SimpleCDPWS:
    """Zero-dependency RFC6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, url: str):
        rest = url.split("ws://", 1)[1]
        host_port, path = rest.split("/", 1)
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]
        self.mid = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self.extra) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("CDP WebSocket closed")
            self.extra += chunk
        out, self.extra = self.extra[:n], self.extra[n:]
        return out

    def send_json(self, obj: dict):
        payload = json.dumps(obj).encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        L = len(payload)
        if L < 126:
            header.append(0x80 | L)
        elif L < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", L))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", L))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(header + masked)

    def recv_json(self) -> dict:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            data = self._recv_exact(length)
            if opcode == 0x8:
                raise EOFError("CDP WS close")
            if opcode == 0x1:
                return json.loads(data.decode("utf-8"))

    def call(self, method: str, params: dict = None) -> dict:
        self.mid += 1
        cid = self.mid
        self.send_json({"id": cid, "method": method, "params": params or {}})
        while True:
            msg = self.recv_json()
            if msg.get("id") == cid:
                return msg.get("result", {})

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def _find_chromium() -> str:
    for name in ("google-chrome", "chromium", "chromium-browser", "/usr/bin/google-chrome", "/usr/bin/chromium"):
        p = shutil.which(name) or (name if os.path.exists(name) else "")
        if p:
            return p
    return ""


def _build_motion_html(brand: dict, plan: dict, beats: list, starts: list, durs: list, style: str) -> str:
    pal = THEME_PALETTES.get(style, THEME_PALETTES["finance_visual"])
    brand_title = (brand.get("name") or pal["brand_tag"]).upper()[:26]

    # Build normalized timeline JSON for deterministic JS rendering
    scenes_js = []
    n_beats = len(beats)
    for idx, (b, st, du) in enumerate(zip(beats, starts, durs)):
        narration = str(b.get("narration") or "").strip()
        words = [w for w in narration.split() if w]
        callout = str(b.get("callout") or "").strip()
        viz_type = str(b.get("viz_type") or "").strip().lower()
        viz_data = b.get("viz_data") if isinstance(b.get("viz_data"), dict) else {}

        # Smart fallback viz_type rotation so every single beat has rich programmatic motion
        if viz_type not in ("counter_hook", "bar_chart", "comparison_bars", "timeline_steps", "fact_card", "vs_battle", "cta_typewriter"):
            if idx == 0:
                viz_type = "counter_hook"
            elif idx == n_beats - 1:
                viz_type = "cta_typewriter"
            else:
                cycle = ["bar_chart", "comparison_bars", "fact_card", "timeline_steps", "vs_battle"]
                viz_type = cycle[(idx - 1) % len(cycle)]

        scenes_js.append({
            "t0": round(st, 4),
            "t1": round(st + du, 4),
            "words": words,
            "callout": callout or (plan.get("hook_text", "") if idx == 0 else f"INSIGHT {idx + 1}"),
            "header": str(b.get("counter_label") or f"STEP {idx + 1}/{n_beats}").upper()[:24],
            "viz_type": viz_type,
            "viz_data": viz_data,
            "narration": narration,
        })

    payload_json = json.dumps({"palette": pal, "brand_title": brand_title, "scenes": scenes_js}, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px; height: 1920px; overflow: hidden;
    background: {pal['bg2']};
    font-family: 'DejaVu Sans', 'Liberation Sans', -apple-system, sans-serif;
    color: #f8fafc;
  }}
  #stage {{
    position: relative; width: 1080px; height: 1920px;
    background:
      radial-gradient(circle at 50% 24%, {pal['glow1']}, transparent 52%),
      radial-gradient(circle at 80% 78%, {pal['glow2']}, transparent 48%),
      linear-gradient(180deg, {pal['bg1']} 0%, {pal['bg2']} 100%);
  }}
  #grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px);
    background-size: 64px 64px;
  }}
  #caption-wrap {{
    position: absolute; top: 145px; left: 0; width: 1080px;
    display: flex; justify-content: center; z-index: 40;
  }}
  #caption-pill {{
    background: rgba(10, 14, 24, 0.90);
    border: 2px solid rgba(148,163,184,0.28);
    border-radius: 34px; padding: 18px 32px;
    display: flex; flex-wrap: wrap; gap: 12px;
    max-width: 930px; justify-content: center;
    box-shadow: 0 20px 50px rgba(0,0,0,0.55);
  }}
  .cw {{
    font-size: 42px; font-weight: 800; padding: 4px 13px;
    border-radius: 15px; color: #f1f5f9;
  }}
  .cw.active {{
    background: {pal['accent']}; color: #070b14;
    box-shadow: 0 0 24px {pal['glow1']};
  }}
  #monitor {{
    position: absolute; top: 410px; left: 65px; width: 950px; height: 1120px;
    background: rgba(13, 19, 34, 0.94);
    border: 3px solid rgba(148,163,184,0.22);
    border-radius: 42px;
    box-shadow: 0 40px 90px rgba(0,0,0,0.72), inset 0 1px 0 rgba(255,255,255,0.08);
    overflow: hidden;
  }}
  .mon-bar {{
    height: 76px; background: rgba(20, 29, 50, 0.95);
    border-bottom: 2px solid rgba(148,163,184,0.14);
    display: flex; align-items: center; padding: 0 32px; justify-content: space-between;
  }}
  .dots {{ display: flex; gap: 12px; }}
  .dot {{ width: 18px; height: 18px; border-radius: 50%; }}
  .dot.r {{ background: #ef4444; }} .dot.y {{ background: #f59e0b; }} .dot.g {{ background: #10b981; }}
  .mon-title {{ font-size: 24px; font-weight: 800; letter-spacing: 3px; color: #94a3b8; }}
  .mon-live {{
    font-size: 20px; font-weight: 800; color: {pal['accent']};
    background: rgba(255,255,255,0.06); border: 1.5px solid {pal['accent']};
    padding: 6px 16px; border-radius: 999px;
  }}
  #canvas {{
    position: absolute; top: 76px; left: 0; right: 0; bottom: 0;
    padding: 52px 48px; display: flex; flex-direction: column;
    justify-content: center; align-items: center;
  }}
  .badge {{
    font-size: 26px; font-weight: 800; letter-spacing: 2.5px;
    color: {pal['accent']}; background: rgba(255,255,255,0.06);
    border: 2px solid {pal['accent']}; padding: 12px 28px;
    border-radius: 999px; margin-bottom: 36px; text-transform: uppercase;
  }}
  .hero-num {{
    font-size: 108px; font-weight: 900; letter-spacing: -3px;
    color: {pal['accent']}; text-align: center; margin-bottom: 22px;
  }}
  .hero-sub {{
    font-size: 36px; font-weight: 700; color: #e2e8f0; text-align: center;
    line-height: 1.35; margin-bottom: 44px; max-width: 820px;
  }}
  .two-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; width: 100%; }}
  .card {{
    background: rgba(30,41,59,0.72); border: 2px solid rgba(148,163,184,0.22);
    border-radius: 28px; padding: 32px; text-align: center;
  }}
  .card-k {{ font-size: 22px; color: #94a3b8; letter-spacing: 2px; font-weight: 700; margin-bottom: 12px; }}
  .card-v {{ font-size: 44px; font-weight: 900; color: #f8fafc; }}
  .bars-box {{
    width: 100%; height: 580px; display: flex; align-items: flex-end;
    justify-content: space-between; gap: 22px; padding: 24px 12px 10px;
    border-bottom: 3px solid rgba(148,163,184,0.25);
  }}
  .bar-col {{ flex: 1; display: flex; flex-direction: column; align-items: center; height: 100%; justify-content: flex-end; }}
  .bar-val {{ font-size: 24px; font-weight: 800; color: #f1f5f9; margin-bottom: 10px; }}
  .bar-fill {{ width: 100%; border-radius: 18px 18px 4px 4px; background: linear-gradient(180deg, {pal['accent2']}, #1d4ed8); }}
  .bar-fill.hot {{ background: linear-gradient(180deg, {pal['accent']}, #f97316); }}
  .bar-lbl {{ font-size: 23px; font-weight: 700; color: #94a3b8; margin-top: 16px; }}
  .prog-card {{
    width: 100%; background: rgba(30,41,59,0.68); border: 2px solid rgba(148,163,184,0.24);
    border-radius: 28px; padding: 36px; margin-bottom: 28px;
  }}
  .prog-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }}
  .prog-lbl {{ font-size: 30px; font-weight: 800; }}
  .prog-pct {{ font-size: 52px; font-weight: 900; }}
  .prog-track {{ width: 100%; height: 28px; background: rgba(15,23,42,0.92); border-radius: 999px; overflow: hidden; }}
  .prog-fill {{ height: 100%; border-radius: 999px; }}
  .step-row {{
    width: 100%; background: rgba(30,41,59,0.72); border-left: 8px solid {pal['accent']};
    border-radius: 20px; padding: 26px 32px; margin-bottom: 22px;
    display: flex; align-items: center; gap: 24px;
  }}
  .step-n {{ font-size: 38px; font-weight: 900; color: {pal['accent']}; min-width: 60px; }}
  .step-t {{ font-size: 32px; font-weight: 800; color: #f8fafc; }}
  .cta-box {{
    width: 100%; background: rgba(15,23,42,0.92); border: 3px solid {pal['accent']};
    border-radius: 34px; padding: 48px; text-align: center;
  }}
  .input-sim {{
    width: 100%; background: #070b14; border: 2px solid rgba(148,163,184,0.35);
    border-radius: 22px; padding: 26px 32px; font-size: 42px; font-weight: 900;
    color: {pal['accent']}; text-align: left; margin: 30px 0;
  }}
  .btn-sim {{
    display: inline-block; padding: 22px 64px; border-radius: 22px;
    font-size: 34px; font-weight: 900; background: {pal['accent']}; color: #070b14;
  }}
  #footer {{
    position: absolute; bottom: 135px; left: 0; width: 1080px; text-align: center;
    font-size: 25px; font-weight: 800; letter-spacing: 5px; color: rgba(148,163,184,0.55);
  }}
</style>
</head>
<body>
<div id="stage">
  <div id="grid"></div>
  <div id="caption-wrap"><div id="caption-pill"></div></div>
  <div id="monitor">
    <div class="mon-bar">
      <div class="dots"><div class="dot r"></div><div class="dot y"></div><div class="dot g"></div></div>
      <div class="mon-title" id="mon-title">{brand_title}</div>
      <div class="mon-live">● LIVE</div>
    </div>
    <div id="canvas"></div>
  </div>
  <div id="footer">{brand_title} · AIRA STUDIO v6</div>
</div>
<script>
const DATA = {payload_json};
const easeOutCubic = t => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
const easeOutBack = t => {{
  t = Math.max(0, Math.min(1, t));
  const c1 = 1.70158, c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}};

window.renderAt = function(t) {{
  document.getElementById("grid").style.backgroundPosition = `${{(t * 18).toFixed(1)}}px ${{(t * 18).toFixed(1)}}px`;
  const sc = DATA.scenes.find(s => t >= s.t0 && t < s.t1) || DATA.scenes[DATA.scenes.length - 1];
  const dur = Math.max(0.2, sc.t1 - sc.t0);
  const lt = Math.max(0, t - sc.t0);
  const prog = Math.max(0, Math.min(0.999, lt / dur));

  // Top sleek word-by-word captions (5-word punchy window)
  const words = sc.words || [];
  const aIdx = Math.min(words.length - 1, Math.floor(prog * words.length));
  const chunk = Math.floor(Math.max(0, aIdx) / 6);
  const cWords = words.slice(chunk * 6, chunk * 6 + 6);
  const relA = aIdx - chunk * 6;
  document.getElementById("caption-pill").innerHTML = cWords
    .map((w, i) => `<span class="cw ${{i === relA ? 'active' : ''}}">${{w}}</span>`).join("");

  document.getElementById("mon-title").textContent = sc.header || DATA.brand_title;
  const monScale = 0.96 + 0.04 * easeOutBack(Math.min(1, lt / 0.32));
  document.getElementById("monitor").style.transform = `scale(${{monScale.toFixed(4)}})`;

  const cv = document.getElementById("canvas");
  const vd = sc.viz_data || {{}};
  const ac = DATA.palette.accent;
  const ac2 = DATA.palette.accent2;

  if (sc.viz_type === "counter_hook") {{
    const target = Number(vd.number || 100);
    const prefix = vd.prefix || "";
    const suffix = vd.suffix || "%";
    const cur = Math.round(target * easeOutCubic(Math.min(1, lt / 1.4)));
    const s1 = easeOutBack(Math.min(1, Math.max(0, (lt - 0.35) / 0.4)));
    const s2 = easeOutBack(Math.min(1, Math.max(0, (lt - 0.65) / 0.4)));
    cv.innerHTML = `
      <div class="badge">${{sc.callout}}</div>
      <div class="hero-num">${{prefix}}${{cur.toLocaleString()}}${{suffix}}</div>
      <div class="hero-sub">${{vd.subtitle || sc.narration}}</div>
      <div class="two-grid">
        <div class="card" style="transform:scale(${{(0.75+0.25*s1).toFixed(3)}});opacity:${{Math.min(1,s1).toFixed(2)}}">
          <div class="card-k">${{vd.left_label || "REALITY"}}</div>
          <div class="card-v">${{vd.left_value || "SHOCKING"}}</div>
        </div>
        <div class="card" style="transform:scale(${{(0.75+0.25*s2).toFixed(3)}});opacity:${{Math.min(1,s2).toFixed(2)}}">
          <div class="card-k">${{vd.right_label || "IMPACT"}}</div>
          <div class="card-v" style="color:${{ac}}">${{vd.right_value || "MASSIVE"}}</div>
        </div>
      </div>`;
  }} else if (sc.viz_type === "bar_chart") {{
    const bars = Array.isArray(vd.bars) && vd.bars.length >= 3 ? vd.bars.slice(0, 5) : [
      {{label: "START", value: "10%", pct: 18}},
      {{label: "PHASE 2", value: "28%", pct: 36}},
      {{label: "PHASE 3", value: "52%", pct: 58}},
      {{label: "PEAK", value: "95%", pct: 94, hot: true}}
    ];
    const htmlBars = bars.map((b, i) => {{
      const bp = easeOutBack(Math.min(1, Math.max(0, (lt - i * 0.18) / 0.5)));
      const h = Math.max(4, (Number(b.pct || 50) * bp)).toFixed(1);
      return `<div class="bar-col">
        <div class="bar-val">${{b.value || ""}}</div>
        <div class="bar-fill ${{b.hot || i === bars.length - 1 ? 'hot' : ''}}" style="height:${{h}}%"></div>
        <div class="bar-lbl">${{b.label || ""}}</div>
      </div>`;
    }}).join("");
    cv.innerHTML = `<div class="badge">${{sc.callout}}</div><div class="bars-box">${{htmlBars}}</div>`;
  }} else if (sc.viz_type === "comparison_bars" || sc.viz_type === "vs_battle") {{
    const p1 = Math.round(Number(vd.pct_a || 88) * easeOutCubic(Math.min(1, lt / 1.0)));
    const p2 = Math.round(Number(vd.pct_b || 12) * easeOutCubic(Math.min(1, Math.max(0, (lt - 0.45) / 0.9))));
    cv.innerHTML = `
      <div class="badge">${{sc.callout}}</div>
      <div class="prog-card" style="border-color:rgba(248,113,113,0.55)">
        <div class="prog-top"><div class="prog-lbl" style="color:#fca5a5">${{vd.label_a || "MAJORITY TRAP"}}</div><div class="prog-pct" style="color:#ef4444">${{p1}}%</div></div>
        <div class="prog-track"><div class="prog-fill" style="width:${{Math.min(100,p1)}}%;background:linear-gradient(90deg,#dc2626,#f87171)"></div></div>
      </div>
      <div class="prog-card" style="border-color:${{ac}}">
        <div class="prog-top"><div class="prog-lbl" style="color:${{ac}}">${{vd.label_b || "SMART OUTLIER"}}</div><div class="prog-pct" style="color:${{ac}}">${{p2}}%</div></div>
        <div class="prog-track"><div class="prog-fill" style="width:${{Math.max(10,Math.min(100,p2))}}%;background:linear-gradient(90deg,${{ac2}},${{ac}})"></div></div>
      </div>`;
  }} else if (sc.viz_type === "timeline_steps") {{
    const steps = Array.isArray(vd.steps) && vd.steps.length ? vd.steps.slice(0, 4) : [
      sc.callout, "HIDDEN MECHANISM TRIGGERED", "UNEXPECTED PAYOFF"
    ];
    const rows = steps.map((stxt, i) => {{
      const sp = easeOutBack(Math.min(1, Math.max(0, (lt - i * 0.25) / 0.4)));
      return `<div class="step-row" style="transform:translateX(${{((1-sp)*80).toFixed(1)}}px);opacity:${{Math.min(1,sp).toFixed(2)}}">
        <div class="step-n">0${{i+1}}</div><div class="step-t">${{stxt}}</div>
      </div>`;
    }}).join("");
    cv.innerHTML = `<div class="badge">${{sc.callout}}</div>${{rows}}`;
  }} else if (sc.viz_type === "cta_typewriter") {{
    const kw = String(vd.keyword || "COMMENT").toUpperCase();
    const typed = kw.slice(0, Math.min(kw.length, Math.floor(Math.max(0, lt - 0.3) * 5.0)));
    const done = lt > 1.3;
    cv.innerHTML = `
      <div class="cta-box">
        <div class="hero-sub" style="margin-bottom:14px;font-size:44px;font-weight:900;color:#fff">${{sc.callout}}</div>
        <div style="font-size:28px;color:#94a3b8">${{sc.narration}}</div>
        <div class="input-sim">${{typed}}${{lt % 0.6 < 0.3 ? "|" : ""}}</div>
        <div class="btn-sim">${{done ? "LOCKED ✓" : "COMMENT NOW"}}</div>
      </div>`;
  }} else {{
    const pop = easeOutBack(Math.min(1, lt / 0.4));
    cv.innerHTML = `
      <div class="badge">${{sc.callout}}</div>
      <div class="card" style="width:100%;padding:54px 40px;transform:scale(${{(0.85+0.15*pop).toFixed(3)}})">
        <div class="hero-sub" style="margin-bottom:0;font-size:46px;font-weight:900;color:#fff">${{sc.narration}}</div>
      </div>`;
  }}
}};
window.renderAt(0);
</script>
</body>
</html>"""


def render_programmatic_motion_video(
    brand: dict,
    plan: dict,
    beats: list,
    wav_paths: list,
    work_dir: Path,
    out_mp4: Path,
) -> float:
    """Renders a full 1080x1920 30fps programmatic motion-graphics video via headless Chromium CDP."""
    chromium = _find_chromium()
    if not chromium:
        raise RuntimeError("Chromium/Google Chrome not found for programmatic_motion render.")

    style = str(brand.get("motion_style") or "finance_visual").strip()

    # 1. Exact beat durations & concatenated narration WAV
    durs, starts = [], []
    t_cur = 0.0
    for wp in wav_paths:
        _, dur = load_wav_envelope(Path(wp), fps=FPS)
        durs.append(dur)
        starts.append(t_cur)
        t_cur += dur
    total_dur = max(1.0, t_cur)

    voice_list = work_dir / "pm_voice_concat.txt"
    voice_list.write_text("\n".join(f"file '{Path(wp).resolve()}'" for wp in wav_paths), encoding="utf-8")
    voice_full = work_dir / "pm_voice_full.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(voice_list),
         "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1", str(voice_full)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 2. Voice-ducked real studio BGM + crisp SFX bed
    bgm_bed = work_dir / "pm_bgm_sfx.wav"
    build_studio_bgm_sfx_bed(total_dur, starts, beats, style, voice_full, bgm_bed)
    mixed_audio = work_dir / "pm_final_audio.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(voice_full), "-i", str(bgm_bed),
            "-filter_complex",
            "[0:a]highpass=f=80,acompressor=threshold=-18dB:ratio=2.6:attack=12:release=140,loudnorm=I=-14:TP=-1.5:LRA=8[v];[1:a]volume=0.82[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), str(mixed_audio),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 3. Write deterministic HTML timeline & launch headless Chromium CDP
    html_path = work_dir / "motion_timeline.html"
    html_path.write_text(_build_motion_html(brand, plan, beats, starts, durs, style), encoding="utf-8")

    port = 9225 + (os.getpid() % 40)
    chrome = subprocess.Popen(
        [
            chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "--no-first-run", "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={port}", f"--user-data-dir={(work_dir / 'chrome_pm_profile').resolve()}",
            f"--window-size={W},{H}", "--hide-scrollbars", f"file://{html_path.resolve()}",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        ws_url = None
        for _ in range(45):
            time.sleep(0.25)
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                for tab in tabs:
                    if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl"):
                        ws_url = tab["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
        if not ws_url:
            raise RuntimeError("Headless Chromium CDP did not open debugger port.")

        ws = _SimpleCDPWS(ws_url)
        ws.call("Emulation.setDeviceMetricsOverride", {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.3)

        ff = subprocess.Popen(
            [
                "ffmpeg", "-y",
                "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS), "-i", "-",
                "-i", str(mixed_audio),
                "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart",
                str(out_mp4),
            ],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )

        total_frames = max(1, int(round(total_dur * FPS)))
        try:
            for fi in range(total_frames):
                ts = fi / float(FPS)
                ws.call("Runtime.evaluate", {"expression": f"window.renderAt({ts:.4f})"})
                shot = ws.call("Page.captureScreenshot", {"format": "jpeg", "quality": 92})
                ff.stdin.write(base64.b64decode(shot["data"]))
        finally:
            if ff.stdin:
                ff.stdin.close()
            err = ff.stderr.read().decode("utf-8", errors="ignore") if ff.stderr else ""
            rc = ff.wait()
            ws.close()
            if rc != 0:
                raise RuntimeError(f"FFmpeg programmatic motion render failed ({rc}): {err[-350:]}")
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=5)
        except Exception:
            chrome.kill()

    return round(total_dur, 2)
