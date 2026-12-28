import time
from pathlib import Path
from typing import Optional, Union
import cv2
import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel

from src.live_tracker import live_tracker, PROJECT_ROOT

router = APIRouter(prefix="/api/live", tags=["Live Tracking"])


class StartTrackingRequest(BaseModel):
    source: Optional[Union[int, str]] = 0
    camera_id: Optional[str] = "CAM_01"


class StopTrackingRequest(BaseModel):
    camera_id: Optional[str] = None


def _generate_standby_frame(message: str = "Connecting Camera Stream...") -> bytes:
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (20, 24, 30)
    font = cv2.FONT_HERSHEY_SIMPLEX
    text_size = cv2.getTextSize(message, font, 0.7, 2)[0]
    text_x = max(10, (640 - text_size[0]) // 2)
    text_y = (360 + text_size[1]) // 2
    cv2.putText(img, message, (text_x, text_y), font, 0.7, (180, 200, 220), 2, cv2.LINE_AA)
    success, buffer = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return buffer.tobytes() if success else b""


@router.get("/cameras")
def list_live_cameras():
    """List all configured surveillance cameras with their status and threat levels."""
    return {
        "count": len(live_tracker.workers),
        "cameras": live_tracker.list_cameras()
    }


@router.post("/start")
def start_live_tracking(req: StartTrackingRequest = StartTrackingRequest()):
    """Start the live YOLO tracking engine on the specified camera/video source."""
    result = live_tracker.start(source=req.source, camera_id=req.camera_id or "CAM_01")
    return result


@router.post("/stop")
def stop_live_tracking(req: StopTrackingRequest = StopTrackingRequest()):
    """Stop live tracking for a specific camera or all cameras."""
    result = live_tracker.stop(camera_id=req.camera_id)
    return result


@router.get("/status")
def get_live_tracking_status(camera_id: str = Query("CAM_01")):
    """Get the running status, FPS, and threat telemetry for a camera or all cameras."""
    return live_tracker.get_status(camera_id=camera_id)


@router.get("/snapshot")
def get_live_snapshot(camera_id: str = Query("CAM_01")):
    """Get the latest annotated JPEG frame for a specific camera."""
    frame = live_tracker.get_latest_jpeg(camera_id=camera_id)
    if not frame:
        raise HTTPException(status_code=404, detail=f"No live frame available for {camera_id}.")
    return Response(content=frame, media_type="image/jpeg")


@router.get("/snapshot/{camera_id}")
def get_live_snapshot_by_id(camera_id: str):
    """Get the latest annotated JPEG frame for a camera by path parameter."""
    frame = live_tracker.get_latest_jpeg(camera_id=camera_id)
    if not frame:
        raise HTTPException(status_code=404, detail=f"No live frame available for {camera_id}.")
    return Response(content=frame, media_type="image/jpeg")


@router.get("/preview-frame/{camera_id}")
def get_camera_preview_frame(camera_id: str, source: Optional[str] = Query(None)):
    """Return a single JPEG frame for Zone Editor preview (works even if stream is stopped)."""
    worker = live_tracker.get_worker(camera_id)
    live_jpeg = worker.get_latest_jpeg()
    if live_jpeg:
        return Response(content=live_jpeg, media_type="image/jpeg")

    target_source = source if source is not None else worker.source
    if isinstance(target_source, str) and target_source.isdigit():
        target_source = int(target_source)
    elif (
        isinstance(target_source, str)
        and not target_source.startswith("rtsp://")
        and not Path(target_source).is_absolute()
    ):
        cand = PROJECT_ROOT / target_source
        if cand.exists():
            target_source = str(cand)

    cap = None
    try:
        if isinstance(target_source, int):
            cap = cv2.VideoCapture(target_source, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(target_source)
        else:
            cap = cv2.VideoCapture(str(target_source))

        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok:
                    return Response(content=buf.tobytes(), media_type="image/jpeg")
    finally:
        if cap is not None:
            cap.release()

    # Fallback to test_video.mp4 if configured webcam isn't attached
    fallback = PROJECT_ROOT / "test_video.mp4"
    if fallback.exists():
        cap2 = cv2.VideoCapture(str(fallback))
        try:
            ret, frame = cap2.read()
            if ret and frame is not None:
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok:
                    return Response(content=buf.tobytes(), media_type="image/jpeg")
        finally:
            cap2.release()

    return Response(content=_generate_standby_frame(f"{camera_id} Preview (640x480)"), media_type="image/jpeg")


@router.get("/feed")
def live_mjpeg_feed(camera_id: str = Query("CAM_01")):
    """Stream live annotated video feed over MJPEG multipart for a specified camera."""
    return _build_mjpeg_stream(camera_id)


@router.get("/feed/{camera_id}")
def live_mjpeg_feed_by_id(camera_id: str):
    """Stream live annotated video feed for a camera by path parameter."""
    return _build_mjpeg_stream(camera_id)


def _build_mjpeg_stream(camera_id: str):
    worker = live_tracker.get_worker(camera_id)

    def frame_generator():
        initial_frame = worker.get_latest_jpeg() or _generate_standby_frame(f"Connecting {camera_id} Stream...")
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n" + initial_frame + b"\r\n"
        )

        idle_cycles = 0
        while True:
            frame = worker.get_latest_jpeg()
            if frame:
                idle_cycles = 0
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                )
            else:
                if not worker.is_running:
                    idle_cycles += 1
                    if idle_cycles > 50:
                        break
            time.sleep(0.04)  # ~25 FPS stream rate

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )
