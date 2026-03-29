"""
HD Spectrogram mode  —  modern, glitch-friendly image/video ↔ audio codec.

Each image row is encoded as one audio *frame* of FFT_SIZE samples.
The image uses the positive frequency bins of an rfft.

With hop_size = fft_size (no overlap), rows are completely independent:
a time-domain cut/paste in the audio = a row cut/paste in the image.

Colour encoding schemes
───────────────────────
  yuv_polar    Amplitude=luma, phase=hue. Pitch-shift = hue rotation.
  rgb_bands    R | G | B in three consecutive frequency bands.
  yuv_full     Y low-band, U+jV high-band. Better colour fidelity.
  raw_rgb      Direct real/imag packing of R, G, B.
  hsv_polar    yuv_polar + saturation stored in a second band.
  dct_rows     DCT of YCbCr spatial frequencies in two bands.
  phase_only   Amplitude=1, RGB encoded as phase in three bands.
  wavelet      Haar DWT of YCbCr. Scale-shift glitch.
  interleaved  Two image rows per FFT frame (half duration).
"""

from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from PIL import Image


# ── Colour scheme constants ───────────────────────────────────────────────────

class ColorScheme:
    RGB_BANDS    = "rgb_bands"
    YUV_POLAR    = "yuv_polar"
    YUV_FULL     = "yuv_full"
    RAW_RGB      = "raw_rgb"
    HSV_POLAR    = "hsv_polar"
    DCT_ROWS     = "dct_rows"
    PHASE_ONLY   = "phase_only"
    WAVELET      = "wavelet"
    INTERLEAVED  = "interleaved"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def _norm01(x: np.ndarray) -> np.ndarray:
    m = np.max(np.abs(x))
    if m < 1e-9:
        return np.zeros_like(x, dtype=np.float32)
    return (x / m).astype(np.float32)


def _yuv_to_rgb(y, u, v) -> np.ndarray:
    r = np.clip(y + 1.13983 * v,               0, 1)
    g = np.clip(y - 0.39465 * u - 0.58060 * v, 0, 1)
    b = np.clip(y + 2.03211 * u,               0, 1)
    return np.stack([r, g, b], axis=-1).astype(np.float32)


def _haar_encode(x: np.ndarray) -> np.ndarray:
    """Single-level Haar DWT. Returns [approx | detail] of length next_pow2(len(x))."""
    W  = len(x)
    p2 = _next_pow2(max(W, 2))
    a  = np.zeros(p2, dtype=np.float64)
    a[:W] = x
    half  = p2 // 2
    even, odd = a[0::2], a[1::2]
    approx = (even + odd) / np.sqrt(2)
    detail = (even - odd) / np.sqrt(2)
    return np.concatenate([approx, detail])    # length p2


def _haar_decode(coeffs: np.ndarray, W: int) -> np.ndarray:
    """Inverse single-level Haar DWT. Returns array of length W (truncated from p2)."""
    p2   = len(coeffs)
    half = p2 // 2
    approx = coeffs[:half]
    detail = coeffs[half:]
    out    = np.empty(p2, dtype=np.float64)
    out[0::2] = (approx + detail) / np.sqrt(2)
    out[1::2] = (approx - detail) / np.sqrt(2)
    return out[:W].astype(np.float32)


# ── Mode parameters ───────────────────────────────────────────────────────────

@dataclass
class HDModeSpec:
    name:            str    = "HD-1080p"
    width:           int    = 1920
    height:          int    = 1080
    fft_size:        int    = 4096
    sample_rate:     int    = 48000
    hop_size:        int    = -1
    window:          str    = "rect"
    color_scheme:    str    = ColorScheme.YUV_POLAR
    amplitude_scale: float  = 1.0
    algorithm:       str    = ""     # for UI grouping
    resolution:      str    = ""     # for UI grouping

    def __post_init__(self) -> None:
        if not self.algorithm:
            self.algorithm = self.color_scheme
        if self.hop_size < 0:
            self.hop_size = self.fft_size
        needed = self._bins_needed()
        nyq    = self.fft_size // 2
        if needed > nyq:
            raise ValueError(
                f"fft_size={self.fft_size} too small for {self.name}: "
                f"need {needed} bins, have {nyq}"
            )

    def _bins_needed(self) -> int:
        W  = self.width
        cs = self.color_scheme
        if cs in (ColorScheme.RGB_BANDS, ColorScheme.PHASE_ONLY):
            return W * 3 + 1
        if cs in (ColorScheme.YUV_FULL, ColorScheme.HSV_POLAR,
                  ColorScheme.DCT_ROWS, ColorScheme.INTERLEAVED):
            return W * 2 + 1
        if cs == ColorScheme.WAVELET:
            return _next_pow2(W) * 2 + 1
        return W + 1    # YUV_POLAR, RAW_RGB

    @property
    def duration_s(self) -> float:
        frames = self.height // 2 if self.color_scheme == ColorScheme.INTERLEAVED else self.height
        return frames * self.hop_size / self.sample_rate

    @property
    def frame_ms(self) -> float:
        return self.fft_size / self.sample_rate * 1000.0


