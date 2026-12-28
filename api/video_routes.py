import tempfile
import uuid
from pathlib import Path

import cv2
from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from typing import Optional

from src.video_job_manager import VideoJobManager
from src.video_processor import VideoProcessor


router = APIRouter(prefix="/api/video", tags=["Video Analysis"])

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UPLOAD_DIR = PROJECT_ROOT / "video_uploads"
UPLOAD_TEMP_DIR = UPLOAD_DIR / ".tmp"
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".avi", ".mov"}

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_TEMP_DIR.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(UPLOAD_TEMP_DIR)

job_manager = VideoJobManager(max_workers=1)


def _validate_video(video_path):
    capture = cv2.VideoCapture(str(video_path))
    try:
        if not capture.isOpened() or capture.get(cv2.CAP_PROP_FRAME_COUNT) <= 0:
            raise ValueError("The uploaded file is not a readable video")
    finally:
        capture.release()


@router.post("/upload")
async def upload_video(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No video file provided")

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported video format")

    video_id = str(uuid.uuid4())
    video_path = UPLOAD_DIR / f"{video_id}{extension}"
    bytes_written = 0

    try:
        with video_path.open("wb") as buffer:
            while chunk := await file.read(CHUNK_SIZE):
                bytes_written += len(chunk)
                if bytes_written > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Video exceeds the 500 MB upload limit"
                    )
                buffer.write(chunk)

        if bytes_written == 0:
            raise HTTPException(status_code=400, detail="Uploaded video is empty")

        _validate_video(video_path)
    except HTTPException:
        video_path.unlink(missing_ok=True)
        raise
    except Exception as error:
        video_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        await file.close()

    job_manager.register_upload(video_id, str(video_path), file.filename)
    return {
        "video_id": video_id,
        "filename": file.filename,
        "status": "UPLOADED"
    }


class AnalyzeOptions(BaseModel):
    confidence: Optional[float] = None
    frame_skip: Optional[int] = None


@router.post("/analyze/{video_id}")
async def analyze_video(video_id: str, options: Optional[AnalyzeOptions] = Body(default=None)):
    job = job_manager.create_job(video_id)
    if not job:
        raise HTTPException(status_code=404, detail="Video not found")

    kwargs = {}
    if options is not None:
        if options.confidence is not None:
            kwargs["person_confidence"] = max(0.10, min(0.95, float(options.confidence)))
        if options.frame_skip is not None:
            kwargs["frame_skip"] = max(0, min(10, int(options.frame_skip)))

    job_manager.start_job(job["job_id"], VideoProcessor, processor_kwargs=kwargs or None)
    return {
        "job_id": job["job_id"],
        "video_id": video_id,
        "status": job["status"]
    }


@router.get("/jobs/{job_id}")
async def get_job(job_id: str):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/stream/{video_id}")
def stream_video(video_id: str):
    """Stream an uploaded video file to the frontend video player."""
    upload = job_manager.uploads.get(video_id)
    if not upload:
        raise HTTPException(status_code=404, detail="Video not found")

    video_path = Path(upload["video_path"])
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video file missing from disk")

    return FileResponse(str(video_path), media_type="video/mp4")


@router.get("/stream-annotated/{video_id}")
def stream_annotated_video(video_id: str):
    """Stream the model's annotated/tracked output video file with bounding boxes."""
    # 1. Direct upload key match
    upload = job_manager.uploads.get(f"{video_id}_annotated")
    if upload and Path(upload["video_path"]).exists():
        return FileResponse(str(upload["video_path"]), media_type="video/mp4")

    # 2. Standard location in video_uploads/annotated/
    candidate = UPLOAD_DIR / "annotated" / f"{video_id}_annotated.mp4"
    if candidate.exists():
        return FileResponse(str(candidate), media_type="video/mp4")

    # 3. Check if video_id was a job_id
    job = job_manager.get_job(video_id)
    if job and job.get("annotated_video_path") and Path(job["annotated_video_path"]).exists():
        return FileResponse(str(job["annotated_video_path"]), media_type="video/mp4")

    # 4. Search jobs by video_id
    with job_manager._lock:
        for j in job_manager.jobs.values():
            if j.get("video_id") == video_id and j.get("annotated_video_path"):
                p = Path(j["annotated_video_path"])
                if p.exists():
                    return FileResponse(str(p), media_type="video/mp4")

    raise HTTPException(status_code=404, detail="Tracked annotated video not available yet")


@router.post("/analyze-sample")
async def analyze_sample_video():
    """Register and trigger analysis on the repository test_video.mp4."""
    sample_path = PROJECT_ROOT / "test_video.mp4"
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail="test_video.mp4 not found in repository root")

    video_id = "sample_test_video"
    job_manager.register_upload(video_id, str(sample_path), "test_video.mp4")
    job = job_manager.create_job(video_id)
    job_manager.start_job(job["job_id"], VideoProcessor)

    return {
        "job_id": job["job_id"],
        "video_id": video_id,
        "filename": "test_video.mp4",
        "status": job["status"]
    }


@router.get("/preview-frame/{video_id}")
def get_video_preview_frame(video_id: str):
    """Return the first readable frame of an uploaded or sample video as JPEG for Zone Editor."""
    if video_id == "sample_test_video":
        video_path = PROJECT_ROOT / "test_video.mp4"
    else:
        upload = job_manager.uploads.get(video_id)
        if not upload:
            raise HTTPException(status_code=404, detail="Video not found")
        video_path = Path(upload["video_path"])

    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video file not found")

    cap = cv2.VideoCapture(str(video_path))
    try:
        ret, frame = cap.read()
        if not ret or frame is None:
            raise HTTPException(status_code=400, detail="Could not extract preview frame")
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise HTTPException(status_code=500, detail="Failed to encode preview frame")
        return Response(content=buf.tobytes(), media_type="image/jpeg")
    finally:
        cap.release()

