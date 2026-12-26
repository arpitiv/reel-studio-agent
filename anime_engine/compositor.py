"""Option A Dual Smart-Pan Compositor: Renders BOTH 9:16 Short & 16:9 Full-Screen Movie Episode."""
import os
import math
import wave
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
from anime_engine.categories import CATEGORIES

VIG_CACHE = {}


def load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def load_mono_24k(path: str, tempo: float = 1.0) -> np.ndarray:
    cmd = ["ffmpeg", "-y", "-i", path]
    if abs(tempo - 1.0) > 0.01:
        cmd += ["-filter:a", f"atempo={tempo:.3f}"]
    cmd += ["-ac", "1", "-ar", "24000", "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    return np.frombuffer(raw, dtype=np.float32)


def cinema_grade(img: Image.Image) -> Image.Image:
    img = ImageEnhance.Contrast(img).enhance(1.10)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = ImageEnhance.Sharpness(img).enhance(1.14)
    return img



def cinema_grade_mood(img: Image.Image, mood: str = "normal") -> Image.Image:
    """Story-driven dynamic lighting & color grading per scene emotion."""
    base = cinema_grade(img)
    m = (mood or "normal").lower().strip()
    if m == "normal":
        return base
    arr = np.array(base, dtype=np.float32)
    h, w, _ = arr.shape
    yy, xx = np.ogrid[:h, :w]
    dist = np.sqrt(((xx - w / 2.0) / (w * 0.55)) ** 2 + ((yy - h / 2.0) / (h * 0.55)) ** 2)
    vig = np.clip((dist - 0.55) * 0.85, 0.0, 0.65)
    if m in ("danger", "betrayal"):
        arr[:, :, 0] = np.clip(arr[:, :, 0] * (1.06 + 0.16 * vig), 0, 255)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * (0.90 - 0.35 * vig), 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * (0.94 - 0.28 * vig), 0, 255)
    elif m == "mind_game":
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.88 * (1.0 - 0.30 * vig), 0, 255)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.02 * (1.0 - 0.22 * vig), 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.10 * (1.0 - 0.18 * vig), 0, 255)
    elif m == "flashback":
        gray = arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114
        arr[:, :, 0] = np.clip(gray * 0.55 + arr[:, :, 0] * 0.52 + 12, 0, 255)
        arr[:, :, 1] = np.clip(gray * 0.50 + arr[:, :, 1] * 0.48 + 4, 0, 255)
        arr[:, :, 2] = np.clip(gray * 0.42 + arr[:, :, 2] * 0.38 - 8, 0, 255)
    elif m == "rage":
        arr = np.clip((arr - 128.0) * 1.22 + 128.0, 0, 255)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.12, 0, 255)
    elif m == "emotional":
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.04, 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.05, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGB")


def dual_crop_9x16(img: Image.Image, t_norm: float, mode: str = "zoom_in") -> Image.Image:
    W, H = img.size
    scale = max(0.90, min(1.0, 1.0 - 0.055 * t_norm))
    ch = int(H * scale)
    cw = int(ch * 9 / 16)
    max_x, max_y = W - cw, H - ch
    if mode == "pan_lr":
        x0, y0 = int(max_x * (0.35 + 0.30 * t_norm)), int(max_y * 0.35)
    elif mode == "pan_rl":
        x0, y0 = int(max_x * (0.65 - 0.30 * t_norm)), int(max_y * 0.35)
    elif mode == "zoom_out":
        sc2 = 0.92 + 0.06 * t_norm
        ch = int(H * sc2)
        cw = int(ch * 9 / 16)
        x0, y0 = int((W - cw) * 0.50), int((H - ch) * 0.38)
    elif mode == "focus_left":
        x0, y0 = int(max_x * 0.15), int(max_y * 0.32)
    elif mode == "focus_right":
        x0, y0 = int(max_x * 0.85), int(max_y * 0.32)
    else:
        x0, y0 = int(max_x * 0.50), int(max_y * (0.40 - 0.08 * t_norm))
    x0 = max(0, min(W - cw, x0))
    y0 = max(0, min(H - ch, y0))
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((1080, 1920), Image.Resampling.LANCZOS)