# ── Preset registry ───────────────────────────────────────────────────────────

HD_MODES: dict[str, HDModeSpec] = {}

def _hd(spec: HDModeSpec) -> HDModeSpec:
    HD_MODES[spec.name] = spec
    return spec


# Resolution definitions
RESOLUTIONS: dict[str, tuple[int, int]] = {
    "1080p": (1920, 1080),
    "720p":  (1280,  720),
    "480p":  ( 854,  480),
    "mini":  ( 512,  256),
}

# Algorithm → (ColorScheme constant, sample_rate)
_ALGO_SCHEMES: dict[str, tuple[str, int]] = {
    "yuv_polar":   (ColorScheme.YUV_POLAR,   48000),
    "rgb_bands":   (ColorScheme.RGB_BANDS,   48000),
    "yuv_full":    (ColorScheme.YUV_FULL,    48000),
    "raw_rgb":     (ColorScheme.RAW_RGB,     48000),
    "hsv_polar":   (ColorScheme.HSV_POLAR,   48000),
    "dct_rows":    (ColorScheme.DCT_ROWS,    48000),
    "phase_only":  (ColorScheme.PHASE_ONLY,  48000),
    "wavelet":     (ColorScheme.WAVELET,     48000),
    "interleaved": (ColorScheme.INTERLEAVED, 48000),
}


def _make_preset(algo: str, scheme: str, res: str, W: int, H: int, sr: int = 48000) -> HDModeSpec:
    # Compute minimum fft_size
    if scheme in (ColorScheme.RGB_BANDS, ColorScheme.PHASE_ONLY):
        bins = W * 3 + 1
    elif scheme in (ColorScheme.YUV_FULL, ColorScheme.HSV_POLAR,
                    ColorScheme.DCT_ROWS, ColorScheme.INTERLEAVED):
        bins = W * 2 + 1
    elif scheme == ColorScheme.WAVELET:
        bins = _next_pow2(W) * 2 + 1
    else:
        bins = W + 1
    fft_size = _next_pow2(2 * bins)
    height   = H // 2 * 2  # ensure even (matters for interleaved)
    return HDModeSpec(
        name          = f"{algo}-{res}",
        width         = W,
        height        = height,
        fft_size      = fft_size,
        sample_rate   = sr,
        color_scheme  = scheme,
        algorithm     = algo,
        resolution    = res,
    )


# Generate all presets
for _algo, (_scheme, _sr) in _ALGO_SCHEMES.items():
    for _res, (_W, _H) in RESOLUTIONS.items():
        _hd(_make_preset(_algo, _scheme, _res, _W, _H, _sr))

# Special preset kept for backward compatibility / music visualisation
_hd(HDModeSpec("MusicVision", 512, 256, fft_size=2048, sample_rate=44100,
               color_scheme=ColorScheme.YUV_POLAR,
               algorithm="yuv_polar", resolution="mini"))


# ── Encoder ───────────────────────────────────────────────────────────────────

