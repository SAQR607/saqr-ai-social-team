"""Audio for cloud video production: procedural stems + final mix (GitHub Actions only).

    python scripts/audio.py stems --job out/job.json --out-dir out/audio
    python scripts/audio.py mix --video picture.mp4 --stems out/audio \
        [--vo voiceover/CNT-x.wav] --duration 50 --out delivery/CNT-x.mp4

stems: music.wav + sfx.wav from the job (numpy only - no samples, no AI voice, ever).
       The job's `sfx` field drives the effects; `voiceover_cues` are carried to the
       delivery package so the owner records the VO against scene timing.
mix:   sums stems (+ the owner's recorded VO when present) and normalises to
       -20 LUFS / -1.8 dBTP with a linear 2-pass loudnorm, picture stream-copied.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 48000
MUSIC_PEAK = 0.06   # -24 dBFS: headroom so the owner's voice-over always sits on top
SFX_PEAK = 0.25
TARGET_I, TARGET_TP, TARGET_LRA = -20.0, -1.8, 11.0
BEAT_S = 60.0 / 90.0  # 90 bpm pulse


def _to_stereo_int16(mono: np.ndarray, peak: float) -> bytes:
    m = np.asarray(mono, dtype=np.float64)
    top = float(np.abs(m).max()) or 1.0
    m = m * (peak / top)
    pcm = np.clip(np.round(m * 32767.0), -32768, 32767).astype("<i2")
    return np.repeat(pcm, 2).astype("<i2").tobytes()  # mono -> stereo


def _write_wav(path: Path, mono: np.ndarray, peak: float) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(_to_stereo_int16(mono, peak))


def _fade(m: np.ndarray, seconds: float = 1.5) -> np.ndarray:
    n = len(m)
    k = min(int(seconds * SR), n // 2)
    if k:
        ramp = np.linspace(0, 1, k)
        m[:k] *= ramp
        m[-k:] *= ramp[::-1]
    return m


def music_bed(duration: float) -> np.ndarray:
    """Soft chord pad + 90 bpm sub pulse. Deliberately sparse: it must survive a voice-over."""
    n = int(duration * SR)
    t = np.arange(n) / SR
    m = np.zeros(n)
    for f, lfo in ((110.0, 0.13), (164.81, 0.11), (220.0, 0.17), (329.63, 0.09)):
        m += np.sin(2 * np.pi * f * t) * (0.6 + 0.4 * np.sin(2 * np.pi * lfo * t + f))
    m /= 4.0
    pulse = int(0.12 * SR)
    tt = np.arange(pulse) / SR
    kick = 0.5 * np.sin(2 * np.pi * 55.0 * tt) * np.exp(-tt * 28.0)
    for k in range(int(duration / BEAT_S) + 1):
        s = int(k * BEAT_S * SR)
        if s + pulse < n:
            m[s:s + pulse] += kick
    return _fade(m, 2.0)


def _smooth(x: np.ndarray, width: int = 16) -> np.ndarray:
    return np.convolve(x, np.ones(width) / width, mode="same")


def _place(dest: np.ndarray, start: int, seg: np.ndarray) -> None:
    if start >= len(dest):
        return
    end = min(start + len(seg), len(dest))
    dest[start:end] += seg[: end - start]


def scene_sfx(scenes: list[dict], duration: float) -> np.ndarray:
    """One effect per scene from the job's `sfx` field - never invents cues."""
    n = int(duration * SR)
    out = np.zeros(n)
    rng = np.random.default_rng(7)
    for sc in scenes:
        t0, t1, kind = float(sc["start_s"]), float(sc["end_s"]), str(sc.get("sfx", "none"))
        L = min(t1 - t0, duration)
        if kind == "none" or L <= 0:
            continue
        if kind == "whoosh":  # swell into the scene cut
            w = int(min(0.7, L) * SR)
            seg = _smooth(rng.standard_normal(w)) * (np.linspace(0, 1, w) ** 2) * 0.6
            _place(out, int(t1 * SR) - w, seg)
        elif kind == "whoosh-reverse":
            w = int(min(0.7, L) * SR)
            seg = _smooth(rng.standard_normal(w)) * (np.linspace(1, 0, w) ** 2) * 0.6
            _place(out, int(t0 * SR), seg)
        elif kind == "riser":
            w = int(min(1.5, L) * SR)
            tt = np.arange(w) / SR
            ramp = (np.linspace(0, 1, w) ** 2)
            chirp = np.sin(2 * np.pi * (200 * tt + 500 * tt * tt)) * 0.5
            _place(out, int(t1 * SR) - w, (chirp + _smooth(rng.standard_normal(w)) * 0.5) * ramp)
        elif kind == "pop":
            w = int(0.06 * SR)
            tt = np.arange(w) / SR
            _place(out, int(t0 * SR), np.sin(2 * np.pi * 660 * tt) * np.exp(-tt * 60))
        elif kind == "tick":
            w = int(0.03 * SR)
            tt = np.arange(w) / SR
            _place(out, int(t0 * SR), np.sin(2 * np.pi * 2400 * tt) * np.exp(-tt * 160))
        # unknown names are silently ignored: a typo must never fail a render
    return out


def build_stems(job: dict, out_dir: Path) -> tuple[Path, Path]:
    duration = float(job["duration_s"])
    out_dir.mkdir(parents=True, exist_ok=True)
    music, sfx = out_dir / "music.wav", out_dir / "sfx.wav"
    _write_wav(music, music_bed(duration), MUSIC_PEAK)
    _write_wav(sfx, scene_sfx(job.get("scenes") or [], duration), SFX_PEAK)
    return music, sfx


# --------------------------------------------------------------------------- #
# mix (ffmpeg - the loudnorm part needs a real encoder, run in CI)
# --------------------------------------------------------------------------- #
def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=True)


def _loudnorm_measure(src: Path) -> dict:
    p = _run(["ffmpeg", "-hide_banner", "-i", str(src), "-af",
               f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
               "-f", "null", "-"])
    blob = p.stderr[p.stderr.rindex("{"): p.stderr.rindex("}") + 1]
    return json.loads(blob)


def mix_video(video: Path, stems: Path, duration: float, out: Path,
              vo: Path | None = None) -> Path:
    """Sum stems (+ optional owner VO) under the picture; picture is stream-copied."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not on PATH")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="saqr_mix_"))
    inputs, filters = ["-i", str(stems / "music.wav"), "-i", str(stems / "sfx.wav")], ["[0:a]", "[1:a]"]
    if vo and vo.exists():
        inputs += ["-i", str(vo)]
        filters.append("[2:a]")
    summed = tmp / "sum.wav"
    _run(["ffmpeg", "-hide_banner", "-y", *inputs,
          "-filter_complex", "".join(filters) + f"amix=inputs={len(filters)}:normalize=0,"
          f"apad=whole_dur={duration},atrim=end={duration}[a]",
          "-map", "[a]", str(summed)])
    m = _loudnorm_measure(summed)
    norm = tmp / "norm.wav"
    ln = (f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
          f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
          f"offset={m['target_offset']}:linear=true")
    _run(["ffmpeg", "-hide_banner", "-y", "-i", str(summed), "-af",
          f"{ln},apad=whole_dur={duration},atrim=end={duration}", str(norm)])
    _run(["ffmpeg", "-hide_banner", "-y", "-i", str(video), "-i", str(norm),
          "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
          "-shortest", str(out)])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stems")
    s.add_argument("--job", required=True)
    s.add_argument("--out-dir", required=True)
    m = sub.add_parser("mix")
    m.add_argument("--video", required=True)
    m.add_argument("--stems", required=True)
    m.add_argument("--vo")
    m.add_argument("--duration", type=float, required=True)
    m.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "stems":
        job = json.loads(Path(a.job).read_text(encoding="utf-8"))
        music, sfx = build_stems(job, Path(a.out_dir))
        print(f"stems ok: {music.name} + {sfx.name} for {job['duration_s']}s")
    else:
        mix_video(Path(a.video), Path(a.stems), a.duration, Path(a.out),
                  Path(a.vo) if a.vo else None)
        print(f"mixed: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