def dual_crop_16x9(img: Image.Image, t_norm: float, mode: str = "tilt_up") -> Image.Image:
    W, H = img.size
    scale = max(0.84, min(1.0, 1.0 - 0.08 * t_norm))
    cw = int(W * scale)
    ch = int(cw * 9 / 16)
    max_x, max_y = W - cw, H - ch
    if mode in ("pan_lr", "zoom_out"):
        x0, y0 = int(max_x * 0.50), int(max_y * (0.60 - 0.34 * t_norm))
    elif mode == "pan_rl":
        x0, y0 = int(max_x * 0.50), int(max_y * (0.22 + 0.34 * t_norm))
    else:
        x0, y0 = int(max_x * 0.50), int(max_y * 0.34)
    x0 = max(0, min(W - cw, x0))
    y0 = max(0, min(H - ch, y0))
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((1920, 1080), Image.Resampling.LANCZOS)


def apply_split_screen(imgA, imgB, t_norm: float, accent_rgb: list[int], is_16x9: bool = False):
    if is_16x9:
        a = np.array(dual_crop_16x9(imgA, t_norm, "zoom_in"), dtype=np.uint8)
        b = np.array(dual_crop_16x9(imgB, t_norm, "zoom_in"), dtype=np.uint8)
        H, W = 1080, 1920
        yy, xx = np.mgrid[0:H, 0:W]
        line_x = W * 0.54 - (W * 0.12) * (yy / float(H))
        out = np.where((xx > line_x)[:, :, None], b, a)
        out[np.abs(xx - line_x) < 7] = accent_rgb
        out[np.abs(xx - line_x) < 3] = [255, 250, 252]
        return Image.fromarray(out)
    a = np.array(dual_crop_9x16(imgA, t_norm, "zoom_in"), dtype=np.uint8)
    b = np.array(dual_crop_9x16(imgB, t_norm, "zoom_in"), dtype=np.uint8)
    H, W = 1920, 1080
    yy, xx = np.mgrid[0:H, 0:W]
    line_y = H * 0.56 - (H * 0.14) * (xx / float(W))
    out = np.where((yy > line_y)[:, :, None], b, a)
    out[np.abs(yy - line_y) < 7] = accent_rgb
    out[np.abs(yy - line_y) < 3] = [255, 250, 252]
    return Image.fromarray(out)


def apply_eye_cutin(base_img, eye_img, t_norm: float, accent_rgb: list[int]):
    arr = (np.array(base_img, dtype=np.float32) * 0.52).astype(np.uint8)
    H, W = arr.shape[:2]
    band_h = 340 if W == 1080 else 280
    eye_strip = np.array(eye_img.crop((40, 290, 984, 650)).resize((W, band_h), Image.Resampling.LANCZOS), dtype=np.uint8)
    slide = min(1.0, t_norm / 0.18)
    x_off = int((1.0 - slide) * W)
    y0 = int(H * 0.36)
    if x_off < W:
        vis = W - x_off
        arr[y0:y0 + band_h, x_off:W] = eye_strip[:, :vis]
        arr[y0 - 6:y0, x_off:W] = accent_rgb
        arr[y0 + band_h:y0 + band_h + 6, x_off:W] = accent_rgb
    return Image.fromarray(arr)


