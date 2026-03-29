#!/usr/bin/env python3
"""
any2sound / sound2any  :  image/video ↔ audio converter
========================================================

Usage examples
──────────────
  # Encode image to SSTV (Scottie 1)
  python cli.py encode --mode "Scottie 1" input.png output.wav

  # Encode image to HD spectrogram (YUV polar)
  python cli.py encode --mode HD-1080p-yuv input.png output.wav

  # Decode audio to image (auto-detect mode)
  python cli.py decode input.wav output.png

  # Decode ANY audio as a spectrogram image (music → image)
  python cli.py decode --mode HD-1080p-yuv music.wav output.png

  # Encode video to HD audio
  python cli.py encode --mode HD-720p-yuv input.mp4 output.wav

  # Decode audio to video frames
  python cli.py decode --mode HD-720p-yuv --video input.wav output_dir/

  # List all available modes
  python cli.py modes

"""

from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path


# ── Lazy imports (so --help is fast) ─────────────────────────────────────────

def _import_all():
    import numpy as np
    import soundfile as sf
    from PIL import Image
    return np, sf, Image


# ── Encode ────────────────────────────────────────────────────────────────────

def cmd_encode(args):
    np, sf, Image = _import_all()

    from src.modes.classic import MODES, ClassicEncoder
    from src.modes.hd      import HD_MODES, HDEncoder

    mode_name   = args.mode
    input_path  = Path(args.input)
    output_path = Path(args.output)
    sample_rate = args.sample_rate

    # -- Select encoder
    if mode_name in MODES:
        print(f"[encode] Classic SSTV mode: {mode_name}")
        enc = ClassicEncoder(mode_name, sample_rate=sample_rate)
        img = Image.open(input_path)
        audio = enc.encode(img)

    elif mode_name in HD_MODES:
        print(f"[encode] HD spectrogram mode: {mode_name}")
        enc = HDEncoder(mode_name)
        spec = enc.spec

        # Video input?
        if input_path.suffix.lower() in (".mp4", ".avi", ".mkv", ".mov", ".webm"):
            import av
            print(f"  Reading video: {input_path}")
            frames = _read_video_frames(input_path)
            print(f"  {len(frames)} frames, encoding...")
            from tqdm import tqdm
            audio_parts = [enc.encode_image(f) for f in tqdm(frames)]
            audio = np.concatenate(audio_parts).astype(np.float32)
        else:
            img = Image.open(input_path)
            print(f"  Encoding image ({spec.width}×{spec.height}) …")
            audio = enc.encode_image(img)
    else:
        print(f"ERROR: Unknown mode '{mode_name}'")
        print("Run:  python cli.py modes")
        sys.exit(1)

    # -- Write audio
    print(f"[encode] Writing {len(audio)/sample_rate:.1f} s → {output_path}")
    sf.write(str(output_path), audio, sample_rate, subtype="FLOAT")
    print("Done.")


# ── Decode ────────────────────────────────────────────────────────────────────

def cmd_decode(args):
    np, sf, Image = _import_all()

    from src.modes.classic import MODES, ClassicDecoder
    from src.modes.hd      import HD_MODES, HDDecoder

    mode_name   = args.mode
    input_path  = Path(args.input)
    output_path = Path(args.output)

    # Read audio
    print(f"[decode] Reading audio: {input_path}")
    audio, sample_rate = sf.read(str(input_path), dtype="float32", always_2d=False)
    if audio.ndim == 2:
        audio = audio.mean(axis=1)   # stereo → mono
    print(f"  {len(audio)/sample_rate:.1f} s @ {sample_rate} Hz")

    # -- Auto-detect or use specified mode
    if mode_name is None:
        # Try VIS auto-detect → classic
        from src.modes.classic import ClassicDecoder
        dec = ClassicDecoder(sample_rate=sample_rate)
        img = dec.decode(audio)
        print(f"  Auto-detected VIS: {dec.detected_vis}")
        _save_image(img, output_path)

    elif mode_name in MODES:
        print(f"  Classic SSTV mode: {mode_name}")
        dec = ClassicDecoder(mode=mode_name, sample_rate=sample_rate)
        img = dec.decode(audio, skip_vis=True)
        _save_image(img, output_path)

    elif mode_name in HD_MODES:
        print(f"  HD spectrogram mode: {mode_name}")
        dec = HDDecoder(mode_name)
        if args.video:
            output_path.mkdir(parents=True, exist_ok=True)
            images = dec.decode_video(audio)
            print(f"  Decoded {len(images)} frames → {output_path}/")
            from tqdm import tqdm
            for i, img in enumerate(tqdm(images)):
                img.save(output_path / f"frame_{i:05d}.png")
        else:
            img = dec.decode_image(audio)
            _save_image(img, output_path)
    else:
        print(f"ERROR: Unknown mode '{mode_name}'")
        sys.exit(1)

    print("Done.")


