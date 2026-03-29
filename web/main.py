"""
FastAPI backend for Any2Sound GUI.

Endpoints
---------
POST /api/jobs          multipart: file + mode + action + sample_rate
GET  /api/jobs/{id}     SSE stream: progress updates
GET  /api/jobs/{id}/result   download result file
DELETE /api/jobs/{id}   clean up temp files

In production, also serves the built Svelte static files from ./frontend/dist/.
"""

from __future__ import annotations
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

# Make sure the project root is importable
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

app = FastAPI(title="Any2Sound API")

# Allow the Vite dev server (port 5173) to call the API during development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Job registry ──────────────────────────────────────────────────────────────

class _Cancelled(Exception):
    pass


class Job:
    def __init__(self, job_id: str) -> None:
        self.id          = job_id
        self.status      = "pending"    # pending | running | done | error | cancelled
        self.progress    = 0.0
        self.message     = "Waiting..."
        self.result_path: Optional[Path] = None
        self.error:       Optional[str]  = None
        self.cancelled   = False
        self._lock       = threading.Lock()

    def update(self, progress: float, message: str = "") -> None:
        with self._lock:
            if self.cancelled:
                raise _Cancelled()
            self.status   = "running"
            self.progress = round(progress, 1)
            self.message  = message

    def cancel(self) -> None:
        with self._lock:
            if self.status in ("done", "error", "cancelled"):
                return
            self.cancelled = True
            self.status    = "cancelled"
            self.message   = "Cancelled"

    def done(self, result_path: Path) -> None:
        with self._lock:
            self.status      = "done"
            self.progress    = 100.0
            self.message     = "Complete"
            self.result_path = result_path

    def fail(self, error: str) -> None:
        with self._lock:
            self.status  = "error"
            self.message = error
            self.error   = error

    def to_dict(self) -> dict:
        with self._lock:
            return {
                "id":       self.id,
                "status":   self.status,
                "progress": self.progress,
                "message":  self.message,
                "error":    self.error,
                "done":     self.status in ("done", "error", "cancelled"),
            }


JOBS: dict[str, Job] = {}
EXECUTOR = ThreadPoolExecutor(max_workers=2)
TMP_DIR = Path(tempfile.gettempdir()) / "any2sound"
TMP_DIR.mkdir(exist_ok=True)


# ── Worker functions (run in thread pool) ─────────────────────────────────────

def _run_encode(job: Job, input_path: Path, mode: str, sample_rate: int) -> None:
    try:
        import soundfile as sf
        from PIL import Image

        job.update(0, "Loading image...")

        from src.modes.classic import MODES, ClassicEncoder
        from src.modes.hd      import HD_MODES, HDEncoder

        suffix = input_path.suffix.lower()
        is_video = suffix in (".mp4", ".avi", ".mkv", ".mov", ".webm")

        if mode in MODES:
            enc = ClassicEncoder(mode, sample_rate=sample_rate)
            if is_video:
                import av
                job.update(5, "Reading video...")
                frames = []
                with av.open(str(input_path)) as container:
                    for f in container.decode(video=0):
                        frames.append(f.to_image())
                total = len(frames)
                parts = []
                for i, frame in enumerate(frames):
                    job.update(10 + 85 * i / total, f"Encoding frame {i+1}/{total}...")
                    parts.append(enc.encode(frame))
                import numpy as np
                audio = np.concatenate(parts).astype("float32")
            else:
                img = Image.open(input_path)
                audio = enc.encode(
                    img,
                    on_progress=lambda p: job.update(5 + p * 0.9, f"Encoding row {p:.0f}%")
                )
        elif mode in HD_MODES:
            enc = HDEncoder(mode)
            if is_video:
                import av
                import numpy as np
                job.update(5, "Reading video...")
                frames = []
                with av.open(str(input_path)) as container:
                    for f in container.decode(video=0):
                        frames.append(f.to_image())
                total = len(frames)
                parts = []
                for i, frame in enumerate(frames):
                    job.update(10 + 85 * i / total, f"Encoding frame {i+1}/{total}...")
                    parts.append(enc.encode_image(frame))
                audio = np.concatenate(parts).astype("float32")
            else:
                img = Image.open(input_path)
                audio = enc.encode_image(
                    img,
                    on_progress=lambda p: job.update(5 + p * 0.9, f"Encoding row {p:.0f}%")
                )
        else:
            job.fail(f"Unknown mode: {mode}")
            return

        out_path = TMP_DIR / f"{job.id}_result.wav"
        job.update(97, "Writing audio...")
        sf.write(str(out_path), audio, sample_rate, subtype="FLOAT")
        job.done(out_path)

    except _Cancelled:
        pass   # job.status is already "cancelled"
    except Exception:
        job.fail(traceback.format_exc(limit=3))


def _images_to_mp4(images: list, out_path: Path, fps: int,
                   job: Job, prog_start: float = 10.0, prog_end: float = 97.0) -> None:
    """Write a list of PIL Images to an H.264 MP4 file."""
    import av
    first = images[0].convert("RGB")
    w, h  = first.size
    with av.open(str(out_path), mode="w") as container:
        stream = container.add_stream("h264", rate=fps)
        stream.width   = w
        stream.height  = h
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "18", "preset": "fast"}
        total = len(images)
        for i, img in enumerate(images):
            job.update(prog_start + (prog_end - prog_start) * i / total,
                       f"Encoding frame {i+1}/{total}")
            av_frame = av.VideoFrame.from_image(img.convert("RGB"))
            av_frame = av_frame.reformat(format="yuv420p")
            for pkt in stream.encode(av_frame):
                container.mux(pkt)
        for pkt in stream.encode():
            container.mux(pkt)