def apply_fx(arr: np.ndarray, fi: int, fx_mode: str, accent_rgb: list[int], shake=(0, 0), chroma=False, bw_flash=False):
    h, w = arr.shape[:2]
    if bw_flash:
        g = np.mean(arr, axis=2)
        hi = np.where(g > 116, 255, 8).astype(np.uint8)
        return np.stack([hi, hi, hi], axis=2)
    if shake != (0, 0):
        arr = np.roll(np.roll(arr, shake[1], axis=0), shake[0], axis=1)
    if chroma:
        r = np.roll(arr[:, :, 0], 5, axis=1)
        b = np.roll(arr[:, :, 2], -5, axis=1)
        arr = np.stack([r, arr[:, :, 1], b], axis=2)

    if (w, h) not in VIG_CACHE:
        yy, xx = np.mgrid[0:h, 0:w]
        rad = np.sqrt(((xx - w / 2.0) / (w / 2.0)) ** 2 + ((yy - h / 2.0) / (h / 2.0)) ** 2)
        VIG_CACHE[(w, h)] = np.clip(1.0 - 0.33 * (rad ** 2.2), 0.52, 1.0).astype(np.float32)[:, :, None]
    arr = (arr.astype(np.float32) * VIG_CACHE[(w, h)]).clip(0, 255).astype(np.uint8)

    if fx_mode == "rain_embers":
        rng = np.random.default_rng(1000 + fi)
        n_drops = 32 if w == 1080 else 44
        xs = rng.integers(0, w, size=n_drops)
        ys = rng.integers(0, h - 55, size=n_drops)
        for x, y in zip(xs, ys):
            for k in range(0, 38, 3):
                px, py = x - k // 4, y + k
                if 0 <= px < w and 0 <= py < h:
                    arr[py, px] = np.minimum(arr[py, px].astype(np.int32) + 52, 255).astype(np.uint8)
    elif fx_mode == "sakura_petals":
        for i in range(18):
            px = int((i * 127 + fi * (4 + i % 3) + int(20 * math.sin(fi * 0.08 + i))) % w)
            py = int((i * 163 + fi * (5 + i % 4)) % h)
            col = [255, 195, 215] if i % 3 else [255, 225, 145]
            arr[max(0, py - 3):min(h, py + 3), max(0, px - 5):min(w, px + 5)] = col
    elif fx_mode in ("gold_embers", "embers_blue", "dust_thriller"):
        col = accent_rgb
        for i in range(18):
            ex = int((i * 101 + fi * (2 + i % 4)) % w)
            ey = int((h - ((i * 139 + fi * (6 + i % 5)) % h)) % h)
            sz = 3 if i % 3 == 0 else 2
            arr[max(0, ey - sz):min(h, ey + sz), max(0, ex - sz):min(w, ex + sz)] = col
    return arr


def draw_overlay(img: Image.Image, sub: str, spk: str, ep_badge: str, accent_rgb: list[int], spk_colors: dict, speaker_a: str):
    draw = ImageDraw.Draw(img, "RGBA")
    W, H = img.size
    f_b = load_font(25 if W == 1080 else 24, bold=True)
    bb = draw.textbbox((0, 0), ep_badge, font=f_b)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bx0, by0 = 44, 68 if W == 1080 else 36
    draw.rounded_rectangle(
        [bx0, by0, bx0 + tw + 44, by0 + th + 24],
        radius=10,
        fill=(10, 12, 18, 198),
        outline=tuple(accent_rgb + [225]),
        width=2,
    )
    draw.text((bx0 + 22, by0 + 10), ep_badge, font=f_b, fill=(250, 250, 252, 255))

    if sub:
        f_spk = load_font(27 if W == 1080 else 25, bold=True)
        f_sub = load_font(42 if W == 1080 else 38, bold=True)
        max_chars = 28 if W == 1080 else 48
        words, lines, cur = sub.split(), [], ""
        for wd in words:
            if len(cur) + len(wd) + 1 <= max_chars:
                cur = (cur + " " + wd).strip()
            else:
                lines.append(cur)
                cur = wd
        if cur:
            lines.append(cur)

        base_y = int(H * (0.76 if W == 1080 else 0.78))
        if spk and spk.strip().upper() not in ("NONE", "SFX", "BG", "SYSTEM", "NARRATOR", "ACTION"):
            col = tuple(spk_colors["A"] if spk.upper() == speaker_a.upper() else spk_colors["B"])
            sb = draw.textbbox((0, 0), spk.upper(), font=f_spk)
            sw = sb[2] - sb[0]
            sx = (W - sw) // 2
            draw.rounded_rectangle([sx - 18, base_y - 48, sx + sw + 18, base_y - 10], radius=8, fill=(10, 12, 18, 208), outline=col, width=2)
            draw.text((sx, base_y - 45), spk.upper(), font=f_spk, fill=col)

        yc = base_y + 4
        for ln in lines:
            lb = draw.textbbox((0, 0), ln, font=f_sub)
            lx = (W - (lb[2] - lb[0])) // 2
            for ox, oy in [(-3, -3), (3, -3), (-3, 3), (3, 3), (0, 4)]:
                draw.text((lx + ox, yc + oy), ln, font=f_sub, fill=(0, 0, 0, 238))
            draw.text((lx, yc), ln, font=f_sub, fill=(255, 255, 255, 255))
            yc += 52 if W == 1080 else 46
    return img


