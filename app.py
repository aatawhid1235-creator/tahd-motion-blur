import os
import shutil
import subprocess
import tempfile
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask


def run_smoothie_motion_blur(input_path: str, output_path: str, blur: int = 100, speed: int = 2, out_fps: int = 60):
    blur_clamped = max(10, min(100, int(blur)))
    speed_clamped = max(1, min(4, int(speed)))
    target_fps = 60 if int(out_fps) <= 60 else 120

    # True Smoothie-RS 240fps Bidirectional Optical Flow + Gaussian-Weighted Multi-Frame Shutter Averaging
    if speed_clamped >= 4:
        interp_fps = 300
        tmix_frames = max(5, min(11, int(round(5 + (blur_clamped / 100.0) * 6))))
    elif speed_clamped >= 2:
        interp_fps = 240
        tmix_frames = max(4, min(9, int(round(4 + (blur_clamped / 100.0) * 4))))
    else:
        interp_fps = 240
        tmix_frames = max(3, min(6, int(round(3 + (blur_clamped / 100.0) * 3))))

    weights = []
    mid = (tmix_frames - 1) / 2.0
    for i in range(tmix_frames):
        d = abs(i - mid) / max(1.0, mid)
        w = max(1, int(round(1 + 4 * (1.0 - d * d))))
        weights.append(str(w))
    weight_str = " ".join(weights)

    vf = (
        f"scale='min(1280,iw)':-2,"
        f"minterpolate=fps={interp_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
        f"tmix=frames={tmix_frames}:weights='{weight_str}',"
        f"fps={target_fps}"
    )

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_path,
        "-vf", vf,
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240)
    if res.returncode != 0 or not os.path.exists(output_path):
        raise RuntimeError(res.stderr.decode("utf-8", errors="ignore") or "FFmpeg Optical Flow failed")
    return output_path


app = FastAPI(title="TAHD R 1 Cloud AI 240fps Motion Blur")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
@app.get("/health")
def health():
    return {"ok": True, "engine": "TAHD-R1-Cloud-Smoothie-240fps", "gpu_used": "cloud_server_only"}


@app.post("/api/motion-blur")
async def api_motion_blur(
    video: UploadFile = File(...),
    blur: int = Form(100),
    speed: int = Form(2),
    fps: int = Form(60),
):
    tmp_dir = tempfile.mkdtemp(prefix="tahd_api_")
    in_path = os.path.join(tmp_dir, "input.mp4")
    out_path = os.path.join(tmp_dir, "TAHD_R1_CloudAI_240fps.mp4")
    try:
        with open(in_path, "wb") as f:
            shutil.copyfileobj(video.file, f)
        run_smoothie_motion_blur(in_path, out_path, blur=blur, speed=speed, out_fps=fps)
        return FileResponse(
            out_path,
            media_type="video/mp4",
            filename="TAHD_R1_CloudAI_240fps.mp4",
            background=BackgroundTask(shutil.rmtree, tmp_dir, True),
        )
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
