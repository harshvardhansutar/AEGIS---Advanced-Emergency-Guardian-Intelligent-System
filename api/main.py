import os
import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.incident_manager import IncidentManager
from src.evidence_packager import EvidencePackager
from src.settings_manager import SettingsManager
from api.websocket_manager import ConnectionManager
from api.redis_listener import RedisAlertListener
from api.video_routes import router as video_router
from api.live_routes import router as live_router
from api.zone_routes import router as zone_router
from src.live_tracker import live_tracker
import asyncio
import redis

PROJECT_ROOT = Path(__file__).resolve().parent.parent

app = FastAPI(
    title="AEGIS API",
    description="AI-Based Intelligent Video Surveillance Backend",
    version="2.0.0"
)

app.include_router(video_router)
app.include_router(live_router)
app.include_router(zone_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

incident_manager = IncidentManager()
evidence_packager = EvidencePackager()
settings_manager = SettingsManager()
connection_manager = ConnectionManager()

redis_listener = RedisAlertListener(connection_manager)


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(redis_listener.start())
    print("[AEGIS] Redis alert listener started")


@app.on_event("shutdown")
def shutdown_event():
    live_tracker.stop()
    print("[AEGIS] Live tracker stopped")



@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    await connection_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connection_manager.disconnect(websocket)


@app.get("/api/health")
def health_check():
    return {
        "system": "AEGIS",
        "status": "ACTIVE",
        "message": "AEGIS backend is running"
    }


@app.get("/api/settings")
def get_settings():
    return settings_manager.load()


@app.put("/api/settings")
def update_settings(body: dict):
    return settings_manager.save(body)


# ─── Incidents ────────────────────────────────────────────────

@app.get("/api/incidents")
def get_incidents():
    incidents = incident_manager.get_all_incidents()
    return {
        "count": len(incidents),
        "incidents": incidents
    }


@app.get("/api/incidents/{alert_id}")
def get_incident(alert_id: str):
    incident = incident_manager.get_incident(alert_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


class StatusUpdate(BaseModel):
    status: str


@app.patch("/api/incidents/{incident_index}/status")
def update_incident_status(incident_index: int, body: StatusUpdate):
    """Update status by list index (since some incidents have null alert_id)."""
    incidents = incident_manager.get_all_incidents()
    if incident_index < 0 or incident_index >= len(incidents):
        raise HTTPException(status_code=404, detail="Incident not found")

    valid = {"PENDING", "REVIEWED", "RESOLVED", "CRITICAL"}
    if body.status not in valid:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Must be one of: {', '.join(valid)}"
        )

    incidents[incident_index]["status"] = body.status
    incident_manager._save_incidents(incidents)
    return incidents[incident_index]


@app.delete("/api/incidents")
def clear_all_incidents():
    """Clear all stored incidents and reset dashboard metrics."""
    incident_manager.clear_all_incidents()
    return {
        "status": "SUCCESS",
        "message": "All incidents cleared",
        "count": 0
    }


# ─── Stats ────────────────────────────────────────────────────

@app.get("/api/stats")
def get_stats():
    incidents = incident_manager.get_all_incidents()
    total = len(incidents)

    pending = sum(1 for i in incidents if i.get("status") == "PENDING")
    reviewed = sum(1 for i in incidents if i.get("status") == "REVIEWED")
    resolved = sum(1 for i in incidents if i.get("status") == "RESOLVED")

    high_risk = sum(1 for i in incidents if i.get("threat_level") == "HIGH RISK")
    suspicious = sum(1 for i in incidents if i.get("threat_level") == "SUSPICIOUS")

    # Count unique people (unique track_ids)
    track_ids = set()
    for i in incidents:
        tid = i.get("track_id")
        if tid is not None:
            track_ids.add(tid)

    # Activity breakdown
    activities = {}
    for i in incidents:
        act = i.get("activity", "UNKNOWN")
        activities[act] = activities.get(act, 0) + 1

    return {
        "total_incidents": total,
        "pending": pending,
        "reviewed": reviewed,
        "resolved": resolved,
        "high_risk": high_risk,
        "suspicious": suspicious,
        "total_people": len(track_ids),
        "activities": activities
    }


# ─── System Status ────────────────────────────────────────────

@app.get("/api/system/status")
def get_system_status():
    """Return real connectivity status for each subsystem."""
    statuses = {}

    # FastAPI Server
    statuses["FastAPI Server"] = "Running"

    # AI Model
    try:
        from ultralytics import YOLO
        cfg = settings_manager.load()
        pose_path = PROJECT_ROOT / cfg.get("model_weights", "yolov8n-pose.pt")
        obj_path = PROJECT_ROOT / cfg.get("object_model_weights", "yolov8n.pt")
        statuses["AI Model (YOLOv8 Pose)"] = "Loaded" if pose_path.exists() else "Not Found"
        statuses["Object Model (YOLOv8)"] = "Loaded" if obj_path.exists() else "Not Found"
    except ImportError:
        statuses["AI Model (YOLOv8 Pose)"] = "Not Installed"

    # Redis
    try:
        r_host = os.environ.get("REDIS_HOST", "localhost")
        r_port = int(os.environ.get("REDIS_PORT", 6379))
        r = redis.Redis(host=r_host, port=r_port, decode_responses=True, socket_connect_timeout=1.0)
        r.ping()
        statuses["Redis (Event Bus)"] = "Connected"
    except Exception:
        statuses["Redis (Event Bus)"] = "Standalone (Local)"

    # WebSocket
    statuses["WebSocket"] = f"{len(connection_manager.active_connections)} client(s)"

    # Database (incidents.json)
    data_file = PROJECT_ROOT / "data" / "incidents.json"
    statuses["Database"] = "Connected" if data_file.exists() else "Missing"

    # Video Processor
    statuses["Video Processor"] = "Available"

    # Live Tracker
    statuses["Live Tracker"] = "Active" if live_tracker.is_running else "Standby"

    return statuses


# ─── Evidence Images ──────────────────────────────────────────

@app.get("/api/evidence/{filename}")
def get_evidence(filename: str):
    """Serve evidence snapshot images."""
    evidence_dir = PROJECT_ROOT / "evidence"
    file_path = evidence_dir / filename

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Evidence file not found")

    # Security: prevent path traversal
    if not file_path.resolve().is_relative_to(evidence_dir.resolve()):
        raise HTTPException(status_code=403, detail="Access denied")

    return FileResponse(str(file_path), media_type="image/jpeg")


@app.get("/api/evidence/clips/{filename}")
def get_evidence_clip(filename: str):
    """Serve recorded MP4 evidence clips."""
    clips_dir = PROJECT_ROOT / "evidence" / "clips"
    file_path = clips_dir / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Evidence clip not found")
    if not file_path.resolve().is_relative_to(clips_dir.resolve()):
        raise HTTPException(status_code=403, detail="Access denied")
    return FileResponse(str(file_path), media_type="video/mp4")


@app.get("/api/evidence/dossiers/{filename}")
def get_evidence_dossier_file(filename: str):
    """Serve generated dossier HTML or JSON files."""
    dossiers_dir = PROJECT_ROOT / "evidence" / "dossiers"
    file_path = dossiers_dir / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Dossier file not found")
    if not file_path.resolve().is_relative_to(dossiers_dir.resolve()):
        raise HTTPException(status_code=403, detail="Access denied")
    mtype = "text/html" if filename.endswith(".html") else "application/json"
    return FileResponse(str(file_path), media_type=mtype)


@app.get("/api/incidents/{alert_id}/dossier")
def get_incident_dossier_json(alert_id: str):
    """Generate and return structured JSON forensic dossier."""
    inc = incident_manager.get_incident(alert_id)
    if not inc:
        # Check by list index or track ID fallback
        all_inc = incident_manager.get_all_incidents()
        for item in all_inc:
            if item.get("alert_id") == alert_id or str(item.get("track_id")) == alert_id:
                inc = item
                break
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return evidence_packager.export_dossier(inc)


@app.get("/api/incidents/{alert_id}/dossier/html")
def get_incident_dossier_html(alert_id: str):
    """Generate and serve printable HTML cyber-surveillance dossier."""
    inc = incident_manager.get_incident(alert_id)
    if not inc:
        all_inc = incident_manager.get_all_incidents()
        for item in all_inc:
            if item.get("alert_id") == alert_id or str(item.get("track_id")) == alert_id:
                inc = item
                break
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    html_content = evidence_packager.generate_html_dossier(inc)
    return HTMLResponse(content=html_content, status_code=200)


@app.get("/api/evidence")
def list_evidence():
    """List all evidence files."""
    evidence_dir = PROJECT_ROOT / "evidence"
    if not evidence_dir.exists():
        return {"files": []}

    files = sorted(
        [f.name for f in evidence_dir.iterdir() if f.is_file() and f.suffix in {".jpg", ".png", ".jpeg"}],
        reverse=True
    )
    return {"files": files}


# ─── Cameras ──────────────────────────────────────────────────

@app.get("/api/cameras")
def get_cameras():
    """Return active cameras detected from real incidents."""
    incidents = incident_manager.get_all_incidents()
    detected = sorted(list(set(i.get("camera_id") for i in incidents if i.get("camera_id"))))
    if not detected:
        detected = ["CAM_01"]
    return [
        {"id": cid, "name": f"{cid} (Active Camera)", "status": "online"}
        for cid in detected
    ]


# ─── Production Static Frontend Serving ───────────────────────

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="frontend-assets")


@app.get("/")
def root():
    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {
        "system": "AEGIS",
        "status": "ACTIVE",
        "message": "AEGIS backend is running"
    }


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("ws/"):
        raise HTTPException(status_code=404, detail="Endpoint not found")
    candidate = FRONTEND_DIST / full_path
    if candidate.exists() and candidate.is_file():
        return FileResponse(str(candidate))
    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    raise HTTPException(status_code=404, detail="Not found")