# ── List modes ────────────────────────────────────────────────────────────────

def cmd_modes(_args):
    from src.modes.classic import MODES
    from src.modes.hd      import HD_MODES

    print("=" * 60)
    print("Classic SSTV modes (MMSSTV compatible)")
    print("=" * 60)
    print(f"  {'Name':<20} {'VIS':>5}  {'W':>5}  {'H':>5}  {'Duration':>10}")
    print(f"  {'-'*20} {'---':>5}  {'---':>5}  {'---':>5}  {'--------':>10}")
    for name, spec in MODES.items():
        print(f"  {name:<20} {spec.vis_code:#04x}  {spec.width:>5}  "
              f"{spec.height:>5}  {spec.duration_s:>8.1f} s")

    print()
    print("=" * 60)
    print("HD Spectrogram modes (new)")
    print("=" * 60)
    print(f"  {'Name':<20} {'W':>5}  {'H':>5}  {'Scheme':<12} "
          f"{'FFT':>6}  {'Duration':>10}")
    print(f"  {'-'*20} {'---':>5}  {'---':>5}  {'-'*12} {'---':>6}  {'--------':>10}")
    for name, spec in HD_MODES.items():
        print(f"  {name:<20} {spec.width:>5}  {spec.height:>5}  "
              f"{spec.color_scheme:<12} {spec.fft_size:>6}  "
              f"{spec.duration_s:>8.1f} s")

    print()
    print("Colour schemes:")
    print("  yuv_polar  : amplitude=luma, phase=hue  (glitch: pitch-shift = hue rotation)")
    print("  rgb_bands  : R | G | B in separate freq bands (glitch: pitch-shift = channel swap)")
    print("  yuv_full   : Y + U+jV in two bands (better colour fidelity)")
    print("  raw_rgb    : direct Re/Im packing (most direct pixel manipulation)")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _save_image(img, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path))
    print(f"  Saved image → {path}  ({img.width}×{img.height})")


def _read_video_frames(path: Path) -> list:
    import av
    from PIL import Image as PILImage
    frames = []
    with av.open(str(path)) as container:
        for frame in container.decode(video=0):
            frames.append(frame.to_image())
    return frames


# ── Entry point ───────────────────────────────────────────────────────────────

def _all_mode_names() -> list[str]:
    from src.modes.classic import MODES
    from src.modes.hd      import HD_MODES
    return list(MODES.keys()) + list(HD_MODES.keys())


def _mode_help() -> str:
    from src.modes.classic import MODES
    from src.modes.hd      import HD_MODES
    classic = "  Classic : " + ", ".join(f'"{n}"' for n in MODES)
    hd      = "  HD      : " + ", ".join(HD_MODES)
    return "\navailable --mode values:\n" + classic + "\n" + hd + "\n"


def main():
    # Build mode list for choices (done once at startup)
    all_modes = _all_mode_names()
    mode_help  = _mode_help()

    parser = argparse.ArgumentParser(
        prog="any2sound",
        description="Image / Video <-> Audio converter (SSTV & HD spectrogram)",
        epilog=mode_help,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # -- encode
    p_enc = sub.add_parser("encode", help="Convert image/video to audio",
                           epilog=mode_help,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    p_enc.add_argument("input",  help="Input image or video file")
    p_enc.add_argument("output", help="Output audio file (.wav)")
    p_enc.add_argument("--mode", default="Scottie 1", choices=all_modes,
                       metavar="MODE",
                       help="SSTV or HD mode name (default: 'Scottie 1'). "
                            "See epilog for full list.")
    p_enc.add_argument("--sample-rate", type=int, default=48000,
                       dest="sample_rate")

    # -- decode
    p_dec = sub.add_parser("decode", help="Convert audio to image/video",
                           epilog=mode_help,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    p_dec.add_argument("input",  help="Input audio file")
    p_dec.add_argument("output", help="Output image file or directory (for --video)")
    p_dec.add_argument("--mode", default=None, choices=all_modes,
                       metavar="MODE",
                       help="Force a specific mode (default: auto-detect VIS). "
                            "See epilog for full list.")
    p_dec.add_argument("--video", action="store_true",
                       help="Decode multiple frames to a directory")

    # -- modes
    sub.add_parser("modes", help="List all available modes with details")

    args = parser.parse_args()

    if args.command == "encode":
        cmd_encode(args)
    elif args.command == "decode":
        cmd_decode(args)
    elif args.command == "modes":
        cmd_modes(args)


if __name__ == "__main__":
    main()