def _run_decode(job: Job, input_path: Path, mode: Optional[str],
                as_video: bool, sample_rate: int = 48000, fps: int = 30) -> None:
    try:
        import numpy as np
        import soundfile as sf

        job.update(0, "Loading audio...")
        audio, _file_sr = sf.read(str(input_path), dtype="float32", always_2d=False)
        if audio.ndim == 2:
            audio = audio.mean(axis=1)
        # Use user-specified sample_rate for the decoder (intentional mismatch = glitch)
        sr = sample_rate

        from src.modes.classic import MODES, ClassicDecoder
        from src.modes.hd      import HD_MODES, HDDecoder

        if mode is None or mode in MODES:
            dec = ClassicDecoder(mode=mode, sample_rate=sr)
            if as_video and mode is not None:
                job.update(5, "Decoding frames...")
                images = dec.decode_video(audio)
                out_path = TMP_DIR / f"{job.id}_result.mp4"
                _images_to_mp4(images, out_path, fps, job)
                job.done(out_path)
            else:
                job.update(5, "Decoding SSTV...")
                img = dec.decode(audio, skip_vis=(mode is not None))
                out_path = TMP_DIR / f"{job.id}_result.png"
                img.save(str(out_path))
                job.done(out_path)

        elif mode in HD_MODES:
            dec = HDDecoder(mode)
            if as_video:
                job.update(5, "Decoding frames...")
                images = dec.decode_video(audio)
                out_path = TMP_DIR / f"{job.id}_result.mp4"
                _images_to_mp4(images, out_path, fps, job)
                job.done(out_path)
            else:
                job.update(5, "Decoding image...")
                img = dec.decode_image(audio)
                out_path = TMP_DIR / f"{job.id}_result.png"
                img.save(str(out_path))
                job.done(out_path)
        else:
            job.fail(f"Unknown mode: {mode}")

    except _Cancelled:
        pass   # job.status is already "cancelled"
    except Exception:
        job.fail(traceback.format_exc(limit=3))


# ── API endpoints ─────────────────────────────────────────────────────────────

@app.post("/api/jobs")
async def create_job(
    file:        UploadFile = File(...),
    action:      str        = Form(...),   # "encode" | "decode"
    mode:        str        = Form("Scottie 1"),
    sample_rate: int        = Form(48000),
    as_video:    bool       = Form(False),
    fps:         int        = Form(30),
):
    job_id = str(uuid.uuid4())[:8]
    job = Job(job_id)
    JOBS[job_id] = job

    # Save uploaded file to tmp (streaming copy — avoids loading entire file into RAM)
    suffix = Path(file.filename or "upload").suffix or ".bin"
    tmp_in = TMP_DIR / f"{job_id}_input{suffix}"
    with open(tmp_in, "wb") as out_f:
        shutil.copyfileobj(file.file, out_f)

    # Dispatch to thread pool
    if action == "encode":
        EXECUTOR.submit(_run_encode, job, tmp_in, mode, sample_rate)
    elif action == "decode":
        m = None if mode == "auto" else mode
        EXECUTOR.submit(_run_decode, job, tmp_in, m, as_video, sample_rate, fps)
    else:
        raise HTTPException(400, f"Unknown action: {action}")

    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
async def job_progress(job_id: str):
    """Server-Sent Events stream for job progress."""
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")

    async def stream():
        job = JOBS[job_id]
        while True:
            data = job.to_dict()
            yield f"data: {json.dumps(data)}\n\n"
            if data["done"]:
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@app.get("/api/jobs/{job_id}/result")
async def job_result(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or not job.result_path:
        raise HTTPException(409, "Result not ready")

    path = job.result_path
    media_type = {
        ".wav":  "audio/wav",
        ".png":  "image/png",
        ".mp4":  "video/mp4",
    }.get(path.suffix, "application/octet-stream")

    return FileResponse(str(path), media_type=media_type,
                        filename=path.name)


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    job.cancel()
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    job = JOBS.pop(job_id, None)
    if job and job.result_path and job.result_path.exists():
        job.result_path.unlink(missing_ok=True)
    # Clean up input file
    for f in TMP_DIR.glob(f"{job_id}_input*"):
        f.unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/modes")
async def list_modes():
    from src.modes.classic import MODES
    from src.modes.hd      import HD_MODES
    classic = [
        {"name": name, "group": "classic",
         "width": s.width, "height": s.height,
         "duration_s": round(s.duration_s, 1)}
        for name, s in MODES.items()
    ]
    hd = [
        {"name": name, "group": "hd",
         "width": s.width, "height": s.height,
         "duration_s": round(s.duration_s, 1),
         "color_scheme": s.color_scheme,
         "algorithm": s.algorithm,
         "resolution": s.resolution}
        for name, s in HD_MODES.items()
    ]
    return {"modes": classic + hd}


# ── Static files (production: serve built Svelte) ─────────────────────────────

_dist = Path(__file__).parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="static")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run("web.main:app", host="0.0.0.0", port=8000, reload=True,
                reload_dirs=[str(ROOT / "src"), str(ROOT / "web")])
