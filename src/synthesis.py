"""
Audio synthesis utilities.

Phase-continuous tone generation: each call takes the phase left off by the
previous call, so there are no discontinuities (clicks) in the output.
"""

from __future__ import annotations
import numpy as np
from typing import Tuple


# ── SSTV frequency constants ─────────────────────────────────────────────────
SYNC_FREQ   = 1200.0   # Hz  synchronisation pulse
BLACK_FREQ  = 1500.0   # Hz  darkest pixel
WHITE_FREQ  = 2300.0   # Hz  brightest pixel
VIS_ONE     = 1100.0   # Hz  VIS bit = 1
VIS_ZERO    = 1300.0   # Hz  VIS bit = 0
LEADER_FREQ = 1900.0   # Hz  leader / break tone


def pixel_to_freq(value: float,
                  freq_lo: float = BLACK_FREQ,
                  freq_hi: float = WHITE_FREQ) -> float:
    """Map a pixel value [0, 255] to an SSTV carrier frequency."""
    return freq_lo + (value / 255.0) * (freq_hi - freq_lo)


def freq_to_pixel(freq: float,
                  freq_lo: float = BLACK_FREQ,
                  freq_hi: float = WHITE_FREQ) -> int:
    """Map an SSTV carrier frequency back to a pixel value [0, 255]."""
    v = (freq - freq_lo) / (freq_hi - freq_lo) * 255.0
    return int(np.clip(round(v), 0, 255))


# ── Phase-continuous tone synthesis ──────────────────────────────────────────

class ToneGenerator:
    """
    Stateful sine-wave generator that keeps phase across calls.

    Usage::

        gen = ToneGenerator(sample_rate=48000)
        samples = gen.tone(1200.0, duration_ms=9.0)   # sync pulse
        samples = gen.tone(1900.0, duration_ms=300.0)  # leader

    The phase is always continuous between successive calls.
    """

    def __init__(self, sample_rate: int = 48000) -> None:
        self.sample_rate = sample_rate
        self._phase = 0.0          # radians, current accumulated phase

    # ------------------------------------------------------------------
    def tone(self, freq: float, duration_ms: float) -> np.ndarray:
        """Return *duration_ms* milliseconds of a sine wave at *freq* Hz."""
        n = max(1, int(round(self.sample_rate * duration_ms / 1000.0)))
        t = np.arange(n, dtype=np.float64) / self.sample_rate
        samples = np.sin(2.0 * np.pi * freq * t + self._phase)
        # Advance phase; keep in [0, 2π) for numerical stability
        self._phase = (self._phase + 2.0 * np.pi * freq * n / self.sample_rate) % (2.0 * np.pi)
        return samples

    def scanline(self,
                 pixels: np.ndarray,
                 us_per_pixel: float,
                 freq_lo: float = BLACK_FREQ,
                 freq_hi: float = WHITE_FREQ) -> np.ndarray:
        """
        Encode a 1-D array of pixel values [0..255] as an FM scanline.

        Each pixel is one constant-frequency tone lasting *us_per_pixel*
        microseconds; phase is continuous across pixels.

        Parameters
        ----------
        pixels       : 1-D uint8 array, shape [W]
        us_per_pixel : microseconds per pixel
        """
        ms_per_pixel = us_per_pixel / 1000.0
        parts = []
        for px in pixels:
            freq = pixel_to_freq(float(px), freq_lo, freq_hi)
            parts.append(self.tone(freq, ms_per_pixel))
        return np.concatenate(parts)

    def reset_phase(self) -> None:
        self._phase = 0.0


# ── VIS signal ────────────────────────────────────────────────────────────────

def encode_vis(vis_code: int, gen: ToneGenerator) -> np.ndarray:
    """
    Generate the 8-bit VIS header for *vis_code*.

    Structure (from SSTV standard):
        1900 Hz  300 ms   leader
        1200 Hz   10 ms   break
        1900 Hz  300 ms   leader
        1200 Hz   30 ms   start bit
        d0..d7   30 ms each  (1100 Hz = 1, 1300 Hz = 0)
        1200 Hz   30 ms   stop bit
    """
    parts: list[np.ndarray] = []
    parts.append(gen.tone(LEADER_FREQ, 300.0))
    parts.append(gen.tone(SYNC_FREQ,   10.0))
    parts.append(gen.tone(LEADER_FREQ, 300.0))
    parts.append(gen.tone(SYNC_FREQ,   30.0))   # start bit

    parity = 0
    for bit_idx in range(7):
        bit = (vis_code >> bit_idx) & 1
        parity ^= bit
        freq = VIS_ONE if bit else VIS_ZERO
        parts.append(gen.tone(freq, 30.0))

    # bit 7 = even-parity bit
    freq = VIS_ONE if parity else VIS_ZERO
    parts.append(gen.tone(freq, 30.0))
    parts.append(gen.tone(SYNC_FREQ, 30.0))     # stop bit
    return np.concatenate(parts)


def decode_vis(samples: np.ndarray, sample_rate: int = 48000) -> int | None:
    """
    Detect and decode an 8-bit VIS code from the start of *samples*.

    Returns the decoded integer, or None if no valid VIS was found.
    Uses instantaneous frequency estimation via zero-crossing counting.
    """
    # We look for the break tone (1200 Hz, ~10 ms) inside the two 300 ms
    # leaders.  Simple approach: scan for a ~1200 Hz segment preceded and
    # followed by ~1900 Hz segments, then read 9×30 ms tone bursts.
    from .analysis import measure_freq_zc

    # Expected positions (samples):
    leader_ms   = 300
    break_ms    = 10
    leader2_ms  = 300
    start_ms    = 30
    bit_ms      = 30
    stop_ms     = 30
    total_header_ms = leader_ms + break_ms + leader2_ms + start_ms + 9 * bit_ms

    n_header = int(sample_rate * total_header_ms / 1000)
    if len(samples) < n_header:
        return None

    # Bit window positions (ms from start of first leader)
    bit_start_ms = leader_ms + break_ms + leader2_ms + start_ms
    vis_code = 0
    parity = 0
    for i in range(8):
        t_ms  = bit_start_ms + i * bit_ms
        t0    = int(sample_rate * t_ms / 1000)
        t1    = int(sample_rate * (t_ms + bit_ms) / 1000)
        chunk = samples[t0:t1]
        freq  = measure_freq_zc(chunk, sample_rate)
        bit   = 1 if freq < 1200.0 else 0   # 1100 Hz → 1, 1300 Hz → 0
        if i < 7:
            vis_code |= (bit << i)
            parity   ^= bit
        else:
            # parity bit
            if bit != parity:
                return None   # parity error
    return vis_code


# ── Utility: mix / normalise ──────────────────────────────────────────────────

def normalise(samples: np.ndarray, peak: float = 0.9) -> np.ndarray:
    """Scale *samples* so the absolute peak equals *peak*."""
    m = np.max(np.abs(samples))
    if m > 0:
        return samples * (peak / m)
    return samples


def mix(a: np.ndarray, b: np.ndarray, gain_a: float = 0.5, gain_b: float = 0.5) -> np.ndarray:
    """Mix two equal-length float arrays."""
    length = max(len(a), len(b))
    out = np.zeros(length)
    out[:len(a)] += a * gain_a
    out[:len(b)] += b * gain_b
    return out
