"""Neural Video Matting (PeterL1n/RobustVideoMatting ONNX) + Pure White Studio Cyclorama."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np
import requests

RVM_ONNX_URL = (
    "https://github.com/PeterL1n/RobustVideoMatting/releases/download/"
    "v1.0.0/rvm_mobilenetv3_fp32.onnx"
)
TARGET_W = 1080
TARGET_H = 1920


def ensure_rvm_model(models_dir: Path) -> Path:
    """Download rvm_mobilenetv3_fp32.onnx (~14.3 MB) once and cache it."""
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / "rvm_mobilenetv3_fp32.onnx"
    if model_path.exists() and model_path.stat().st_size > 10_000_000:
        return model_path

    print(f"[AD_STUDIO MATTE] Downloading RobustVideoMatting ONNX -> {model_path.name}")
    with requests.get(RVM_ONNX_URL, stream=True, timeout=180) as r:
        r.raise_for_status()
        with open(model_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    return model_path


def _build_white_cyclorama(w: int, h: int) -> np.ndarray:
    """100% Pure White Studio Cyclorama (BGR float32 0..1) with subtle Apple-studio depth."""
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    # Subtle studio key-light glow in upper-center, gentle floor gradient near bottom
    radial = np.clip(1.0 - 0.045 * (xx * xx + (yy - 0.35) ** 2), 0.93, 1.0)
    floor_fade = np.where(yy > 0.78, 1.0 - 0.045 * ((yy - 0.78) / 0.22), 1.0)
    lum = np.clip(radial * floor_fade, 0.92, 1.0)
    # Clean crisp studio white (#F9FAFB .. #FFFFFF)
    b = np.clip(lum * 1.000, 0.0, 1.0)
    g = np.clip(lum * 0.996, 0.0, 1.0)
    r = np.clip(lum * 0.992, 0.0, 1.0)
    return np.stack([b, g, r], axis=-1).astype(np.float32)


def _fit_vertical_frame(frame: np.ndarray, target_w: int = TARGET_W, target_h: int = TARGET_H) -> np.ndarray:
    """Scale and center-crop/pad input frame cleanly to 1080x1920 without distortion."""
    h, w = frame.shape[:2]
    scale = max(target_w / float(w), target_h / float(h))
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_CUBIC)
    x0 = max(0, (nw - target_w) // 2)
    y0 = max(0, (nh - target_h) // 2)
    return resized[y0 : y0 + target_h, x0 : x0 + target_w]


def _studio_polish_bgr(frame: np.ndarray) -> np.ndarray:
    """Subtle bright studio contrast & clean skin-tone polish."""
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.4, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    l_blend = cv2.addWeighted(l_ch, 0.65, l_eq, 0.35, 3)
    merged = cv2.merge([l_blend, a_ch, b_ch])
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def _mux_audio(video_only: Path, audio_wav: Path, output_mp4: Path) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_only),
        "-i",
        str(audio_wav),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_mp4


def process_presenter_video(
    input_mp4: Path,
    audio_wav: Path,
    output_mp4: Path,
    models_dir: Path,
    remove_background: bool = True,
    infer_height: int = 512,
) -> Tuple[Path, float]:
    """Process presenter footage at 1080x1920 @ 30fps with optional RVM neural white-studio matting."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    video_only = output_mp4.with_suffix(".video_only.mp4")

    if not remove_background:
        print("[AD_STUDIO MATTE] remove_background=false -> applying clean 1080x1920 studio grade...")
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_mp4),
            "-i",
            str(audio_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-vf",
            (
                f"scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=increase,"
                f"crop={TARGET_W}:{TARGET_H},fps=30,"
                "eq=contrast=1.05:brightness=0.02:saturation=1.06,unsharp=5:5:0.45"
            ),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return output_mp4, 30.0

    import onnxruntime as ort

    model_path = ensure_rvm_model(models_dir)
    sess_opts = ort.SessionOptions()
    sess_opts.intra_op_num_threads = 4
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    session = ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=["CPUExecutionProvider"])

    # Normalize source to clean constant 30fps first so frame timing matches audio 1:1
    cfr_mp4 = output_mp4.with_suffix(".cfr30.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_mp4),
            "-an",
            "-vf",
            f"fps=30,scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=increase,crop={TARGET_W}:{TARGET_H}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            str(cfr_mp4),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    cap = cv2.VideoCapture(str(cfr_mp4))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open normalized video: {cfr_mp4}")

    infer_w = int(round(TARGET_W * (infer_height / float(TARGET_H))))
    infer_w = max(64, infer_w - (infer_w % 2))
    bg_white = _build_white_cyclorama(TARGET_W, TARGET_H)

    # Recurrent memory tensors carried frame-to-frame (temporal hair/shoulder stability)
    rec = [np.zeros((1, 1, 1, 1), dtype=np.float32) for _ in range(4)]
    downsample_ratio = np.array([0.5], dtype=np.float32)

    ffmpeg_proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{TARGET_W}x{TARGET_H}",
            "-r",
            "30",
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(video_only),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    frame_count = 0
    try:
        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            if frame_bgr.shape[1] != TARGET_W or frame_bgr.shape[0] != TARGET_H:
                frame_bgr = _fit_vertical_frame(frame_bgr, TARGET_W, TARGET_H)

            # Inference at 288x512 -> crisp bilinear upsample of alpha to 1080x1920
            small_rgb = cv2.cvtColor(
                cv2.resize(frame_bgr, (infer_w, infer_height), interpolation=cv2.INTER_AREA),
                cv2.COLOR_BGR2RGB,
            )
            src = small_rgb.astype(np.float32).transpose(2, 0, 1)[None, ...] / 255.0

            _fgr, pha, r1o, r2o, r3o, r4o = session.run(
                ["fgr", "pha", "r1o", "r2o", "r3o", "r4o"],
                {
                    "src": src,
                    "r1i": rec[0],
                    "r2i": rec[1],
                    "r3i": rec[2],
                    "r4i": rec[3],
                    "downsample_ratio": downsample_ratio,
                },
            )
            rec = [r1o, r2o, r3o, r4o]

            alpha_small = np.clip(pha[0, 0], 0.0, 1.0)
            alpha = cv2.resize(alpha_small, (TARGET_W, TARGET_H), interpolation=cv2.INTER_LINEAR)
            # Gentle matte clean-up: crush tiny background noise while preserving soft hair edges
            alpha = np.clip((alpha - 0.04) / 0.92, 0.0, 1.0)[..., None]

            fg_polished = _studio_polish_bgr(frame_bgr).astype(np.float32) / 255.0
            comp = fg_polished * alpha + bg_white * (1.0 - alpha)
            comp_u8 = np.clip(comp * 255.0, 0, 255).astype(np.uint8)

            assert ffmpeg_proc.stdin is not None
            ffmpeg_proc.stdin.write(comp_u8.tobytes())
            frame_count += 1
            if frame_count % 150 == 0:
                print(f"[AD_STUDIO MATTE] Matted {frame_count} frames...")
    finally:
        cap.release()
        if ffmpeg_proc.stdin:
            ffmpeg_proc.stdin.close()
        stderr_out = ffmpeg_proc.stderr.read().decode("utf-8", errors="ignore") if ffmpeg_proc.stderr else ""
        ret = ffmpeg_proc.wait()
        if cfr_mp4.exists():
            cfr_mp4.unlink()
        if ret != 0:
            raise RuntimeError(f"FFmpeg matte encode failed (code {ret}): {stderr_out[-400:]}")

    print(f"[AD_STUDIO MATTE] Completed RVM Pure White Studio matting for {frame_count} frames.")
    _mux_audio(video_only, audio_wav, output_mp4)
    if video_only.exists():
        video_only.unlink()
    return output_mp4, 30.0
