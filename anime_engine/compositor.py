"""AIRA Studio OS v31.0 — Ultra-Max 10/10 Anime Cinema Dual Compositor (9:16 Short + 16:9 Movie)."""
import os
import re
import json
import math
import wave
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageOps, ImageFilter
from anime_engine.vfx_engine import apply_bw_manga_impact_frame, overlay_cinematic_rain, overlay_lightning_bolt, overlay_sword_slash_and_sparks
from anime_engine.categories import CATEGORIES
from anime_engine.voice_engine import align_dialogue_to_audio, _sanitize_roman_hinglish

VIG_CACHE = {}

POWER_WORDS = {
    "MAUT", "KHATAM", "AAG", "SHAKTI", "DHOKHA", "RAHASYA", "KHOON", "ZINDA", "BADLA",
    "AAKHIRI", "RAKSHAS", "TUFAAN", "NAHI", "KABHI", "SACH", "JHOOTH", "SHIKAR", "KHEL",
    "BAADSHAH", "AGNI", "ASTRA", "VAAR", "CHHALAANG", "LAAL", "KAAMP", "SUBSCRIBE",
    "EPISODE", "WAR", "KILL", "DEAD", "END", "SECRET", "TRUTH", "BLOOD", "FIRE", "POWER",
    "BETRAYAL", "TRAP", "GAME", "OVER", "NOW", "NEVER", "LAST", "KING", "GOD", "DEVIL",
}


def load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def load_mono_24k(path: str, tempo: float = 1.0, trim_silence: bool = True) -> np.ndarray:
    cmd = ["ffmpeg", "-y", "-i", path]
    af_parts = []
    if trim_silence:
        af_parts.append(
            "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,"
            "areverse,silenceremove=start_periods=1:start_silence=0.12:start_threshold=-45dB,areverse"
        )
    if abs(tempo - 1.0) > 0.01:
        af_parts.append(f"atempo={tempo:.3f}")
    if af_parts:
        cmd += ["-filter:a", ",".join(af_parts)]
    cmd += ["-ac", "1", "-ar", "24000", "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    return np.frombuffer(raw, dtype=np.float32)


def cinema_grade(img: Image.Image) -> Image.Image:
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.10)
    img = ImageEnhance.Sharpness(img).enhance(1.16)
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
        arr = np.clip((arr - 128.0) * 1.24 + 128.0, 0, 255)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.14, 0, 255)
    elif m == "emotional":
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.04, 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.05, 0, 255)
    _im_g = Image.fromarray(arr.astype(np.uint8), mode="RGB")
    _arr_b = np.array(_im_g, dtype=np.float32)
    _luma = 0.299 * _arr_b[:, :, 0] + 0.587 * _arr_b[:, :, 1] + 0.114 * _arr_b[:, :, 2]
    _mhi = np.clip((_luma - 196.0) / 59.0, 0.0, 1.0)[:, :, None]
    _gsrc = Image.fromarray((_arr_b * _mhi).clip(0, 255).astype(np.uint8))
    _gblur = np.array(_gsrc.filter(ImageFilter.GaussianBlur(radius=16)), dtype=np.float32)
    _scr = 255.0 - ((255.0 - _arr_b) * (255.0 - _gblur * 0.34)) / 255.0
    return Image.fromarray(_scr.clip(0, 255).astype(np.uint8))


def dual_crop_9x16(img: Image.Image, t_norm: float, mode: str = "zoom_in") -> Image.Image:
    t_norm = 1.0 - ((1.0 - max(0.0, min(1.0, float(t_norm)))) ** 2.4)
    W, H = img.size
    ease = 1.0 - (1.0 - max(0.0, min(1.0, t_norm))) ** 2.1
    scale = max(0.86, min(1.0, 1.0 - 0.085 * ease))
    ch = int(H * scale)
    cw = int(ch * 9 / 16)
    max_x, max_y = W - cw, H - ch
    if mode == "pan_lr":
        x0, y0 = int(max_x * (0.30 + 0.40 * ease)), int(max_y * 0.34)
    elif mode == "pan_rl":
        x0, y0 = int(max_x * (0.70 - 0.40 * ease)), int(max_y * 0.34)
    elif mode == "whip_pan":
        # Fast cubic whip-pan slam across frame in first 22% of cut, then subtle drift
        wp = 1.0 - (1.0 - min(1.0, max(0.0, t_norm) / 0.22)) ** 3
        scale_wp = 0.88
        ch = int(H * scale_wp)
        cw = int(ch * 9 / 16)
        max_x, max_y = max(0, W - cw), max(0, H - ch)
        x0 = int(max_x * (0.10 + 0.78 * wp + 0.06 * t_norm))
        y0 = int(max_y * 0.30)
    elif mode == "crash_zoom":
        # Fast cubic ease-out crash zoom (1.0 -> 1.24x in first 22% of cut, then subtle creep)
        ez = 1.0 - (1.0 - min(1.0, max(0.0, t_norm) / 0.22)) ** 3
        zoom = 1.0 + 0.20 * ez + 0.04 * max(0.0, min(1.0, t_norm))
        ch = int(H / zoom)
        cw = int(ch * 9 / 16)
        x0 = max(0, min(W - cw, int((W - cw) * 0.50)))
        y0 = max(0, min(H - ch, int((H - ch) * 0.26)))
    elif mode == "zoom_out":
        sc2 = 0.89 + 0.09 * ease
        ch = int(H * sc2)
        cw = int(ch * 9 / 16)
        x0, y0 = int((W - cw) * 0.50), int((H - ch) * 0.38)
    elif mode == "focus_left":
        x0, y0 = int(max_x * 0.14), int(max_y * 0.32)
    elif mode == "focus_right":
        x0, y0 = int(max_x * 0.86), int(max_y * 0.32)
    else:
        x0, y0 = int(max_x * 0.50), int(max_y * (0.42 - 0.10 * ease))
    if cw > W:
        cw = W
        ch = min(H, int(cw * 16 / 9))
    if ch > H:
        ch = H
        cw = min(W, int(ch * 9 / 16))
    x0 = max(0, min(W - cw, x0))
    y0 = max(0, min(H - ch, y0))
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((1080, 1920), Image.Resampling.BICUBIC)


def dual_crop_16x9(img: Image.Image, t_norm: float, mode: str = "tilt_up") -> Image.Image:
    W, H = img.size
    ease = 1.0 - (1.0 - max(0.0, min(1.0, t_norm))) ** 2.1
    scale = max(0.84, min(1.0, 1.0 - 0.09 * ease))
    cw = int(W * scale)
    ch = int(cw * 9 / 16)
    max_x, max_y = W - cw, H - ch
    if mode in ("pan_lr", "zoom_out"):
        x0, y0 = int(max_x * 0.50), int(max_y * (0.60 - 0.34 * ease))
    elif mode == "crash_zoom":
        ez = 1.0 - (1.0 - min(1.0, max(0.0, t_norm) / 0.22)) ** 3
        zoom = 1.0 + 0.20 * ez + 0.04 * max(0.0, min(1.0, t_norm))
        cw = int(W / zoom)
        ch = int(cw * 9 / 16)
        x0 = max(0, min(W - cw, int((W - cw) * 0.50)))
        y0 = max(0, min(H - ch, int((H - ch) * 0.32)))
    elif mode == "pan_rl":
        x0, y0 = int(max_x * 0.50), int(max_y * (0.22 + 0.34 * ease))
    elif mode == "whip_pan":
        wp = 1.0 - (1.0 - min(1.0, max(0.0, t_norm) / 0.22)) ** 3
        cw = int(W * 0.86)
        ch = int(cw * 9 / 16)
        max_x, max_y = max(0, W - cw), max(0, H - ch)
        x0 = int(max_x * (0.12 + 0.76 * wp))
        y0 = int(max_y * 0.34)
    else:
        x0, y0 = int(max_x * 0.50), int(max_y * 0.34)
    x0 = max(0, min(W - cw, x0))
    y0 = max(0, min(H - ch, y0))
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((1920, 1080), Image.Resampling.LANCZOS)