class HDEncoder:
    def __init__(self, mode: str | HDModeSpec = "yuv_polar-1080p") -> None:
        self.spec = HD_MODES[mode] if isinstance(mode, str) else mode

    def encode_image(self, image: Image.Image, on_progress=None) -> np.ndarray:
        spec = self.spec
        img  = image.convert("RGB").resize((spec.width, spec.height), Image.LANCZOS)
        arr  = np.array(img, dtype=np.float32) / 255.0   # [H, W, 3]
        win  = self._window(spec.fft_size, spec.window)
        frames: list[np.ndarray] = []

        if spec.color_scheme == ColorScheme.INTERLEAVED:
            n_frames = spec.height // 2
            for fi in range(n_frames):
                if on_progress:
                    on_progress((fi + 1) / n_frames * 100)
                row_a = arr[fi * 2]
                row_b = arr[fi * 2 + 1]
                S = self._two_rows_to_spectrum(row_a, row_b, spec)
                frames.append(self._make_frame(S, spec, win))
        else:
            for row in range(spec.height):
                if on_progress:
                    on_progress((row + 1) / spec.height * 100)
                S = self._row_to_spectrum(arr[row], spec)
                frames.append(self._make_frame(S, spec, win))

        audio = np.concatenate(frames).astype(np.float32)
        m = np.max(np.abs(audio))
        if m > 0:
            audio *= 0.9 / m
        return audio

    def encode_video(self, frames: list[Image.Image]) -> np.ndarray:
        chunks = [self.encode_image(f) for f in frames]
        return np.concatenate(chunks).astype(np.float32)

    def _make_frame(self, S: np.ndarray, spec: HDModeSpec,
                    win: np.ndarray) -> np.ndarray:
        frame = np.fft.irfft(S, n=spec.fft_size) * win
        m = np.max(np.abs(frame))
        if m > 0:
            frame *= spec.amplitude_scale / m
        return frame[:spec.hop_size]

    # -- Row → spectrum -------------------------------------------------------

    def _row_to_spectrum(self, row: np.ndarray, spec: HDModeSpec) -> np.ndarray:
        W   = spec.width
        N2  = spec.fft_size // 2 + 1
        S   = np.zeros(N2, dtype=complex)
        cs  = spec.color_scheme
        r, g, b = row[:, 0], row[:, 1], row[:, 2]

        if cs == ColorScheme.RGB_BANDS:
            S[1:W+1]     = r
            S[W+1:2*W+1] = g
            S[2*W+1:3*W+1] = b

        elif cs == ColorScheme.YUV_POLAR:
            y = 0.299*r + 0.587*g + 0.114*b
            u = -0.14713*r - 0.28886*g + 0.436*b
            v =  0.615 *r - 0.51499*g - 0.10001*b
            S[1:W+1] = y * np.exp(1j * np.arctan2(v, u))

        elif cs == ColorScheme.YUV_FULL:
            y  =  0.299*r + 0.587*g + 0.114*b
            u  = (-0.14713*r - 0.28886*g + 0.436*b  + 0.436) / 0.872
            v  = ( 0.615 *r - 0.51499*g - 0.10001*b + 0.615) / 1.23
            S[1:W+1]     = y.astype(complex)
            S[W+1:2*W+1] = u + 1j*v

        elif cs == ColorScheme.RAW_RGB:
            S[1:W+1] = (r - 0.5) + 1j*(g - 0.5)
            W2 = min(W, N2 - W - 2)
            if W2 > 0:
                S[W+1:W+1+W2] = (b[:W2] - 0.5).astype(complex)

        elif cs == ColorScheme.HSV_POLAR:
            y = 0.299*r + 0.587*g + 0.114*b
            u = -0.14713*r - 0.28886*g + 0.436*b
            v =  0.615 *r - 0.51499*g - 0.10001*b
            hue = np.arctan2(v, u)
            sat = np.sqrt(u**2 + v**2)   # max ~0.632
            S[1:W+1]     = y * np.exp(1j * hue)
            S[W+1:2*W+1] = sat.astype(complex)

        elif cs == ColorScheme.DCT_ROWS:
            from scipy.fft import dct as _dct
            y  =  0.299*r + 0.587*g + 0.114*b
            cb = (-0.14713*r - 0.28886*g + 0.436*b  + 0.436) / 0.872
            cr = ( 0.615 *r - 0.51499*g - 0.10001*b + 0.615) / 1.23
            dy  = _dct(y.astype(np.float64),  type=2, norm='ortho')
            dcb = _dct(cb.astype(np.float64), type=2, norm='ortho')
            dcr = _dct(cr.astype(np.float64), type=2, norm='ortho')
            S[1:W+1]     = dy  + 1j*dcb
            S[W+1:2*W+1] = dcr.astype(complex)

        elif cs == ColorScheme.PHASE_ONLY:
            S[1:W+1]       = np.exp(1j * ((r - 0.5) * 2 * np.pi))
            S[W+1:2*W+1]   = np.exp(1j * ((g - 0.5) * 2 * np.pi))
            S[2*W+1:3*W+1] = np.exp(1j * ((b - 0.5) * 2 * np.pi))

        elif cs == ColorScheme.WAVELET:
            p2 = _next_pow2(W)
            y  =  0.299*r + 0.587*g + 0.114*b
            cb = (-0.14713*r - 0.28886*g + 0.436*b  + 0.436) / 0.872
            cr = ( 0.615 *r - 0.51499*g - 0.10001*b + 0.615) / 1.23
            hy  = _haar_encode(y.astype(np.float64))
            hcb = _haar_encode(cb.astype(np.float64))
            hcr = _haar_encode(cr.astype(np.float64))
            S[1:p2+1]      = hy  + 1j*hcb
            S[p2+1:2*p2+1] = hcr.astype(complex)

        return S

    def _two_rows_to_spectrum(self, row_a: np.ndarray, row_b: np.ndarray,
                               spec: HDModeSpec) -> np.ndarray:
        """INTERLEAVED: pack two yuv_polar rows into one spectrum."""
        W  = spec.width
        N2 = spec.fft_size // 2 + 1
        S  = np.zeros(N2, dtype=complex)
        for offset, row in enumerate([row_a, row_b]):
            r, g, b = row[:, 0], row[:, 1], row[:, 2]
            y = 0.299*r + 0.587*g + 0.114*b
            u = -0.14713*r - 0.28886*g + 0.436*b
            v =  0.615 *r - 0.51499*g - 0.10001*b
            base = offset * W + 1
            S[base:base+W] = y * np.exp(1j * np.arctan2(v, u))
        return S

    @staticmethod
    def _window(fft_size: int, window: str) -> np.ndarray:
        return np.hanning(fft_size) if window == "hann" else np.ones(fft_size)