def build_soundtrack(act1_wav: str, act2_wav: str, bgm_mode: str, out_wav: str):
    sr = 24000
    raw1 = load_mono_24k(act1_wav, 1.0)
    raw2 = load_mono_24k(act2_wav, 1.0)
    raw_total = (len(raw1) + len(raw2)) / sr
    # Auto-fit tempo so Shorts stay cleanly <= 59.5s!
    tempo = 1.0
    if raw_total > 55.0:
        tempo = min(1.25, raw_total / 54.5)
        raw1 = load_mono_24k(act1_wav, tempo)
        raw2 = load_mono_24k(act2_wav, tempo)

    p1 = int(0.25 * sr)
    p2 = p1 + len(raw1) + int(0.35 * sr)
    twist_t = (p2 + len(raw2)) / sr
    total_dur = twist_t + 3.2
    n_tot = int(total_dur * sr)

    mix = np.zeros(n_tot, dtype=np.float32)
    mix[p1:p1 + len(raw1)] += raw1 * 1.12
    mix[p2:p2 + len(raw2)] += raw2 * 1.12

    t = np.arange(n_tot, dtype=np.float32) / sr
    bgm = np.zeros(n_tot, dtype=np.float32)

    if bgm_mode == "piano_romance":
        chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [130.81, 196.0, 261.63], [196.0, 246.94, 293.66]]
        bar_s = 3.5
        for b in range(int(twist_t / bar_s) + 1):
            st = int(b * bar_s * sr)
            ln = min(int(bar_s * sr), max(0, n_tot - st))
            if ln <= 0:
                break
            tt = np.arange(ln, dtype=np.float32) / sr
            env = np.minimum(1.0, tt / 0.15) * np.exp(-tt * 0.65)
            sig = sum(0.018 * np.sin(2 * np.pi * f * tt) for f in chords[b % len(chords)])
            bgm[st:st + ln] += sig * env
    else:
        f0 = 65.41 if bgm_mode == "thriller_tick" else (82.41 if bgm_mode == "regression_brass" else 73.42)
        bgm += (0.044 * np.sin(2 * np.pi * f0 * t) + 0.022 * np.sin(2 * np.pi * (f0 * 1.5) * t)) * (0.68 + 0.32 * np.sin(2 * np.pi * 0.2 * t))
        if bgm_mode == "thriller_tick":
            k = 0
            while k * 0.5 < twist_t - 0.2:
                ti = int(k * 0.5 * sr)
                dur = int(0.03 * sr)
                if ti + dur < n_tot:
                    tt = np.arange(dur, dtype=np.float32) / sr
                    bgm[ti:ti + dur] += 0.09 * np.sin(2 * np.pi * (2400 if k % 2 == 0 else 1950) * tt) * np.exp(-tt * 95)
                k += 1

    # 0.35s Beat-Drop Silence right before twist + Sub-Bass Drop on HARD CUT!
    pre_sil = max(0.0, twist_t - 4.0)
    env = np.ones(n_tot, dtype=np.float32)
    env[int(pre_sil * sr):int((pre_sil + 0.35) * sr)] = 0.04
    env[int(twist_t * sr):] = 0.0
    bgm *= env

    bd = int(twist_t * sr)
    bd_len = int(2.5 * sr)
    if bd + bd_len < n_tot:
        tt = np.arange(bd_len, dtype=np.float32) / sr
        freq = 94.0 * np.exp(-tt * 1.35) + 31.0
        phase = 2 * np.pi * np.cumsum(freq) / sr
        bgm[bd:bd + bd_len] += 0.56 * np.sin(phase) * np.exp(-tt * 1.2)

    # Smooth envelope-following sidechain ducking: dip BGM by ~65% when narrator speaks, swell on pauses
    win = max(1, int(0.08 * sr))
    v_abs = np.abs(mix)
    kernel = np.ones(win, dtype=np.float32) / float(win)
    v_env = np.convolve(v_abs, kernel, mode="same")
    duck = np.clip(1.0 - np.minimum(1.0, v_env / 0.06) * 0.65, 0.35, 1.0)
    bgm = bgm * duck
    out = np.clip(mix + bgm, -0.96, 0.96)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((out * 32767.0).astype(np.int16).tobytes())
    return out_wav, twist_t, total_dur


