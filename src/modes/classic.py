"""
Classic SSTV mode definitions and per-mode encode / decode.

All timing values are taken from the MMSSTV source and standard SSTV
references.  Each mode is described by a ModeSpec dataclass; the actual
encoding / decoding logic is shared and parameterised by the spec.

Supported modes (matching MMSSTV exactly):
    Robot B/W 8, 12
    Robot 24, 36, 72
    Scottie 1, 2, DX
    Martin 1, 2
    SC2-60, 120, 180
    PD50, 90, 120, 160, 180, 240, 290
    P3, P5, P7
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Tuple
import numpy as np
from PIL import Image

from ..synthesis import (
    ToneGenerator, encode_vis, pixel_to_freq,
    SYNC_FREQ, BLACK_FREQ, WHITE_FREQ, normalise,
)
from ..analysis import decode_scanline, measure_freq_zc


# ── Colour-encoding schemes ───────────────────────────────────────────────────

class ColorMode:
    """Namespace for colour-encoding constants."""
    RGB  = "rgb"     # three separate R, G, B passes (Scottie / Martin / SC2)
    GBR  = "gbr"     # Scottie variant: G, B, R order
    YCbCr_ROBOT = "robot_yuv"   # Robot: Y full-res, CbCr half-res alternating
    YCbCr_PD    = "pd_yuv"      # PD:    Y even+odd per audio line, Cb, Cr


# ── Mode specification ────────────────────────────────────────────────────────

@dataclass
class ModeSpec:
    name:         str
    vis_code:     int          # 8-bit VIS identifier
    width:        int          # pixels per line
    height:       int          # number of scan lines
    color_mode:   str          # see ColorMode constants
    us_per_pixel: float        # µs per pixel for each colour channel
    sync_ms:      float        # sync-pulse duration (ms)
    porch_ms:     float        # separator / porch duration (ms)
    porch_freq:   float = 1500.0   # porch tone frequency (Hz)
    # Robot / PD specific:
    gap_ms:       float = 0.0  # gap between Y and chroma (ms)
    gap_freq:     float = 1500.0
    # PD specific:
    pd_mode:      bool  = False  # True → use PD encoding
    # internal
    duration_s:   float = field(init=False)

    def __post_init__(self) -> None:
        self.duration_s = self._calculate_duration()

    def _calculate_duration(self) -> float:
        """Approximate total duration in seconds (for reference)."""
        scan_ms = self.us_per_pixel * self.width / 1000.0
        if self.color_mode in (ColorMode.RGB, ColorMode.GBR):
            line_ms = self.sync_ms + 3 * (self.porch_ms + scan_ms)
        elif self.color_mode == ColorMode.YCbCr_ROBOT:
            line_ms = self.sync_ms + self.porch_ms + scan_ms + \
                      self.gap_ms + scan_ms / 2
        elif self.color_mode == ColorMode.YCbCr_PD:
            # Y even + Y odd + Cb + Cr, sync+porch once per line
            line_ms = self.sync_ms + self.porch_ms + 2 * scan_ms + 2 * (scan_ms / 2)
        else:
            line_ms = self.sync_ms + scan_ms
        return line_ms * self.height / 1000.0


# ── Mode registry ─────────────────────────────────────────────────────────────

MODES: dict[str, ModeSpec] = {}

def _reg(spec: ModeSpec) -> ModeSpec:
    MODES[spec.name] = spec
    return spec


# Robot B/W  ───────────────────────────────────────────────────────────────────
_reg(ModeSpec("Robot B/W 8",  0x02, 160, 120, ColorMode.RGB,           300.0, 10.0, 0.0))
_reg(ModeSpec("Robot B/W 12", 0x06, 160, 120, ColorMode.RGB,           450.0, 10.0, 0.0))

# Robot colour  ────────────────────────────────────────────────────────────────
# Robot 24: 160×120, Y=0.275ms/px (88ms/line), RY=BY=44ms (half width)
_reg(ModeSpec("Robot 24",  0x04, 160, 120, ColorMode.YCbCr_ROBOT,
              us_per_pixel=550.0, sync_ms=9.0, porch_ms=3.0,
              gap_ms=4.5, gap_freq=1500.0))
# Robot 36 / 72: 320×240
_reg(ModeSpec("Robot 36",  0x08, 320, 240, ColorMode.YCbCr_ROBOT,
              us_per_pixel=275.0, sync_ms=9.0, porch_ms=3.0,
              gap_ms=4.5, gap_freq=1500.0))
_reg(ModeSpec("Robot 72",  0x0C, 320, 240, ColorMode.YCbCr_ROBOT,
              us_per_pixel=550.0, sync_ms=9.0, porch_ms=3.0,
              gap_ms=4.5, gap_freq=1500.0))

# Scottie  ─────────────────────────────────────────────────────────────────────
# Line structure (Scottie): [Sep][G][Sep][B][Sync][R]
# Sep = 1.5 ms @ 1500 Hz; Sync = 9 ms @ 1200 Hz
# Scottie 1: 432 µs/px  → 138.24 ms/line for 320 px
_reg(ModeSpec("Scottie 1",  0x3C, 320, 256, ColorMode.GBR,
              us_per_pixel=432.0, sync_ms=9.0, porch_ms=1.5))
# Scottie 2: 275 µs/px  → 88.0 ms/line
_reg(ModeSpec("Scottie 2",  0x38, 320, 256, ColorMode.GBR,
              us_per_pixel=275.0, sync_ms=9.0, porch_ms=1.5))
# Scottie DX: 1080 µs/px
_reg(ModeSpec("Scottie DX", 0x4C, 320, 256, ColorMode.GBR,
              us_per_pixel=1080.0, sync_ms=9.0, porch_ms=1.5))

# Martin  ──────────────────────────────────────────────────────────────────────
# Line structure (Martin): [Sync][Porch][G][Porch][B][Porch][R]
# Sep = 0.572 ms @ 1500 Hz; Sync = 4.862 ms @ 1200 Hz
# Martin 1: 457.6 µs/px → 146.432 ms for 320 px
_reg(ModeSpec("Martin 1",  0xAC, 320, 256, ColorMode.GBR,
              us_per_pixel=457.6, sync_ms=4.862, porch_ms=0.572))
# Martin 2: 228.8 µs/px → 73.216 ms for 320 px
_reg(ModeSpec("Martin 2",  0xA8, 320, 256, ColorMode.GBR,
              us_per_pixel=228.8, sync_ms=4.862, porch_ms=0.572))

# SC2  ─────────────────────────────────────────────────────────────────────────
# SC2 uses RGB in R,G,B order with 5.5225 ms sync and 0.5 ms porch
_reg(ModeSpec("SC2-180", 0x30, 320, 256, ColorMode.RGB,
              us_per_pixel=562.5, sync_ms=5.5225, porch_ms=0.5))
_reg(ModeSpec("SC2-120", 0x28, 320, 256, ColorMode.RGB,
              us_per_pixel=375.0, sync_ms=5.5225, porch_ms=0.5))
_reg(ModeSpec("SC2-60",  0x20, 320, 256, ColorMode.RGB,
              us_per_pixel=187.5, sync_ms=5.5225, porch_ms=0.5))

# PD  ──────────────────────────────────────────────────────────────────────────
# PD uses YCbCr: each audio line carries Y_even, Y_odd, Cb, Cr
# Cb/Cr are full-line (horizontal half-res is encoded in PD spec)
# Sync = 20 ms, porch = 2.08 ms
def _pd(name, vis, width, height, us):
    return ModeSpec(name, vis, width, height, ColorMode.YCbCr_PD,
                    us_per_pixel=us, sync_ms=20.0, porch_ms=2.08,
                    pd_mode=True)

_reg(_pd("PD50",  0x5D, 320,  256, 191.5))
_reg(_pd("PD90",  0x63, 320,  256, 190.0))  # same width, longer scan = higher SNR
_reg(_pd("PD120", 0x5F, 640,  496, 190.0))
_reg(_pd("PD160", 0x62, 512,  400, 190.0))
_reg(_pd("PD180", 0x60, 640,  496, 190.0))
_reg(_pd("PD240", 0x61, 640,  496, 244.0))
_reg(_pd("PD290", 0x5E, 800,  616, 220.0))

# P3 / P5 / P7  ───────────────────────────────────────────────────────────────
_reg(ModeSpec("P3", 0x71, 640, 496, ColorMode.RGB,
              us_per_pixel=208.0, sync_ms=5.5225, porch_ms=1.0))
_reg(ModeSpec("P5", 0x72, 640, 496, ColorMode.RGB,
              us_per_pixel=312.0, sync_ms=5.5225, porch_ms=1.0))
_reg(ModeSpec("P7", 0x73, 640, 496, ColorMode.RGB,
              us_per_pixel=416.0, sync_ms=5.5225, porch_ms=1.0))

# FM-HD  ───────────────────────────────────────────────────────────────────────
# Non-standard modes: SSTV FM encoding at higher resolutions.
# GBR colour order (same encoder path as Scottie). VIS codes in user-defined range.
# At 48 kHz, us_per_pixel=200 gives 10 samples/pixel (reliable Hilbert decoding).
_reg(ModeSpec("FM-QVGA", 0x74, 320, 240, ColorMode.GBR,
              us_per_pixel=200.0, sync_ms=9.0, porch_ms=1.5))
_reg(ModeSpec("FM-VGA",  0x78, 640, 480, ColorMode.GBR,
              us_per_pixel=200.0, sync_ms=9.0, porch_ms=1.5))


# ── Colour conversion helpers ─────────────────────────────────────────────────

def _rgb_to_ycbcr(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """rgb: float32 [H, W, 3] in [0,1]  →  Y, Cb, Cr each [H, W] in [0,255]."""
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    y  =  16.0 + 65.481*r + 128.553*g + 24.966*b
    cb = 128.0 - 37.797*r -  74.203*g + 112.0 *b
    cr = 128.0 + 112.0 *r -  93.786*g -  18.214*b
    return (np.clip(y,  0, 255).astype(np.float32),
            np.clip(cb, 0, 255).astype(np.float32),
            np.clip(cr, 0, 255).astype(np.float32))


def _ycbcr_to_rgb(y, cb, cr) -> np.ndarray:
    """Y, Cb, Cr each [H, W] float  →  uint8 [H, W, 3]."""
    y  = y  - 16.0
    cb = cb - 128.0
    cr = cr - 128.0
    r = 1.164*y              + 1.596*cr
    g = 1.164*y - 0.392*cb  - 0.813*cr
    b = 1.164*y + 2.017*cb
    rgb = np.stack([r, g, b], axis=-1)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def frame_samples(spec: ModeSpec, sr: int) -> int:
    """Exact number of audio samples that ClassicEncoder.encode() produces for one frame.

    Replicates the integer-rounding arithmetic used by ToneGenerator so the
    count matches the encoder bit-for-bit.
    """
    tone_s = lambda ms: max(1, int(round(sr * ms / 1000.0)))
    pxs    = lambda us: max(1, int(round(sr * us / 1e6)))

    # VIS: leader(300ms) + break(10ms) + leader(300ms) + start(30ms)
    #      + 8×data(30ms) + stop(30ms)  →  910 ms total
    vis_s = 2 * tone_s(300) + tone_s(10) + 10 * tone_s(30)

    spp   = pxs(spec.us_per_pixel)
    scan  = spp * spec.width
    sync  = tone_s(spec.sync_ms)
    porch = tone_s(spec.porch_ms)
    gap   = tone_s(spec.gap_ms)

    if spec.color_mode == ColorMode.GBR:
        # Scottie: [porch+G] [porch+B] [sync+R]  per row
        img_s = (2 * porch + sync + 3 * scan) * spec.height
    elif spec.color_mode == ColorMode.RGB:
        # Martin / SC2 / P:  [sync] [porch+R] [porch+G] [porch+B]  per row
        img_s = (sync + 3 * (porch + scan)) * spec.height
    elif spec.color_mode == ColorMode.YCbCr_ROBOT:
        # Robot: [sync][porch][Y_full][gap][chroma_half]  per row
        chroma_scan = pxs(spec.us_per_pixel * 2) * (spec.width // 2)
        img_s = (sync + porch + scan + gap + chroma_scan) * spec.height
    elif spec.color_mode == ColorMode.YCbCr_PD:
        # PD: [sync][porch][Y_even][Y_odd][Cb][Cr]  per audio line (= 2 image rows)
        img_s = (sync + porch + 4 * scan) * (spec.height // 2)
    else:
        img_s = (sync + scan) * spec.height

    return vis_s + img_s


# ── Encoder ───────────────────────────────────────────────────────────────────

class ClassicEncoder:
    """Encode a PIL Image (or numpy array) to SSTV audio using *mode*."""

    def __init__(self, mode: str | ModeSpec, sample_rate: int = 48000) -> None:
        self.spec = MODES[mode] if isinstance(mode, str) else mode
        self.sample_rate = sample_rate

    def encode(self, image: Image.Image,
               on_progress=None) -> np.ndarray:
        """
        Return float32 audio array (normalised to ±0.9).

        on_progress: optional callable(percent: float) called after each row.
        """
        spec = self.spec
        img = image.convert("RGB").resize((spec.width, spec.height), Image.LANCZOS)
        arr = np.array(img, dtype=np.float32) / 255.0   # [H, W, 3]

        gen = ToneGenerator(self.sample_rate)
        parts: list[np.ndarray] = []

        # VIS header
        parts.append(encode_vis(spec.vis_code, gen))

        if spec.color_mode in (ColorMode.RGB, ColorMode.GBR):
            parts += self._encode_rgb(arr, gen, on_progress)
        elif spec.color_mode == ColorMode.YCbCr_ROBOT:
            parts += self._encode_robot(arr, gen, on_progress)
        elif spec.color_mode == ColorMode.YCbCr_PD:
            parts += self._encode_pd(arr, gen, on_progress)

        audio = np.concatenate(parts).astype(np.float32)
        return normalise(audio)

    # -- RGB / GBR (Scottie, Martin, SC2, P-series) ---------------------------

    def _encode_rgb(self, arr: np.ndarray,
                    gen: ToneGenerator, on_progress=None) -> list[np.ndarray]:
        spec = self.spec
        ch_order = [1, 2, 0] if spec.color_mode == ColorMode.GBR else [0, 1, 2]
        parts: list[np.ndarray] = []

        for row in range(spec.height):
            if on_progress:
                on_progress((row + 1) / spec.height * 100)
            if spec.color_mode == ColorMode.GBR:
                # Scottie: [sep][G][sep][B][sync][R]
                for ch_idx, ch in enumerate(ch_order):
                    is_r = (ch_idx == 2)
                    freq = SYNC_FREQ if is_r else spec.porch_freq
                    parts.append(gen.tone(freq, spec.sync_ms if is_r else spec.porch_ms))
                    pixels = (arr[row, :, ch] * 255).astype(np.uint8)
                    parts.append(gen.scanline(pixels, spec.us_per_pixel))
            else:
                # Martin / SC2 / P: [sync][porch][R][porch][G][porch][B]
                parts.append(gen.tone(SYNC_FREQ, spec.sync_ms))
                for ch in ch_order:
                    parts.append(gen.tone(spec.porch_freq, spec.porch_ms))
                    pixels = (arr[row, :, ch] * 255).astype(np.uint8)
                    parts.append(gen.scanline(pixels, spec.us_per_pixel))
        return parts

    # -- Robot YCbCr ----------------------------------------------------------

    def _encode_robot(self, arr: np.ndarray,
                      gen: ToneGenerator, on_progress=None) -> list[np.ndarray]:
        spec = self.spec
        y, cb, cr = _rgb_to_ycbcr(arr)
        parts: list[np.ndarray] = []

        for row in range(spec.height):
            if on_progress:
                on_progress((row + 1) / spec.height * 100)
            even = (row % 2 == 0)
            # Sync + porch
            parts.append(gen.tone(SYNC_FREQ, spec.sync_ms))
            porch_freq = 1500.0 if even else 2300.0
            parts.append(gen.tone(porch_freq, spec.porch_ms))
            # Y scanline (full width)
            parts.append(gen.scanline(y[row].astype(np.uint8), spec.us_per_pixel))
            # Chroma gap + chroma (half-width → downsample to width/2 pixels)
            gap_freq = 1500.0 if even else 2300.0
            parts.append(gen.tone(gap_freq, spec.gap_ms))
            chroma = cb[row] if even else cr[row]
            # Downsample chroma to half width
            chroma_half = chroma[::2].astype(np.uint8)
            parts.append(gen.scanline(chroma_half, spec.us_per_pixel * 2))
        return parts

    # -- PD YCbCr -------------------------------------------------------------

    def _encode_pd(self, arr: np.ndarray,
                   gen: ToneGenerator, on_progress=None) -> list[np.ndarray]:
        spec = self.spec
        y, cb, cr = _rgb_to_ycbcr(arr)
        parts: list[np.ndarray] = []
        # PD processes pairs of rows: audio_line = Y_even + Y_odd + Cb + Cr
        # Cb/Cr are averaged between the two rows
        for row in range(0, spec.height, 2):
            if on_progress:
                on_progress((row + 2) / spec.height * 100)
            next_row = min(row + 1, spec.height - 1)
            parts.append(gen.tone(SYNC_FREQ, spec.sync_ms))
            parts.append(gen.tone(spec.porch_freq, spec.porch_ms))
            parts.append(gen.scanline(y[row].astype(np.uint8),       spec.us_per_pixel))
            parts.append(gen.scanline(y[next_row].astype(np.uint8),  spec.us_per_pixel))
            cb_avg = ((cb[row] + cb[next_row]) / 2).astype(np.uint8)
            cr_avg = ((cr[row] + cr[next_row]) / 2).astype(np.uint8)
            parts.append(gen.scanline(cb_avg, spec.us_per_pixel))
            parts.append(gen.scanline(cr_avg, spec.us_per_pixel))
        return parts


# ── Decoder ───────────────────────────────────────────────────────────────────

class ClassicDecoder:
    """
    Decode SSTV audio to a PIL Image.

    The decoder is intentionally lenient: it accepts any audio, even without a
    valid VIS header.  If the mode is not auto-detected, it falls back to the
    explicitly supplied mode.

    All-audio-in → always produces an image (for glitch art use).
    """

    def __init__(self, mode: str | ModeSpec | None = None,
                 sample_rate: int = 48000) -> None:
        self._forced_mode = MODES[mode] if isinstance(mode, str) else mode
        self.sample_rate = sample_rate
        self.detected_vis: int | None = None

    def decode(self, audio: np.ndarray,
               skip_vis: bool = False) -> Image.Image:
        """
        Decode *audio* (float array) to a PIL Image.

        Parameters
        ----------
        audio    : float array, mono
        skip_vis : if True, do not attempt VIS detection; use *mode* directly
        """
        sr  = self.sample_rate
        spec: ModeSpec | None = self._forced_mode

        if not skip_vis:
            from ..analysis import measure_freq_zc
            vis = self._detect_vis(audio)
            if vis is not None:
                self.detected_vis = vis
                for m in MODES.values():
                    if m.vis_code == vis:
                        spec = m
                        break

        if spec is None:
            spec = MODES["Scottie 1"]   # safe default

        # VIS structure: leader(300) + break(10) + leader(300) + start(30)
        #                + 8 bits×30 + stop(30) = 910 ms
        vis_end_ms = 300 + 10 + 300 + 30 + 8 * 30 + 30   # = 910
        vis_end = int(sr * vis_end_ms / 1000)
        data = audio[vis_end:]

        if spec.color_mode in (ColorMode.RGB, ColorMode.GBR):
            img_arr = self._decode_rgb(data, spec)
        elif spec.color_mode == ColorMode.YCbCr_ROBOT:
            img_arr = self._decode_robot(data, spec)
        elif spec.color_mode == ColorMode.YCbCr_PD:
            img_arr = self._decode_pd(data, spec)
        else:
            img_arr = self._decode_rgb(data, spec)

        return Image.fromarray(img_arr)

    def decode_video(self, audio: np.ndarray) -> list[Image.Image]:
        """Split *audio* into per-frame chunks and decode each as an image.

        All frames except (possibly) the last are padded to exactly one full
        frame length, so only the last frame can have black rows at the bottom.
        """
        import math
        sr   = self.sample_rate
        spec = self._forced_mode if self._forced_mode else MODES["Scottie 1"]
        fsamples = frame_samples(spec, sr)
        n = max(1, math.ceil(len(audio) / fsamples))
        images = []
        for i in range(n):
            chunk = audio[i * fsamples : (i + 1) * fsamples]
            if len(chunk) < fsamples:
                chunk = np.pad(chunk, (0, fsamples - len(chunk)))
            images.append(self.decode(chunk, skip_vis=False))
        return images

    # -- VIS detection --------------------------------------------------------

    def _detect_vis(self, audio: np.ndarray) -> int | None:
        """Simple VIS detector: look for 1200 Hz leader break near start."""
        sr = self.sample_rate
        # Check first 700 ms for VIS structure
        window = audio[:int(sr * 0.700)]
        bits: list[int] = []
        # VIS bits start at ~640 ms (300+10+300+30 ms leader/break/leader/start)
        t_start_ms = 640.0
        for i in range(8):
            t_ms = t_start_ms + i * 30.0
            t0 = int(sr * t_ms / 1000)
            t1 = int(sr * (t_ms + 28.0) / 1000)
            chunk = window[t0:t1]
            if len(chunk) < 4:
                return None
            freq = measure_freq_zc(chunk, sr)
            bits.append(1 if freq < 1200.0 else 0)
        vis = sum(b << i for i, b in enumerate(bits[:7]))
        return vis

    # -- RGB / GBR decode -----------------------------------------------------

    def _decode_rgb(self, data: np.ndarray, spec: ModeSpec) -> np.ndarray:
        sr = self.sample_rate
        spp           = int(round(sr * spec.us_per_pixel / 1_000_000))
        sync_samples  = int(round(sr * spec.sync_ms  / 1000))
        porch_samples = int(round(sr * spec.porch_ms / 1000))
        scan_samples  = spp * spec.width

        img = np.zeros((spec.height, spec.width, 3), dtype=np.uint8)

        gbr_order = [1, 2, 0] if spec.color_mode == ColorMode.GBR else [0, 1, 2]
        pos = 0
        for row in range(spec.height):
            if spec.color_mode == ColorMode.GBR:
                # Scottie: sep + G, sep + B, sync + R
                for ch_idx, ch in enumerate(gbr_order):
                    skip = sync_samples if (ch_idx == 2) else porch_samples
                    pos += skip
                    chunk = data[pos: pos + scan_samples]
                    if len(chunk) > 0:
                        img[row, :, ch] = decode_scanline(
                            chunk, sr, spec.width, spec.us_per_pixel)
                    pos += scan_samples
            else:
                pos += sync_samples
                for ch in gbr_order:
                    pos += porch_samples
                    chunk = data[pos: pos + scan_samples]
                    if len(chunk) > 0:
                        img[row, :, ch] = decode_scanline(
                            chunk, sr, spec.width, spec.us_per_pixel)
                    pos += scan_samples
        return img

    # -- Robot decode ---------------------------------------------------------

    def _decode_robot(self, data: np.ndarray, spec: ModeSpec) -> np.ndarray:
        sr = self.sample_rate
        spp      = int(round(sr * spec.us_per_pixel / 1_000_000))
        sync_s   = int(round(sr * spec.sync_ms  / 1000))
        porch_s  = int(round(sr * spec.porch_ms / 1000))
        scan_s   = spp * spec.width
        gap_s    = int(round(sr * spec.gap_ms   / 1000))
        chroma_s = int(round(sr * spec.us_per_pixel * 2 / 1_000_000)) * (spec.width // 2)

        y_  = np.zeros((spec.height, spec.width),  dtype=np.float32)
        cb_ = np.zeros((spec.height, spec.width),  dtype=np.float32) + 128.0
        cr_ = np.zeros((spec.height, spec.width),  dtype=np.float32) + 128.0

        pos = 0
        for row in range(spec.height):
            even = (row % 2 == 0)
            pos += sync_s + porch_s
            chunk = data[pos: pos + scan_s]
            if len(chunk) > 0:
                y_[row] = decode_scanline(chunk, sr, spec.width, spec.us_per_pixel)
            pos += scan_s + gap_s
            chroma = cb_ if even else cr_
            chunk  = data[pos: pos + chroma_s]
            if len(chunk) > 0:
                half = decode_scanline(chunk, sr, spec.width // 2,
                                       spec.us_per_pixel * 2)
                chroma[row, 0::2] = half
                chroma[row, 1::2] = half   # upsample
            pos += chroma_s

        return _ycbcr_to_rgb(y_, cb_, cr_)

    # -- PD decode ------------------------------------------------------------

    def _decode_pd(self, data: np.ndarray, spec: ModeSpec) -> np.ndarray:
        sr = self.sample_rate
        spp    = int(round(sr * spec.us_per_pixel / 1_000_000))
        sync_s = int(round(sr * spec.sync_ms  / 1000))
        porch_s= int(round(sr * spec.porch_ms / 1000))
        scan_s = spp * spec.width

        y_  = np.zeros((spec.height, spec.width), dtype=np.float32)
        cb_ = np.full ((spec.height, spec.width), 128.0, dtype=np.float32)
        cr_ = np.full ((spec.height, spec.width), 128.0, dtype=np.float32)

        pos = 0
        for audio_line in range(spec.height // 2):
            row_even = audio_line * 2
            row_odd  = row_even + 1
            pos += sync_s + porch_s
            # Y even
            chunk = data[pos: pos + scan_s]
            if len(chunk) > 0:
                y_[row_even] = decode_scanline(chunk, sr, spec.width, spec.us_per_pixel)
            pos += scan_s
            # Y odd
            chunk = data[pos: pos + scan_s]
            if len(chunk) > 0:
                y_[row_odd] = decode_scanline(chunk, sr, spec.width, spec.us_per_pixel)
            pos += scan_s
            # Cb
            chunk = data[pos: pos + scan_s]
            if len(chunk) > 0:
                cb_val = decode_scanline(chunk, sr, spec.width, spec.us_per_pixel)
                cb_[row_even] = cb_val
                cb_[row_odd]  = cb_val
            pos += scan_s
            # Cr
            chunk = data[pos: pos + scan_s]
            if len(chunk) > 0:
                cr_val = decode_scanline(chunk, sr, spec.width, spec.us_per_pixel)
                cr_[row_even] = cr_val
                cr_[row_odd]  = cr_val
            pos += scan_s

        return _ycbcr_to_rgb(y_, cb_, cr_)
