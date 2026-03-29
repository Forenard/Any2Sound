"""
Audio analysis utilities used by the decoder.

Instantaneous frequency estimation via zero-crossing counting.
"""

from __future__ import annotations
import numpy as np


def measure_freq_zc(samples: np.ndarray, sample_rate: int) -> float:
    """
    Estimate the dominant frequency of *samples* by counting zero-crossings
    (positive-going only).  Returns Hz.
    """
    if len(samples) < 2:
        return 0.0
    # Detect positive-going zero crossings (sign changes from - to +)
    signs = np.sign(samples)
    crossings = np.where((signs[:-1] < 0) & (signs[1:] >= 0))[0]
    if len(crossings) < 2:
        return 0.0
    # Average period from first to last crossing
    n_cycles = len(crossings) - 1
    total_samples = crossings[-1] - crossings[0]
    if total_samples == 0:
        return 0.0
    return n_cycles * sample_rate / total_samples


def measure_freq_fft(samples: np.ndarray, sample_rate: int) -> float:
    """
    Estimate dominant frequency via peak of magnitude spectrum.
    More accurate for longer windows.
    """
    n = len(samples)
    if n == 0:
        return 0.0
    win = np.hanning(n)
    spec = np.abs(np.fft.rfft(samples * win))
    freq_bins = np.fft.rfftfreq(n, 1.0 / sample_rate)
    peak_idx = np.argmax(spec)
    return float(freq_bins[peak_idx])


def freq_to_pixel(freq: float,
                  freq_lo: float = 1500.0,
                  freq_hi: float = 2300.0) -> int:
    """Map SSTV carrier frequency back to a pixel value [0, 255]."""
    if np.isnan(freq) or np.isinf(freq):
        return 0
    v = (freq - freq_lo) / (freq_hi - freq_lo) * 255.0
    return int(np.clip(round(v), 0, 255))


def decode_scanline(samples: np.ndarray,
                    sample_rate: int,
                    width: int,
                    us_per_pixel: float,
                    freq_lo: float = 1500.0,
                    freq_hi: float = 2300.0) -> np.ndarray:
    """
    Decode a scanline via FM demodulation using instantaneous frequency.

    Uses the Hilbert-transform approach: instantaneous frequency is the
    derivative of the analytic signal's phase.  This works reliably even
    when the pixel window contains less than one full carrier cycle
    (which happens in all standard SSTV modes at 48 kHz).

    Returns a uint8 array of shape [width].
    """
    from scipy.signal import butter, sosfiltfilt, hilbert

    if len(samples) < 4:
        return np.zeros(width, dtype=np.uint8)

    # BPF around the image-tone range with a generous margin
    nyq = sample_rate / 2.0
    low  = max(0.01, (freq_lo  - 200.0) / nyq)
    high = min(0.99, (freq_hi  + 200.0) / nyq)
    sos = butter(4, [low, high], btype="band", output="sos")
    filtered = sosfiltfilt(sos, samples.astype(np.float64))

    # Instantaneous frequency (Hz) at every sample
    analytic   = hilbert(filtered)
    phase      = np.unwrap(np.angle(analytic))
    inst_freq  = np.gradient(phase) * sample_rate / (2.0 * np.pi)

    # Average inst_freq over each pixel's time window
    spp = sample_rate * us_per_pixel / 1_000_000.0
    n = len(inst_freq)
    pixels = np.zeros(width, dtype=np.uint8)
    for i in range(width):
        t0 = int(round(i * spp))
        t1 = max(t0 + 1, int(round((i + 1) * spp)))
        t0 = min(t0, n - 1)
        t1 = min(t1, n)
        window = inst_freq[t0:t1]
        freq = float(np.mean(window)) if len(window) > 0 else float(inst_freq[n - 1])
        pixels[i] = freq_to_pixel(freq, freq_lo, freq_hi)
    return pixels


def stft(samples: np.ndarray,
         fft_size: int,
         hop_size: int,
         window: str = "hann") -> np.ndarray:
    """
    Short-time Fourier transform.

    Returns complex array of shape [n_frames, fft_size // 2 + 1].
    """
    if window == "rect":
        win = np.ones(fft_size)
    else:
        win = np.hanning(fft_size)
    n_frames = max(1, (len(samples) - fft_size) // hop_size + 1)
    out = np.zeros((n_frames, fft_size // 2 + 1), dtype=complex)
    for k in range(n_frames):
        seg = samples[k * hop_size: k * hop_size + fft_size]
        if len(seg) < fft_size:
            seg = np.pad(seg, (0, fft_size - len(seg)))
        out[k] = np.fft.rfft(seg * win)
    return out


def istft(frames: np.ndarray,
          hop_size: int,
          window: str = "hann") -> np.ndarray:
    """
    Inverse STFT (overlap-add reconstruction).

    *frames*: complex array of shape [n_frames, fft_size // 2 + 1]
    Returns real 1-D float array.
    """
    n_frames, n_bins = frames.shape
    fft_size = (n_bins - 1) * 2
    if window == "rect":
        win = np.ones(fft_size)
    else:
        win = np.hanning(fft_size)
    total = (n_frames - 1) * hop_size + fft_size
    out = np.zeros(total)
    norm = np.zeros(total)
    for k in range(n_frames):
        frame = np.fft.irfft(frames[k], n=fft_size)
        start = k * hop_size
        out[start: start + fft_size]  += frame * win
        norm[start: start + fft_size] += win ** 2
    # Avoid division by zero
    norm[norm < 1e-8] = 1.0
    return out / norm