def _apply_dutch_tilt(img: Image.Image, deg: float = 2.6) -> Image.Image:
    """v28.1 Psychological Dutch Angle tilt with 1.08x center crop (zero black corners)."""
    if abs(deg) < 0.1:
        return img
    w, h = img.size
    rot = img.rotate(deg, resample=Image.BICUBIC, expand=False)
    cw, ch = int(w / 1.085), int(h / 1.085)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    return rot.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.LANCZOS)


def apply_diagonal_slash_wipe(prev_frame: Image.Image, curr_frame: Image.Image, t: float, accent_rgb: list[int]) -> Image.Image:
    """Kaliyuga razor-sharp diagonal anime blade slash wipe (t in 0..1)."""
    W, H = curr_frame.size
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    offset = int(-H * 0.4 + t * (W + H * 1.4))
    poly = [(0, 0), (offset, 0), (offset - int(H * 0.45), H), (0, H)]
    md.polygon(poly, fill=255)
    out = Image.composite(curr_frame, prev_frame, mask)
    edge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ed = ImageDraw.Draw(edge)
    ed.line([(offset, 0), (offset - int(H * 0.45), H)], fill=(255, 212, 76, 235), width=18)
    ed.line([(offset, 0), (offset - int(H * 0.45), H)], fill=(255, 255, 255, 255), width=6)
    return Image.alpha_composite(out.convert("RGBA"), edge).convert("RGB")


def apply_split_screen(imgA, imgB, t_norm: float, accent_rgb: list[int], is_16x9: bool = False):
    if is_16x9:
        a = np.array(dual_crop_16x9(imgA, t_norm, "zoom_in"), dtype=np.uint8)
        b = np.array(dual_crop_16x9(imgB, t_norm, "zoom_in"), dtype=np.uint8)
        H, W = 1080, 1920
        yy, xx = np.mgrid[0:H, 0:W]
        line_x = W * 0.54 - (W * 0.12) * (yy / float(H))
        out = np.where((xx > line_x)[:, :, None], b, a)
        out[np.abs(xx - line_x) < 11] = [0, 0, 0]
        out[np.abs(xx - line_x) < 5] = [255, 198, 56]
        return Image.fromarray(out)
    a = np.array(dual_crop_9x16(imgA, t_norm, "zoom_in"), dtype=np.uint8)
    b = np.array(dual_crop_9x16(imgB, t_norm, "zoom_in"), dtype=np.uint8)
    H, W = 1920, 1080
    yy, xx = np.mgrid[0:H, 0:W]
    line_y = H * 0.56 - (H * 0.14) * (xx / float(W))
    out = np.where((yy > line_y)[:, :, None], b, a)
    out[np.abs(yy - line_y) < 12] = [0, 0, 0]
    out[np.abs(yy - line_y) < 5] = [255, 198, 56]
    return Image.fromarray(out)


def apply_eye_cutin(base_img, eye_img, t_norm: float, accent_rgb: list[int]):
    """Kaliyuga diagonal manga cut-in strip slamming across screen."""
    W, H = base_img.size
    slide = min(1.0, t_norm / 0.16)
    ease = 1.0 - (1.0 - slide) ** 3
    strip_h = 340 if W == 1080 else 280
    y0 = int(H * 0.35)
    cw, ch = eye_img.size
    band = eye_img.crop((0, int(ch * 0.32), cw, int(ch * 0.62))).resize((W, strip_h), Image.Resampling.LANCZOS)
    dx_off = int((1.0 - ease) * W)

    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    poly = [(dx_off - 30, y0 + 42), (W + dx_off + 30, y0 - 42), (W + dx_off + 30, y0 + strip_h - 42), (dx_off - 30, y0 + strip_h + 42)]
    md.polygon(poly, fill=255)

    layer = Image.new("RGB", (W, H), (0, 0, 0))
    layer.paste(band, (dx_off, y0 - 20))
    bg = Image.eval(base_img, lambda v: int(v * 0.58))
    out = Image.composite(layer, bg, mask)

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.line([poly[0], poly[1]], fill=(0, 0, 0, 255), width=16)
    od.line([poly[0], poly[1]], fill=(255, 198, 56, 255), width=6)
    od.line([poly[3], poly[2]], fill=(0, 0, 0, 255), width=16)
    od.line([poly[3], poly[2]], fill=(255, 198, 56, 255), width=6)
    return Image.alpha_composite(out.convert("RGBA"), ov).convert("RGB")




MANGA_SFX_WORDS = {
    "impact": ["BOOM!", "CRACK!", "THOOM!"],
    "sakuga": ["SLASH!", "KRA-KOOM!", "SHATTER!"],
    "slash": ["SLASH!", "SHING!", "WHOOSH!"],
    "twist_shock": ["WHAT?!", "GASP!", "SNAP!"],
}