def render_episode_dual(storyboard: dict, panel_paths: dict, act1_wav: str, act2_wav: str, out_9x16: str, out_16x9: str, work_dir: str):
    """Renders BOTH 9:16 Vertical Short AND 16:9 Full-Screen Clean Movie Episode from the same 1:1 masters."""
    cat = CATEGORIES.get(storyboard.get("category", "action_romance"), CATEGORIES["action_romance"])
    accent = cat["accent_rgb"]
    fx_mode = cat["fx_mode"]
    spk_colors = cat["speaker_colors"]
    speaker_a = storyboard.get("char_a", {}).get("name", "KAEL")
    season_title = storyboard.get("season_title", "ANIME STUDIO")
    ep_num = int(storyboard.get("ep", 1))
    cta = storyboard.get("comment_cta", f"Comment 'EP {ep_num+1}' for the next twist!")

    mood_by_panel = {}
    for _c in storyboard.get("cuts", []):
        if _c.get("panel") and _c.get("mood"):
            mood_by_panel[_c["panel"]] = _c["mood"]
    for _p in storyboard.get("panels", []):
        if _p.get("id") and _p.get("mood") and _p["id"] not in mood_by_panel:
            mood_by_panel[_p["id"]] = _p["mood"]
    imgs = {k: cinema_grade_mood(Image.open(p).convert("RGB"), mood_by_panel.get(k, "normal")) for k, p in panel_paths.items()}
    first_key = next(iter(imgs.keys()))
    cuts = storyboard.get("cuts", [])
    if not cuts:
        cuts = [{"panel": k, "mode": "zoom_in", "fx": "normal", "speaker": speaker_a, "subtitle": ""} for k in imgs.keys()]

    mix_wav = os.path.join(work_dir, f"ep_{ep_num:02d}_mix.wav")
    mix_wav, twist_t, total_dur = build_soundtrack(act1_wav, act2_wav, cat["bgm_mode"], mix_wav)

    fps = 30
    n_vo = int(twist_t * fps)
    n_end = int(3.2 * fps)
    fpc = n_vo / float(len(cuts))

    # Build spoken-dialogue subtitle schedule synced to ACTUAL voiceover lines (zero SFX/NONE garbage!)
    all_dlg = []
    for _d in (storyboard.get("act1_dialogue") or []) + (storyboard.get("act2_dialogue") or []):
        _ln = str(_d.get("line", "")).strip()
        _sp = str(_d.get("speaker", "")).strip()
        if _ln and _sp.upper() not in ("NONE", "SFX", "BG", "SYSTEM", "ACTION"):
            # Split long lines into crisp 6-word chunks so subtitles read like real anime!
            _words = _ln.split()
            for _j in range(0, len(_words), 6):
                _chunk = " ".join(_words[_j:_j+6])
                if _chunk:
                    all_dlg.append((_sp, _chunk, max(3, len(_chunk))))
    _total_chars = sum(x[2] for x in all_dlg) or 1
    _dlg_windows = []
    _cur_f = 0.0
    for _sp, _ch, _w in all_dlg:
        _span = (n_vo * _w) / float(_total_chars)
        _dlg_windows.append((_cur_f, _cur_f + _span, _sp, _ch))
        _cur_f += _span

    for is_16x9, out_mp4 in [(False, out_9x16), (True, out_16x9)]:
        W, H = (1920, 1080) if is_16x9 else (1080, 1920)
        n_tot = n_vo if is_16x9 else (n_vo + n_end)  # Clean cut for 16:9 Movie, Cliffhanger card for 9:16 Short!
        badge = f"{season_title}  ·  EP {ep_num:02d}"
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-i", mix_wav,
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-af", "highpass=f=32,equalizer=f=55:t=q:w=1.4:g=3.2,equalizer=f=220:t=q:w=1.2:g=1.4,acompressor=threshold=-18dB:ratio=2.8:attack=12:release=140,loudnorm=I=-14:TP=-1.5:LRA=9",
            "-c:a", "aac", "-b:a", "192k", "-shortest", out_mp4,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

        for fi in range(n_tot):
            if fi < n_vo:
                ci = min(len(cuts) - 1, int(fi / fpc))
                lf = fi - int(ci * fpc)
                tn = min(1.0, lf / max(1.0, fpc))
                c = cuts[ci]
                pk = c.get("panel", first_key)
                if pk not in imgs:
                    pk = first_key
                mode = c.get("mode", "zoom_in")
                fx = c.get("fx", "normal")
                spk, sub = "", ""
                if _dlg_windows:
                    for _f0, _f1, _dsp, _dch in _dlg_windows:
                        if _f0 <= fi < _f1:
                            spk, sub = _dsp, _dch
                            break
                    if not sub:
                        spk, sub = _dlg_windows[-1][2], _dlg_windows[-1][3]
                else:
                    _raw_sp = str(c.get("speaker", "")).strip()
                    spk = "" if _raw_sp.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION") else _raw_sp
                    sub = str(c.get("subtitle", "")).strip()

                if fx == "split" and ":" in mode:
                    _, oth = mode.split(":", 1)
                    im = apply_split_screen(imgs[pk], imgs.get(oth, imgs[first_key]), tn, accent, is_16x9=is_16x9)
                elif fx.startswith("eye_cutin:") and ":" in fx:
                    _, bgk = fx.split(":", 1)
                    bg_im = dual_crop_16x9(imgs.get(bgk, imgs[first_key]), tn, "zoom_in") if is_16x9 else dual_crop_9x16(imgs.get(bgk, imgs[first_key]), tn, "zoom_in")
                    im = apply_eye_cutin(bg_im, imgs[pk], tn, accent)
                else:
                    im = dual_crop_16x9(imgs[pk], tn, mode) if is_16x9 else dual_crop_9x16(imgs[pk], tn, mode)

                arr = np.array(im, dtype=np.uint8)
                chroma = "chroma" in fx or (fx == "twist_shock" and lf < 10)
                bw = fx == "twist_shock" and lf in (1, 2)
                shake = (0, 0)
                if "shake" in fx or fx == "twist_shock":
                    amp = 7 if (fx == "twist_shock" and lf < 8) else 0
                    shake = (int(math.sin(fi * 3.0) * amp), int(math.cos(fi * 2.8) * amp))
                arr = apply_fx(arr, fi, fx_mode, accent, shake=shake, chroma=chroma, bw_flash=bw)
                im = draw_overlay(Image.fromarray(arr), sub, spk, badge, accent, spk_colors, speaker_a)
            else:
                ef = fi - n_vo
                im = Image.new("RGB", (W, H), (7, 7, 11))
                draw = ImageDraw.Draw(im, "RGBA")
                if ef >= 4:
                    a = min(255, int((ef - 4) * 30))
                    for txt, fnt, y, col in [
                        (season_title, load_font(66, True), 790, (255, 255, 255, a)),
                        (f"EPISODE {ep_num + 1:02d}  ·  TOMORROW", load_font(38, True), 905, tuple(accent + [a])),
                        (cta, load_font(30, False), 1005, (200, 205, 220, a)),
                    ]:
                        bb = draw.textbbox((0, 0), txt, font=fnt)
                        draw.text(((W - (bb[2] - bb[0])) // 2, y), txt, font=fnt, fill=col)
                    draw.rectangle([340, 882, 740, 887], fill=tuple(accent + [a]))
            proc.stdin.write(im.tobytes())

        proc.stdin.close()
        proc.wait()
        print(f"[Compositor] Rendered {'16:9' if is_16x9 else '9:16'} -> {out_mp4}")

    return round(twist_t, 2), round(total_dur, 2)