# ── Decoder ───────────────────────────────────────────────────────────────────

class HDDecoder:
    def __init__(self, mode: str | HDModeSpec = "yuv_polar-1080p") -> None:
        self.spec = HD_MODES[mode] if isinstance(mode, str) else mode

    def decode_image(self, audio: np.ndarray) -> Image.Image:
        spec = self.spec

        if spec.color_scheme == ColorScheme.INTERLEAVED:
            n_frames = spec.height // 2
            n_needed = n_frames * spec.hop_size
            if len(audio) < n_needed:
                audio = np.pad(audio, (0, n_needed - len(audio)))
            rows = []
            for fi in range(n_frames):
                chunk = audio[fi*spec.hop_size: fi*spec.hop_size + spec.fft_size]
                if len(chunk) < spec.fft_size:
                    chunk = np.pad(chunk, (0, spec.fft_size - len(chunk)))
                S = np.fft.rfft(chunk, n=spec.fft_size)
                row_a, row_b = self._spectrum_to_two_rows(S, spec)
                rows.append(row_a)
                rows.append(row_b)
        else:
            n_needed = spec.height * spec.hop_size
            if len(audio) < n_needed:
                audio = np.pad(audio, (0, n_needed - len(audio)))
            rows = []
            for row in range(spec.height):
                start = row * spec.hop_size
                chunk = audio[start: start + spec.fft_size]
                if len(chunk) < spec.fft_size:
                    chunk = np.pad(chunk, (0, spec.fft_size - len(chunk)))
                S = np.fft.rfft(chunk, n=spec.fft_size)
                rows.append(self._spectrum_to_row(S, spec))

        arr = np.stack(rows, axis=0)
        arr = np.clip(arr * 255, 0, 255).astype(np.uint8)
        return Image.fromarray(arr)

    def decode_video(self, audio: np.ndarray) -> list[Image.Image]:
        import math
        spec = self.spec
        spi  = spec.height // 2 * spec.hop_size if spec.color_scheme == ColorScheme.INTERLEAVED \
               else spec.height * spec.hop_size
        n    = max(1, math.ceil(len(audio) / spi))
        return [self.decode_image(audio[i*spi:(i+1)*spi]) for i in range(n)]

    # -- Spectrum → row -------------------------------------------------------

    def _spectrum_to_row(self, S: np.ndarray, spec: HDModeSpec) -> np.ndarray:
        W  = spec.width
        cs = spec.color_scheme

        if cs == ColorScheme.RGB_BANDS:
            r = _norm01(np.abs(S[1:W+1]))
            g = _norm01(np.abs(S[W+1:2*W+1]))
            b = _norm01(np.abs(S[2*W+1:3*W+1]))
            return np.stack([r, g, b], axis=-1)

        elif cs == ColorScheme.YUV_POLAR:
            bins  = S[1:W+1]
            y     = _norm01(np.abs(bins))
            phase = np.angle(bins)
            u = y * np.cos(phase)
            v = y * np.sin(phase)
            return _yuv_to_rgb(y, u, v)

        elif cs == ColorScheme.YUV_FULL:
            y  = _norm01(np.abs(S[1:W+1]).astype(np.float32))
            uv = S[W+1:2*W+1]
            u  = np.clip(np.real(uv) * 0.872 - 0.436, -0.436, 0.436)
            v  = np.clip(np.imag(uv) * 1.23  - 0.615, -0.615, 0.615)
            return _yuv_to_rgb(y, u, v)

        elif cs == ColorScheme.RAW_RGB:
            bins = S[1:W+1]
            r = np.clip(np.real(bins) + 0.5, 0, 1)
            g = np.clip(np.imag(bins) + 0.5, 0, 1)
            W2 = min(W, len(S) - W - 2)
            b  = np.zeros(W, dtype=np.float32)
            if W2 > 0:
                b[:W2] = np.clip(np.real(S[W+1:W+1+W2]) + 0.5, 0, 1)
            return np.stack([r.astype(np.float32), g.astype(np.float32), b], axis=-1)

        elif cs == ColorScheme.HSV_POLAR:
            bins_y = S[1:W+1]
            bins_s = S[W+1:2*W+1]
            y      = _norm01(np.abs(bins_y))
            hue    = np.angle(bins_y)
            sat    = _norm01(np.abs(bins_s).astype(np.float32)) * 0.632
            u = sat * np.cos(hue)
            v = sat * np.sin(hue)
            return _yuv_to_rgb(y.astype(np.float32),
                               u.astype(np.float32),
                               v.astype(np.float32))

        elif cs == ColorScheme.DCT_ROWS:
            from scipy.fft import idct as _idct
            dy  = np.real(S[1:W+1]).astype(np.float64)
            dcb = np.imag(S[1:W+1]).astype(np.float64)
            dcr = np.real(S[W+1:2*W+1]).astype(np.float64)
            y  = np.clip(_idct(dy,  type=2, norm='ortho'), 0, 1).astype(np.float32)
            cb = np.clip(_idct(dcb, type=2, norm='ortho'), 0, 1).astype(np.float32)
            cr = np.clip(_idct(dcr, type=2, norm='ortho'), 0, 1).astype(np.float32)
            u  = cb * 0.872 - 0.436
            v  = cr * 1.23  - 0.615
            return _yuv_to_rgb(y, u, v)

        elif cs == ColorScheme.PHASE_ONLY:
            r = np.clip(np.angle(S[1:W+1])       / (2*np.pi) + 0.5, 0, 1)
            g = np.clip(np.angle(S[W+1:2*W+1])   / (2*np.pi) + 0.5, 0, 1)
            b = np.clip(np.angle(S[2*W+1:3*W+1]) / (2*np.pi) + 0.5, 0, 1)
            return np.stack([r.astype(np.float32),
                             g.astype(np.float32),
                             b.astype(np.float32)], axis=-1)

        elif cs == ColorScheme.WAVELET:
            p2  = _next_pow2(W)
            hy  = _haar_decode(np.real(S[1:p2+1]).astype(np.float64), W)
            hcb = _haar_decode(np.imag(S[1:p2+1]).astype(np.float64), W)
            hcr = _haar_decode(np.real(S[p2+1:2*p2+1]).astype(np.float64), W)
            y   = np.clip(hy,  0, 1).astype(np.float32)
            cb  = np.clip(hcb, 0, 1).astype(np.float32)
            cr  = np.clip(hcr, 0, 1).astype(np.float32)
            u   = cb * 0.872 - 0.436
            v   = cr * 1.23  - 0.615
            return _yuv_to_rgb(y, u, v)

        # fallback: grayscale from magnitude
        mag = _norm01(np.abs(S[1:W+1]).astype(np.float32))
        return np.stack([mag, mag, mag], axis=-1)

    def _spectrum_to_two_rows(self, S: np.ndarray, spec: HDModeSpec):
        W    = spec.width
        rows = []
        for offset in range(2):
            base  = offset * W + 1
            bins  = S[base:base+W]
            y     = _norm01(np.abs(bins))
            phase = np.angle(bins)
            u = y * np.cos(phase)
            v = y * np.sin(phase)
            rows.append(_yuv_to_rgb(y, u, v))
        return rows[0], rows[1]