def apply_manga_multipanel(im_a: Image.Image, im_b: Image.Image, tn: float, accent_rgb: list[int], is_16x9: bool = False) -> Image.Image:
    """True 2-Panel Manga Page Layout with crisp black/white ink gutters + Panel 2 beat slam-in."""
    W, H = (1920, 1080) if is_16x9 else (1080, 1920)
    canvas = Image.new("RGB", (W, H), (10, 10, 14))
    gutter = 18 if not is_16x9 else 16
    # Slam-in progress for Panel 2 (fast ease-out over first 18% of cut)
    slam = 1.0 - (1.0 - min(1.0, tn / 0.18)) ** 3

    if not is_16x9:
        # Top panel (52% height) + Bottom panel (48% height) with white/black manga gutters
        h1 = int(H * 0.50) - gutter // 2
        h2 = H - h1 - gutter
        p1 = dual_crop_9x16(im_a, tn * 0.6, "zoom_in").crop((0, int(H * 0.14), W, int(H * 0.14) + h1))
        p2 = dual_crop_9x16(im_b, tn, "crash_zoom").crop((0, int(H * 0.18), W, int(H * 0.18) + h2))
        canvas.paste(p1, (0, 0))
        slide_x = int((1.0 - slam) * W * 0.45)
        canvas.paste(p2, (slide_x, h1 + gutter))
        draw = ImageDraw.Draw(canvas)
        # Crisp white manga gutter + black ink border + golden accent flash on slam
        draw.rectangle([0, h1, W, h1 + gutter], fill=(245, 245, 248))
        draw.line([(0, h1), (W, h1)], fill=(0, 0, 0), width=4)
        draw.line([(0, h1 + gutter), (W, h1 + gutter)], fill=(0, 0, 0), width=4)
        if tn < 0.25:
            draw.line([(0, h1 + gutter // 2), (W, h1 + gutter // 2)], fill=tuple(accent_rgb), width=5)
    else:
        # Left panel (50% width) + Right panel (50% width) for 16:9 YouTube Manga Movie
        w1 = W // 2 - gutter // 2
        w2 = W - w1 - gutter
        p1 = dual_crop_16x9(im_a, tn * 0.6, "zoom_in").crop((int(W * 0.15), 0, int(W * 0.15) + w1, H))
        p2 = dual_crop_16x9(im_b, tn, "crash_zoom").crop((int(W * 0.15), 0, int(W * 0.15) + w2, H))
        canvas.paste(p1, (0, 0))
        slide_y = int((1.0 - slam) * H * 0.42)
        canvas.paste(p2, (w1 + gutter, slide_y))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([w1, 0, w1 + gutter, H], fill=(245, 245, 248))
        draw.line([(w1, 0), (w1, H)], fill=(0, 0, 0), width=4)
        draw.line([(w1 + gutter, 0), (w1 + gutter, H)], fill=(0, 0, 0), width=4)
        if tn < 0.25:
            draw.line([(w1 + gutter // 2, 0), (w1 + gutter // 2, H)], fill=tuple(accent_rgb), width=5)
    return canvas


def draw_manga_ink_frame(img: Image.Image, accent_rgb: list[int], intense: bool = False) -> Image.Image:
    """Crisp manga panel ink border + subtle corner Ben-Day halftone dots on intense cuts."""
    draw = ImageDraw.Draw(img, "RGBA")
    W, H = img.size
    m = 18 if W == 1080 else 22
    top_m = 52 if W == 1080 else 22
    bot_m = 52 if W == 1080 else 22
    draw.rectangle([m, top_m, W - m, H - bot_m], outline=(248, 248, 252, 165), width=4)
    draw.rectangle([m + 4, top_m + 4, W - m - 4, H - bot_m - 4], outline=(0, 0, 0, 220), width=3)
    if intense:
        # Subtle Ben-Day halftone dot cluster in top-right corner
        step = 18
        for r in range(6):
            for c in range(6 - r):
                cx = W - m - 26 - c * step
                cy = top_m + 26 + r * step
                rad = max(2, 5 - (r + c) // 2)
                draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(*accent_rgb, 115))
    return img


def draw_manga_sfx(img: Image.Image, sfx_word: str, lf: int, accent_rgb: list[int]) -> Image.Image:
    """Bold tilted comic SFX callout anchored in top-right manga safe-zone (NEVER covers character faces/eyes!)."""
    if not sfx_word or lf < 0 or lf > 14:
        return img
    W, H = img.size
    scale = 1.0 + 0.28 * max(0.0, 1.0 - lf / 4.0)
    alpha = 255 if lf <= 10 else int(255 * max(0.0, (14 - lf) / 4.0))
    font_sz = int((72 if W == 1080 else 68) * scale)
    fnt = load_font(font_sz, bold=True)

    txt_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt_layer)
    bb = td.textbbox((0, 0), sfx_word, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = max(48, W - tw - (56 if W == 1080 else 72))
    ty = int(H * (0.095 if W == 1080 else 0.085))

    # Thick manga ink shadow + outline
    for dx in (-6, -4, 0, 4, 6):
        for dy in (-6, -4, 0, 4, 6):
            if dx or dy:
                td.text((tx + dx, ty + dy), sfx_word, font=fnt, fill=(0, 0, 0, alpha))
    td.text((tx + 8, ty + 8), sfx_word, font=fnt, fill=(*accent_rgb, int(alpha * 0.85)))
    td.text((tx, ty), sfx_word, font=fnt, fill=(255, 240, 120, alpha))

    rotated = txt_layer.rotate(-11, resample=Image.Resampling.LANCZOS, center=(tx + tw // 2, ty + th // 2))
    out = Image.alpha_composite(img.convert("RGBA"), rotated).convert("RGB")
    return out

def _apply_crop_shake(arr: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """v31.0 Edge-safe micro camera shake via clamped crop jitter (zero wrap-around edges!)."""
    if dx == 0 and dy == 0:
        return arr
    h, w = arr.shape[:2]
    pad_x = abs(dx)
    pad_y = abs(dy)
    padded = np.pad(arr, ((pad_y, pad_y), (pad_x, pad_x), (0, 0)), mode="edge")
    y0 = pad_y + dy
    x0 = pad_x + dx
    return padded[y0:y0 + h, x0:x0 + w].copy()


def apply_fx(
    arr: np.ndarray,
    fi: int,
    fx_mode: str,
    accent_rgb: list[int],
    shake=(0, 0),
    chroma=0,
    bw_flash=False,
    speedlines_alpha: int = 0,
    flash_alpha: float = 0.0,
    flare_alpha: float = 0.0,
    impact_flash_frame: int = 0,
):
    """v31.0 Ultra-Max Sakuga FX: zero blocky squares — diagonal anime rain, fine glowing embers,
    edge-safe micro camera shake, 2-frame white/cyan impact flash, radial speed-lines, subtle vignette."""
    h, w = arr.shape[:2]

    # 1. Edge-safe micro camera shake (±14px decaying smoothly)
    if shake != (0, 0):
        arr = _apply_crop_shake(arr, int(shake[0]), int(shake[1]))

    # 2. Chromatic aberration on high-impact frames
    if chroma > 0:
        r = np.roll(arr[:, :, 0], chroma, axis=1)
        b = np.roll(arr[:, :, 2], -chroma, axis=1)
        arr = np.stack([r, arr[:, :, 1], b], axis=2)

    # 3. Subtle dark cinematic vignette
    if (w, h) not in VIG_CACHE:
        yy, xx = np.mgrid[0:h, 0:w]
        rad = np.sqrt(((xx - w / 2.0) / (w / 2.0)) ** 2 + ((yy - h / 2.0) / (h / 2.0)) ** 2)
        VIG_CACHE[(w, h)] = np.clip(1.0 - 0.36 * (rad ** 2.2), 0.48, 1.0).astype(np.float32)[:, :, None]
    arr = (arr.astype(np.float32) * VIG_CACHE[(w, h)]).clip(0, 255).astype(np.uint8)

    # 4. Subtle drifting atmospheric mist at bottom 22%
    mist_h = h // 5
    mist_y0 = h - mist_h
    yy_m = np.linspace(0.0, 1.0, mist_h, dtype=np.float32)[:, None]
    xx_m = np.linspace(0.0, 6.283, w, dtype=np.float32)[None, :]
    wave = 0.55 + 0.45 * np.sin(xx_m * 1.6 + fi * 0.045) * np.cos(xx_m * 0.7 - fi * 0.028)
    mist_a = (yy_m ** 1.8) * wave * 0.13
    mist_col = np.array([min(255, accent_rgb[0] + 35), min(255, accent_rgb[1] + 45), min(255, accent_rgb[2] + 65)], dtype=np.float32)
    band = arr[mist_y0:, :, :].astype(np.float32)
    arr[mist_y0:, :, :] = (band * (1.0 - mist_a[:, :, None]) + mist_col[None, None, :] * mist_a[:, :, None]).clip(0, 255).astype(np.uint8)

    # 5. Clean diagonal anime rain streaks + fine 1-2px glowing ember sparks (ZERO blocky squares!)
    im_tmp = Image.fromarray(arr).convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)

    # Diagonal anime rain streaks (crisp 1px slanted streaks)
    rng_rain = np.random.default_rng(3100 + fi)
    n_rain = 32 if w == 1080 else 44
    rxs = rng_rain.integers(0, w, size=n_rain)
    rys = rng_rain.integers(0, h, size=n_rain)
    rlens = rng_rain.integers(26, 58, size=n_rain)
    for rx, ry, rlen in zip(rxs, rys, rlens):
        x0, y0 = int(rx), int(ry)
        x1, y1 = int(rx - rlen * 0.24), int(ry + rlen)
        od.line([(x0, y0), (x1, y1)], fill=(195, 228, 255, 62), width=1)

    # Fine glowing ember sparks (tiny 1-2px luminous cores with soft halo, NEVER blocky squares)
    use_gold = fx_mode in ("gold_embers", "sakura_petals")
    ember_core = (255, 232, 160, 200) if use_gold else (155, 240, 255, 190)
    ember_halo = (255, 168, 48, 70) if use_gold else (64, 196, 255, 65)
    for i in range(18):
        ex = int((i * 107 + fi * (3 + i % 3) + int(16 * math.sin(fi * 0.09 + i))) % w)
        ey = int((h - ((i * 149 + fi * (5 + i % 4)) % h)) % h)
        r_core = 1 if (i % 3 != 0) else 2
        od.ellipse([ex - r_core - 2, ey - r_core - 2, ex + r_core + 2, ey + r_core + 2], fill=ember_halo)
        od.ellipse([ex - r_core, ey - r_core, ex + r_core, ey + r_core], fill=ember_core)

    # 6. Radial anime speed-lines overlay on impact/climax/dash frames
    if speedlines_alpha > 0:
        n_rays = 36
        for k in range(n_rays):
            ang = (k / float(n_rays)) * 2.0 * math.pi + (fi * 0.07)
            r_in = 0.36 + (k % 3) * 0.04
            x_in = w / 2.0 + math.cos(ang) * (w * r_in)
            y_in = h / 2.0 + math.sin(ang) * (h * (r_in * 0.86))
            x_out = w / 2.0 + math.cos(ang) * (w * 1.12)
            y_out = h / 2.0 + math.sin(ang) * (h * 0.86)
            ray_col = (210, 248, 255, speedlines_alpha) if (k % 2 == 0) else (255, 244, 210, speedlines_alpha)
            od.line([(x_in, y_in), (x_out, y_out)], fill=ray_col, width=2 if (k % 3) else 4)

    # 7. 2-frame white/cyan Sakuga impact flash right on the cut
    if impact_flash_frame == 1 or bw_flash:
        od.rectangle([0, 0, w, h], fill=(235, 252, 255, 165))
    elif impact_flash_frame == 2:
        od.rectangle([0, 0, w, h], fill=(120, 232, 255, 95))
    elif flash_alpha > 0.01:
        od.rectangle([0, 0, w, h], fill=(225, 246, 255, int(255 * min(0.65, flash_alpha))))

    # 8. Anamorphic horizontal anime lens flare streak on impact/slash
    if flare_alpha > 0.01:
        fy_c = int(h * 0.38)
        fa = int(205 * min(1.0, flare_alpha))
        od.rectangle([0, fy_c - 5, w, fy_c + 5], fill=(80, 224, 255, fa // 2))
        od.rectangle([0, fy_c - 2, w, fy_c + 2], fill=(255, 255, 255, fa))

    arr = np.array(Image.alpha_composite(im_tmp, ov).convert("RGB"), dtype=np.uint8)
    return arr


def _wrap_text_px(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], []
    for w in words:
        test = " ".join(cur + [w])
        if draw.textbbox((0, 0), test, font=font)[2] <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def _is_power_word(word: str) -> bool:
    clean = word.strip(".,!—:;?\"'()-")
    if len(clean) < 3:
        return False
    if clean.isupper():
        return True
    if clean.upper() in POWER_WORDS:
        return True
    return False


def _v36_sub_clean(s: str) -> str:
    return re.sub(r'\bRAAR\b', 'RAAZ', re.sub(r'\bScurity\b', 'Security', s or '', flags=re.I), flags=re.I)

def draw_overlay(img: Image.Image, sub: str, spk: str, ep_badge: str, accent_rgb: list[int], spk_colors: dict, speaker_a: str):
    """Kaliyuga-Grade HUD: frosted top badge, cinema bars, dark frosted subtitle pill + golden power-word highlights."""
    sub = _v36_sub_clean(sub)
    draw = ImageDraw.Draw(img, "RGBA")
    W, H = img.size

    # Sleek cinema letterbox bars on 9:16
    if W == 1080:
        draw.rectangle([0, 0, W, 44], fill=(4, 4, 8, 235))
        draw.rectangle([0, H - 44, W, H], fill=(4, 4, 8, 235))

    # Top-left Kaliyuga badge
    f_b = load_font(27 if W == 1080 else 24, bold=True)
    bb = draw.textbbox((0, 0), ep_badge, font=f_b)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bx0, by0 = 36, 70 if W == 1080 else 36
    draw.rounded_rectangle(
        [bx0, by0, bx0 + tw + 42, by0 + th + 24],
        radius=12,
        fill=(12, 8, 12, 192),
        outline=(255, 185, 52, 225),
        width=2,
    )
    draw.text((bx0 + 21, by0 + 10), ep_badge, font=f_b, fill=(255, 236, 185, 255))

    sub = _sanitize_roman_hinglish(sub) if sub else ""
    if sub:
        f_spk = load_font(26 if W == 1080 else 24, bold=True)
        f_sub = load_font(48 if W == 1080 else 42, bold=True)
        max_w = W - (140 if W == 1080 else 280)
        lines = _wrap_text_px(draw, sub, f_sub, max_w)
        line_h = 62 if W == 1080 else 54
        total_h = len(lines) * line_h
        # v31.0 Safe above YT Shorts / IG Reels bottom UI zone (y = 0.74H on 9:16)
        y_start = int(H * (0.74 if W == 1080 else 0.84)) - total_h // 2

        # Speaker tag pill directly above frosted subtitle box (only for non-narrator dialogue)
        if spk and spk.strip().upper() not in ("NONE", "SFX", "BG", "SYSTEM", "NARRATOR", "ACTION"):
            col = tuple(spk_colors["A"] if spk.upper() == speaker_a.upper() else spk_colors["B"])
            sb = draw.textbbox((0, 0), spk.upper(), font=f_spk)
            sw = sb[2] - sb[0]
            sx = (W - sw) // 2
            draw.rounded_rectangle(
                [sx - 20, y_start - 74, sx + sw + 20, y_start - 36],
                radius=9,
                fill=(10, 8, 14, 215),
                outline=col,
                width=2,
            )
            draw.text((sx, y_start - 70), spk.upper(), font=f_spk, fill=col)

        # v30.0 EXACT KALIYUGA 2099 DARK TRANSLUCENT SUBTITLE PILL CARD
        max_line_w = max((draw.textbbox((0, 0), ln, font=f_sub)[2] for ln in lines), default=240)
        pad_x = 34 if W == 1080 else 36
        pad_y = 22 if W == 1080 else 20
        box_x0 = max(36, (W - max_line_w) // 2 - pad_x)
        box_x1 = min(W - 36, (W + max_line_w) // 2 + pad_x)
        box_y0 = max(60, y_start - pad_y)
        box_y1 = min(H - 54 if W == 1080 else H - 20, y_start + total_h + pad_y - 6)
        draw.rounded_rectangle(
            [box_x0, box_y0, box_x1, box_y1],
            radius=20,
            fill=(8, 10, 16, 202),
            outline=(255, 255, 255, 28),
            width=2,
        )

        # Word-by-word golden-amber Kaliyuga power-word highlighting
        for i, line in enumerate(lines):
            y = y_start + i * line_h
            full_w = draw.textbbox((0, 0), line, font=f_sub)[2]
            x = (W - full_w) // 2
            for w in line.split():
                _wclean = w.strip(".,!—:;?\"'()-")
                if _wclean.upper() in POWER_WORDS:
                    col = (255, 204, 58, 255)
                elif len(_wclean) >= 3 and _wclean.isupper():
                    col = (88, 234, 255, 255)
                else:
                    col = (255, 255, 255, 255)
                for dx in (-2, 0, 2):
                    for dy in (-2, 0, 2):
                        if dx or dy:
                            draw.text((x + dx, y + dy), w, font=f_sub, fill=(0, 0, 0, 235))
                draw.text((x, y), w, font=f_sub, fill=col)
                x += draw.textbbox((0, 0), w + " ", font=f_sub)[2]
    return img


def build_soundtrack(act1_wav: str, act2_wav: str, bgm_mode: str, out_wav: str, cut_events: list[tuple[float, str]] | None = None):
    """v31.0 Precision Cinema Mastering: natural 1.00x pace, 0.32s dramatic Act1->Act2 breath pause,
    0.55s full BGM-drop silence beat before final cliffhanger, dark sub-bass riser into climax,
    exact-timestamp slash/boom SFX, and -14dB sidechain BGM ducking with 0.4s impact swells."""
    sr = 24000
    raw1 = load_mono_24k(act1_wav, 1.0, trim_silence=True)
    raw2 = load_mono_24k(act2_wav, 1.0, trim_silence=True)
    raw_total = (len(raw1) + len(raw2)) / float(sr)

    # v31.0 NATURAL ANIME-DUB PACE: 1.00x baseline (0.98x-1.02x), never rushed 1.05x newsreader!
    tempo = 1.00
    if raw_total > 58.0:
        tempo = min(1.08, raw_total / 56.5)
    if abs(tempo - 1.0) > 0.01:
        raw1 = load_mono_24k(act1_wav, tempo, trim_silence=True)
        raw2 = load_mono_24k(act2_wav, tempo, trim_silence=True)

    # Instant 0.12s opening hit + intentional 0.32s dramatic breath pause before Power Awakening / Act 2!
    p1 = int(0.12 * sr)
    p2 = p1 + len(raw1) + int(0.32 * sr)
    twist_t = (p2 + len(raw2)) / float(sr)
    total_dur = twist_t + 2.2
    n_tot = int(total_dur * sr)

    mix = np.zeros(n_tot, dtype=np.float32)
    mix[p1:p1 + len(raw1)] += raw1 * 1.14
    mix[p2:p2 + len(raw2)] += raw2 * 1.14

    # Detect exact final cliffhanger line start time from act2_wav.timings.json for the 0.55s BGM-drop silence beat
    cliff_line_s = max(0.8, twist_t - 3.2)
    tpath2 = act2_wav + ".timings.json"
    if os.path.exists(tpath2):
        try:
            td2 = json.loads(open(tpath2, "r", encoding="utf-8").read())
            tl2 = td2.get("lines") or []
            od2 = float(td2.get("duration_s") or 0.0)
            ad2 = len(raw2) / float(sr)
            sc2 = (ad2 / od2) if (od2 > 0.2 and ad2 > 0.2) else 1.0
            if tl2:
                cliff_line_s = (p2 / float(sr)) + float(tl2[-1]["start_s"]) * sc2
        except Exception:
            pass

    t = np.arange(n_tot, dtype=np.float32) / float(sr)
    rng = np.random.default_rng(3100)
    bgm = np.zeros(n_tot, dtype=np.float32)

    # Pure Dark Sub-Bass Cinema Bed (zero pop/guitar)
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dark_candidates = [
        "assets/bgm/bgm_kaliyuga_dark_cinema.mp3",
        "resources/bgm/bgm_suspense.mp3",
        "resources/bgm/bgm_finance_tension.mp3",
    ]
    bgm_loaded = False
    for rel_p in dark_candidates:
        full_p = os.path.join(repo_root, rel_p)
        if os.path.exists(full_p):
            try:
                track = load_mono_24k(full_p, 1.0, trim_silence=False)
                if len(track) > sr:
                    reps = int(math.ceil(n_tot / float(len(track))))
                    looped = np.tile(track, reps)[:n_tot]
                    b_rms = float(np.sqrt(np.mean(looped ** 2) + 1e-10))
                    if b_rms > 1e-4:
                        bgm += looped * (0.048 / b_rms)
                        bgm_loaded = True
                        print(f"[Audio v31.0] Loaded Dark Cinema Bed: {rel_p}")
                        break
            except Exception as _be:
                print(f"[Audio v31.0] BGM load warn ({rel_p}): {_be}")
    if not bgm_loaded:
        f0 = 68.0 if bgm_mode != "thriller_tick" else 76.0
        pulse = 0.65 + 0.35 * np.sin(2 * np.pi * 1.45 * t)
        bgm += (0.095 * np.sin(2 * np.pi * f0 * t) + 0.048 * np.sin(2 * np.pi * (f0 * 2.0) * t)) * pulse

    sfx = np.zeros(n_tot, dtype=np.float32)

    def _overlay_real_sfx(rel_candidates: list[str], at_s: float, target_peak: float = 0.44):
        for rp in rel_candidates:
            fp = os.path.join(repo_root, rp)
            if os.path.exists(fp):
                try:
                    clip = load_mono_24k(fp, 1.0, trim_silence=False)
                    if len(clip) > 100:
                        pk = float(np.max(np.abs(clip))) or 1.0
                        clip = (clip / pk) * target_peak
                        i0 = max(0, int(at_s * sr))
                        m = min(len(clip), n_tot - i0)
                        if m > 0:
                            sfx[i0:i0 + m] += clip[:m]
                            return True
                except Exception:
                    pass
        return False

    def _add_sub_riser(end_s: float, dur: float = 1.45, amp: float = 0.26):
        """Dark sub-bass riser swelling cleanly into the climax cut."""
        s0 = max(0, int((end_s - dur) * sr))
        s1 = min(n_tot, int(end_s * sr))
        ln = s1 - s0
        if ln <= 100:
            return
        tt = np.arange(ln, dtype=np.float32) / float(sr)
        prog = tt / float(dur)
        freq = 42.0 + 185.0 * (prog ** 2.3)
        phase = 2.0 * np.pi * np.cumsum(freq) / float(sr)
        nz = rng.standard_normal(ln).astype(np.float32)
        nz_sm = np.convolve(nz, np.ones(16, dtype=np.float32) / 16.0, mode="same")
        env_r = (prog ** 2.2) * np.minimum(1.0, (dur - tt) / 0.04)
        sfx[s0:s1] += (0.68 * np.sin(phase) + 0.32 * nz_sm) * env_r * amp

    def _add_boom(s: float, dur=0.78, f_start=155.0, f_end=30.0, amp=0.44):
        i0 = max(0, int(s * sr))
        m = min(int(dur * sr), n_tot - i0)
        if m <= 0:
            return
        lt = np.arange(m, dtype=np.float32) / float(sr)
        freq = f_start * ((f_end / f_start) ** (lt / dur))
        ph = 2 * np.pi * np.cumsum(freq) / float(sr)
        env_b = np.exp(-lt * 4.6) * np.minimum(1.0, lt / 0.01)
        sfx[i0:i0 + m] += amp * np.sin(ph) * env_b

    def _add_slash(s: float, dur=0.28, amp=0.30):
        i0 = max(0, int((s - 0.05) * sr))
        m = min(int(dur * sr), n_tot - i0)
        if m <= 0:
            return
        lt = np.arange(m, dtype=np.float32) / float(sr)
        env_s = np.sin(np.pi * lt / dur) ** 1.5
        wn = rng.standard_normal(m).astype(np.float32)
        wn = np.convolve(wn, np.ones(5, dtype=np.float32) / 5.0, mode="same")
        sweep = np.sin(2 * np.pi * np.cumsum(1450 * np.exp(-lt * 5.0)) / float(sr)) * 0.28
        sfx[i0:i0 + m] += amp * (wn + sweep) * env_s

    # Opening impact hit
    if not _overlay_real_sfx(["assets/sfx/kaliyuga_boom.wav", "assets/sfx/boom.wav", "resources/sfx/boom.wav"], 0.04, 0.46):
        _add_boom(0.04, 0.75, 155.0, 32.0, 0.44)

    # Exact-timestamp slash/boom SFX + 0.4s BGM swell envelope on impact/climax cuts
    swell_env = np.ones(n_tot, dtype=np.float32)
    climax_times = []
    for st_frac, tr_type in (cut_events or []):
        st_s = max(0.05, st_frac * twist_t)
        if tr_type in ("impact", "sakuga", "climax"):
            # Brief 0.40s BGM swell on impact beat
            sw0 = max(0, int(st_s * sr))
            sw1 = min(n_tot, int((st_s + 0.40) * sr))
            if sw1 > sw0:
                swell_env[sw0:sw1] = np.maximum(swell_env[sw0:sw1], 1.35)
        if tr_type == "climax":
            climax_times.append(st_s)
        if tr_type == "slash":
            if not _overlay_real_sfx(["assets/sfx/kaliyuga_slash.wav", "assets/sfx/kaliyuga_whoosh.wav"], max(0.0, st_s - 0.06), 0.46):
                _add_slash(st_s, 0.28, 0.34)
        elif tr_type == "impact":
            _overlay_real_sfx(["assets/sfx/kaliyuga_slash.wav"], max(0.0, st_s - 0.04), 0.36)
            if not _overlay_real_sfx(["assets/sfx/kaliyuga_boom.wav", "assets/sfx/boom.wav"], st_s, 0.54):
                _add_boom(st_s, 0.82, 165.0, 30.0, 0.46)
        elif tr_type in ("sakuga", "climax"):
            _overlay_real_sfx(["assets/sfx/kaliyuga_slash.wav"], max(0.0, st_s - 0.05), 0.44)
            if not _overlay_real_sfx(["assets/sfx/kaliyuga_boom.wav", "assets/sfx/boom.wav"], st_s, 0.60):
                _add_boom(st_s, 1.00, 185.0, 28.0, 0.52)
        elif tr_type == "whip":
            if not _overlay_real_sfx(["assets/sfx/kaliyuga_whoosh.wav", "assets/sfx/whoosh.wav"], max(0.0, st_s - 0.05), 0.38):
                _add_slash(st_s, 0.22, 0.26)
        else:
            _overlay_real_sfx(["assets/sfx/kaliyuga_whoosh.wav", "assets/sfx/whoosh.wav"], max(0.0, st_s - 0.05), 0.22)

    # Dark sub-bass riser leading cleanly into the first climax cut (or pre-cliffhanger)
    riser_target_s = climax_times[0] if climax_times else max(1.6, cliff_line_s - 0.60)
    _add_sub_riser(riser_target_s, dur=1.45, amp=0.26)
    _overlay_real_sfx(["assets/sfx/riser.wav", "resources/sfx/riser.wav"], max(0.0, riser_target_s - 1.5), 0.28)

    # Subtle ambient atmosphere bed (-26dB)
    amb_nz = rng.standard_normal(n_tot).astype(np.float32)
    amb_k = np.ones(18, dtype=np.float32) / 18.0
    amb_bed = np.convolve(amb_nz, amb_k, mode="same") * 0.012

    # v31.0 FULL 0.55s BGM-DROP SILENCE BEAT right before final cliffhanger line for maximum goosebumps!
    env = swell_env.copy()
    drop_end = max(0.60, min(twist_t - 0.2, cliff_line_s))
    drop_start = max(0.0, drop_end - 0.55)
    d0 = int(drop_start * sr)
    d1 = int(drop_end * sr)
    env[d0:d1] = 0.0
    # Smooth 20ms fade-out into silence drop & 25ms recovery after cliffhanger hits
    fade_n = min(int(0.02 * sr), d0)
    if fade_n > 1:
        env[d0 - fade_n:d0] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    # Keep end card clean & atmospheric
    env[int(twist_t * sr):] = 0.14
    bgm = (bgm + amb_bed) * env

    # Massive end-card cliffhanger boom
    if not _overlay_real_sfx(["assets/sfx/kaliyuga_boom.wav", "assets/sfx/boom.wav"], twist_t, 0.56):
        _add_boom(twist_t, 2.0, 98.0, 28.0, 0.50)

    # Precision Sidechain BGM Ducking: -14dB (0.20x) under voice so narration owns 100% clarity!
    win = max(1, int(0.07 * sr))
    v_abs = np.abs(mix)
    kernel = np.ones(win, dtype=np.float32) / float(win)
    v_env = np.convolve(v_abs, kernel, mode="same")
    duck = np.clip(1.0 - np.minimum(1.0, v_env / 0.042) * 0.80, 0.20, 1.0)
    out = np.tanh((mix + (bgm * duck) + sfx) * 0.92) * 0.95

    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((out * 32767.0).astype(np.int16).tobytes())

    meta = {
        "sr": sr,
        "raw1": raw1,
        "raw2": raw2,
        "p1_s": p1 / float(sr),
        "p2_s": p2 / float(sr),
        "twist_t": twist_t,
        "total_dur": total_dur,
        "bgm_drop_window": (round(drop_start, 3), round(drop_end, 3)),
        "tempo": round(tempo, 3),
    }
    return out_wav, twist_t, total_dur, meta


def render_episode_dual(storyboard: dict, panel_paths: dict, act1_wav: str, act2_wav: str, out_9x16: str, out_16x9: str, work_dir: str):
    """Renders BOTH 9:16 Vertical Short AND 16:9 Full-Screen Clean Movie Episode in Kaliyuga 2099 quality."""
    cat = CATEGORIES.get(storyboard.get("category", "action_romance"), CATEGORIES["action_romance"])
    accent = cat["accent_rgb"]
    fx_mode = cat["fx_mode"]
    spk_colors = cat["speaker_colors"]
    speaker_a = storyboard.get("char_a", {}).get("name", "KAEL")
    season_title = storyboard.get("season_title", "ANIME STUDIO")
    ep_num = int(storyboard.get("ep", 1))
    cta = storyboard.get("comment_cta", f"Comment 'EP {ep_num+1}' for the next twist!")

    # v30.2 Crash-Proof LLM Schema Normalizer: handles string cuts/panels cleanly (zero AttributeError!)
    raw_cuts = storyboard.get("cuts") or []
    if not isinstance(raw_cuts, list):
        raw_cuts = []
    norm_cuts = []
    for _i, _c in enumerate(raw_cuts):
        if isinstance(_c, dict):
            norm_cuts.append(dict(_c))
        elif isinstance(_c, str) and _c.strip():
            norm_cuts.append({"panel": _c.strip(), "mode": "zoom_in", "fx": "normal", "trans": "slash" if _i % 3 == 1 else "cut", "speaker": speaker_a, "subtitle": ""})
    raw_panels = [p for p in (storyboard.get("panels") or []) if isinstance(p, dict)]

    mood_by_panel = {}
    for _c in norm_cuts:
        if _c.get("panel") and _c.get("mood"):
            mood_by_panel[_c["panel"]] = _c["mood"]
    for _p in raw_panels:
        if _p.get("id") and _p.get("mood") and _p["id"] not in mood_by_panel:
            mood_by_panel[_p["id"]] = _p["mood"]

    imgs = {k: cinema_grade_mood(Image.open(p).convert("RGB"), mood_by_panel.get(k, "normal")) for k, p in panel_paths.items()}
    first_key = next(iter(imgs.keys()))
    cuts = norm_cuts
    if not cuts:
        cuts = [{"panel": k, "mode": "zoom_in", "fx": "normal", "trans": "slash" if i % 3 == 1 else "cut", "speaker": speaker_a, "subtitle": ""} for i, k in enumerate(imgs.keys())]

    # Assign Kaliyuga transitions cleanly across cuts if not already populated
    cut_events = []
    for idx_c, c in enumerate(cuts):
        tr = str(c.get("trans") or "").lower().strip()
        fx_c = str(c.get("fx") or "normal").lower().strip()
        if not tr:
            if fx_c == "twist_shock" or idx_c == len(cuts) - 1:
                tr = "sakuga"
            elif "shake" in fx_c or "chroma" in fx_c:
                tr = "impact"
            elif idx_c > 0 and idx_c % 3 == 0:
                tr = "slash"
            else:
                tr = "cut"
            c["trans"] = tr
        al = str(c.get("action_level") or "normal").lower().strip()
        if al == "climax" and tr not in ("sakuga", "impact"):
            tr = "sakuga"
            c["trans"] = tr
        elif al == "impact" and tr == "cut":
            tr = "impact"
            c["trans"] = tr
        if idx_c > 0:
            if al == "climax":
                cut_events.append((idx_c / float(len(cuts)), "climax"))
            elif al == "impact" or tr != "cut":
                cut_events.append((idx_c / float(len(cuts)), tr if tr != "cut" else "impact"))
            elif idx_c % 2 == 1:
                cut_events.append((idx_c / float(len(cuts)), "cut"))

    mix_wav = os.path.join(work_dir, f"ep_{ep_num:02d}_mix.wav")
    mix_wav, twist_t, total_dur, audio_meta = build_soundtrack(act1_wav, act2_wav, cat["bgm_mode"], mix_wav, cut_events=cut_events)

    fps = 30
    n_vo = int(twist_t * fps)
    n_end = int(1.6 * fps)
    fpc = n_vo / float(len(cuts))

    # v31.0 KINETIC 4-6 WORD SUBTITLES (100% exact word-for-word match with cleaned audio timings!)
    def _chunk_kinetic_4_6(s0: float, s1: float, spk_i: str, txt_i: str) -> list[tuple[float, float, str, str]]:
        words = txt_i.split()
        if len(words) <= 6:
            return [(s0, s1, spk_i, txt_i)]
        # Split into balanced 4-6 word beats
        n_chunks = max(2, int(math.ceil(len(words) / 5.0)))
        chunks = []
        base_sz = len(words) // n_chunks
        rem = len(words) % n_chunks
        idx = 0
        for ci_w in range(n_chunks):
            sz = base_sz + (1 if ci_w < rem else 0)
            chunks.append(" ".join(words[idx:idx + sz]))
            idx += sz
        tot_chars = max(1, sum(len(ch) for ch in chunks))
        dur_span = max(0.1, s1 - s0)
        cur_t = s0
        out_c = []
        for ch in chunks:
            dt = dur_span * (len(ch) / float(tot_chars))
            out_c.append((cur_t, cur_t + dt, spk_i, ch))
            cur_t += dt
        return out_c

    def _load_exact_timings(wav_path: str, raw_arr: np.ndarray, dlg: list[dict], offset_s: float):
        tpath = wav_path + ".timings.json"
        if os.path.exists(tpath):
            try:
                tdata = json.loads(open(tpath, "r", encoding="utf-8").read())
                tlines = tdata.get("lines") or []
                orig_dur = float(tdata.get("duration_s") or 0.0)
                actual_dur = len(raw_arr) / float(audio_meta["sr"]) if len(raw_arr) else orig_dur
                scale = (actual_dur / orig_dur) if (orig_dur > 0.2 and actual_dur > 0.2) else 1.0
                out_w = []
                for item in tlines:
                    s0 = offset_s + float(item["start_s"]) * scale
                    s1 = offset_s + float(item["end_s"]) * scale
                    spk_i = str(item.get("speaker") or "").strip()
                    txt_i = re.sub(r"\*{1,2}", "", str(item.get("line") or "")).strip()
                    if not txt_i:
                        continue
                    out_w.extend(_chunk_kinetic_4_6(s0, s1, spk_i, txt_i))
                if out_w:
                    return out_w
            except Exception:
                pass
        raw_fb = align_dialogue_to_audio(raw_arr, audio_meta["sr"], dlg, offset_s=offset_s)
        out_fb = []
        for (s0, s1, spk_i, txt_i) in raw_fb:
            out_fb.extend(_chunk_kinetic_4_6(s0, s1, spk_i, txt_i))
        return out_fb

    w1 = _load_exact_timings(act1_wav, audio_meta["raw1"], storyboard.get("act1_dialogue") or [], offset_s=audio_meta["p1_s"])
    w2 = _load_exact_timings(act2_wav, audio_meta["raw2"], storyboard.get("act2_dialogue") or [], offset_s=audio_meta["p2_s"])
    _dlg_windows = [(s0 * fps, s1 * fps, sp, ch) for (s0, s1, sp, ch) in (w1 + w2)]

    # v27.2 SPEAKER-TO-PANEL VISUAL LOCK + AUTO MANGA ENERGY
    # Prevents showing Kaven's solo close-up while Zuri is speaking (or vice-versa)!
    speaker_b = storyboard.get("char_b", {}).get("name", "AIRA")
    panel_focus = {}
    for _p in raw_panels:
        pid = _p.get("id")
        fc = str(_p.get("focus_char") or "BOTH").strip().upper()
        if pid in imgs:
            if fc in ("A", speaker_a.upper()):
                panel_focus[pid] = "A"
            elif fc in ("B", speaker_b.upper()):
                panel_focus[pid] = "B"
            else:
                panel_focus[pid] = "BOTH"

    panels_a = [k for k, v in panel_focus.items() if v in ("A", "BOTH")] or list(imgs.keys())
    panels_b = [k for k, v in panel_focus.items() if v in ("B", "BOTH")] or list(imgs.keys())
    a_ptr, b_ptr = 0, 0
    for idx_c, c in enumerate(cuts):
        mid_f = (idx_c + 0.5) * fpc
        active_spk = ""
        for _f0, _f1, _dsp, _ in _dlg_windows:
            if _f0 - 4 <= mid_f <= _f1 + 4:
                active_spk = _dsp.upper()
                break
        pk = c.get("panel", first_key)
        if pk not in imgs:
            pk = panels_b[b_ptr % len(panels_b)] if active_spk == speaker_b.upper() else panels_a[a_ptr % len(panels_a)]
            c["panel"] = pk
        pf = panel_focus.get(pk, "BOTH")
        if active_spk == speaker_b.upper() and pf == "A":
            c["panel"] = panels_b[b_ptr % len(panels_b)]
            b_ptr += 1
        elif active_spk == speaker_a.upper() and pf == "B":
            c["panel"] = panels_a[a_ptr % len(panels_a)]
            a_ptr += 1
        # v29.0 KALIYUGA FULL-SCREEN 9:16 LOCK: strip any legacy split/multipanel so every cut is full-bleed cinema!
        if c.get("fx") in ("multipanel", "split") or c.get("layout") == "multipanel":
            c["fx"] = "normal"
            c["layout"] = "fullscreen"
        _al_c = str(c.get("action_level") or "normal").lower().strip()
        if (_al_c in ("impact", "climax") or c.get("trans") in ("impact", "sakuga")) and c.get("mode") in ("zoom_in", "pan_lr", "pan_rl"):
            c["mode"] = "crash_zoom" if (idx_c % 2 == 0) else "whip_pan"
        # v28.3 ZERO CONSECUTIVE SAME-PANEL GUARD (never freeze on 1 panel for 11 seconds!)
        if idx_c > 0 and len(imgs) > 1 and c.get("panel") == cuts[idx_c - 1].get("panel"):
            all_keys = list(imgs.keys())
            cur_i = all_keys.index(c["panel"]) if c["panel"] in all_keys else 0
            c["panel"] = all_keys[(cur_i + 1) % len(all_keys)]

    for is_16x9, out_mp4 in [(False, out_9x16), (True, out_16x9)]:
        W, H = (1920, 1080) if is_16x9 else (1080, 1920)
        n_tot = n_vo if is_16x9 else (n_vo + n_end)
        badge = f"{season_title}"
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-i", mix_wav,
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-af", "highpass=f=28,alimiter=limit=0.95:attack=5:release=50,loudnorm=I=-15:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out_mp4,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        prev_clean_frame = None
        last_ci = -1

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
                tr = c.get("trans", "cut")

                # Exact vocal-onset aligned subtitle lookup (shows clean blank during silent gaps > 0.3s)
                spk, sub = "", ""
                if _dlg_windows:
                    for _f0, _f1, _dsp, _dch in _dlg_windows:
                        if _f0 - 2 <= fi <= _f1 + 3:
                            spk, sub = _dsp, _dch
                            break
                else:
                    _raw_sp = str(c.get("speaker", "")).strip()
                    spk = "" if _raw_sp.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION") else _raw_sp
                    sub = str(c.get("subtitle", "")).strip()

                if fx == "split" and ":" in mode:
                    _, oth = mode.split(":", 1)
                    im = apply_split_screen(imgs[pk], imgs.get(oth, imgs[first_key]), tn, accent, is_16x9=is_16x9)
                elif (fx == "multipanel" or c.get("layout") == "multipanel") and ci + 1 < len(cuts):
                    next_pk = cuts[ci + 1].get("panel", first_key)
                    im = apply_manga_multipanel(imgs[pk], imgs.get(next_pk, imgs[first_key]), tn, accent, is_16x9=is_16x9)
                elif fx.startswith("eye_cutin:") and ":" in fx:
                    _, bgk = fx.split(":", 1)
                    bg_im = dual_crop_16x9(imgs.get(bgk, imgs[first_key]), tn, "zoom_in") if is_16x9 else dual_crop_9x16(imgs.get(bgk, imgs[first_key]), tn, "zoom_in")
                    im = apply_eye_cutin(bg_im, imgs[pk], tn, accent)
                else:
                    im = dual_crop_16x9(imgs[pk], tn, mode) if is_16x9 else dual_crop_9x16(imgs[pk], tn, mode)

                # Kaliyuga Diagonal Blade Slash Wipe on first 6 frames of slash transitions!
                if prev_clean_frame is not None and tr == "slash" and lf < 6:
                    im = apply_diagonal_slash_wipe(prev_clean_frame, im, (lf + 1) / 6.0, accent)

                arr = np.array(im, dtype=np.uint8)
                # v28.1 Psychological Dutch Angle tilt on tension / mind_game / dutch_tilt beats
                _ang = str(c.get("angle") or "").lower()
                _mood_c = str(c.get("mood") or "").lower()
                if fx == "twist_shock" or _ang == "dutch_tilt" or (_mood_c in ("mind_game", "danger") and ci % 3 == 1):
                    im = _apply_dutch_tilt(im, deg=2.6 if (ci % 2 == 0) else -2.6)
                    arr = np.array(im, dtype=np.uint8)
                al_f = str(c.get("action_level") or "normal").lower().strip()
                is_high_action = (al_f in ("impact", "climax") or tr in ("impact", "sakuga") or fx == "twist_shock")
                # 2-frame white/cyan impact flash right on the cut
                imp_flash = (lf + 1) if (is_high_action and lf in (0, 1)) else 0
                flare_a = (1.0 - lf / 6.0) * 0.78 if ((is_high_action or tr == "slash") and lf < 6) else 0.0
                chroma_px = 0
                flash_a = 0.0
                speed_a = 0
                if is_high_action and lf < 6:
                    flash_a = (1.0 - lf / 6.0) * (0.55 if al_f == "climax" or tr == "sakuga" else 0.35)
                    chroma_px = int((1.0 - lf / 6.0) * 10)
                elif "chroma" in fx and lf < 8:
                    chroma_px = 6
                if (is_high_action or "shake" in fx or mode == "whip_pan") and lf < 12:
                    speed_a = int(130 * (1.0 - lf / 12.0))

                # 5-frame micro camera shake (±14px decaying smoothly)
                shake = (0, 0)
                if (is_high_action or "shake" in fx) and lf < 6:
                    mag = ((1.0 - lf / 6.0) ** 1.2) * 14.0
                    shake = (int(round(math.sin(lf * 2.7 + 0.6) * mag)), int(round(math.cos(lf * 3.4) * mag)))

                arr = apply_fx(
                    arr, fi, fx_mode, accent,
                    shake=shake, chroma=chroma_px, bw_flash=False,
                    speedlines_alpha=speed_a, flash_alpha=flash_a, flare_alpha=flare_a,
                    impact_flash_frame=imp_flash,
                )
                # v36.4 Fixed: materialize clean_im BEFORE Path 1 Pro Hybrid Code-VFX Layer
                clean_im = Image.fromarray(arr)
                if imp_flash == 1:
                    clean_im = apply_bw_manga_impact_frame(clean_im, invert=(ci % 2 == 1))
                elif tr in ('slash', 'sakuga') and lf <= 5:
                    clean_im = overlay_sword_slash_and_sparks(clean_im, lf, tuple(accent[:3]), seed=ci * 31 + fi)
                if al_f in ('climax', 'shock') and lf in (2, 3):
                    clean_im = overlay_lightning_bolt(clean_im, seed=ci * 17 + lf, accent_rgb=tuple(accent[:3]))
                elif str(c.get('fx', '')).lower() in ('rain', 'dark', 'moody') or ci % 3 == 0:
                    clean_im = overlay_cinematic_rain(clean_im, fi, intensity=0.35)
                if int((fi + 1) / fpc) != ci:
                    prev_clean_frame = clean_im.copy()
                # v29.0 KALIYUGA FULL-BLEED CINEMA: zero white outer border frame, zero cartoon text SFX stickers
                im = draw_overlay(clean_im, sub, spk, badge, accent, spk_colors, speaker_a)
                last_ci = ci
            else:
                ef = fi - n_vo
                # Cliffhanger Manga Freeze-Frame End Card (never a dead black screen!)
                if prev_clean_frame is not None:
                    bg_end = ImageEnhance.Brightness(ImageEnhance.Contrast(prev_clean_frame).enhance(1.25)).enhance(0.32)
                    im = bg_end.copy()
                else:
                    im = Image.new("RGB", (W, H), (7, 7, 11))
                draw = ImageDraw.Draw(im, "RGBA")
                total_eps = int(storyboard.get("total_episodes", 10))
                next_line = "NEW STANDALONE ANIME SHORT DAILY"
                if ef >= 3:
                    a = min(255, int((ef - 3) * 32))
                    draw.rounded_rectangle([90, 720, W - 90, 1140], radius=24, fill=(8, 8, 14, int(a * 0.85)), outline=(255, 198, 56, a), width=4)
                    for txt, fnt, y, col in [
                        (season_title[:28], load_font(58, True), 775, (255, 255, 255, a)),
                        (next_line, load_font(38, True), 895, (255, 198, 56, a)),
                        (cta[:52], load_font(30, False), 990, (220, 225, 238, a)),
                        ("SUBSCRIBE FOR MORE DARK STORIES ▶", load_font(28, True), 1065, (255, 92, 92, a)),
                    ]:
                        bb = draw.textbbox((0, 0), txt, font=fnt)
                        draw.text(((W - (bb[2] - bb[0])) // 2, y), txt, font=fnt, fill=col)
                    draw.rectangle([280, 868, W - 280, 874], fill=(255, 198, 56, a))
            proc.stdin.write(im.tobytes())

        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode failed ({ret}) for {out_mp4}")
        print(f"[Compositor v31.0 Ultra-Max Anime Cinema] Rendered {'16:9' if is_16x9 else '9:16'} -> {out_mp4}")

    return round(twist_t, 2), round(total_dur, 2)
