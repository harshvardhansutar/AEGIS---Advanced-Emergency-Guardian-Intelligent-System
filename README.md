# 🛡️ AEGIS — Advanced Emergency & Guardian Intelligence System

**Real-Time AI Video Surveillance, Multi-Entity Crime Reasoning & Forensic Incident Platform**

AEGIS moves beyond raw object bounding boxes by fusing **YOLOv8 Pose estimation (17 keypoints)**, **ByteTrack multi-object tracking**, **secondary object/weapon/vehicle perception**, **environmental hazard detection (fire/smoke/accidents)**, and **interactive spatial polygon zones & virtual tripwires** into a unified real-time surveillance and forensic dashboard.

> 🎬 **Demo Video:** _Drag and drop [`annotated/sample_test_video_annotated.mp4`](annotated/sample_test_video_annotated.mp4) (or your screen recording) here in GitHub's web editor to embed an inline playable demo._
P:\@Python Oriented\AEGISv1\annotated\sample_test_video_annotated.mp4
---

## ✨ Key Capabilities

| Pillar | What AEGIS Does |
| :--- | :--- |
| **Multi-Camera Live Matrix** | Concurrent `1×1 Focus` and `2×2 Matrix` monitoring (`CAM_01`–`CAM_04` + dynamic cameras) over webcams, local MP4s, or RTSP streams with real-time HUD overlays and FPS telemetry. |
| **17-Keypoint Pose & Action Analysis** | Distinguishes `STANDING`, `SITTING`, `PROLONGED_SITTING`, `WALKING`, `RUNNING`, `CROUCHING`, `HANDS_RAISED`, `FALL_DETECTED`, `UNCONSCIOUS_FALL` (`>= 5s` motionless), `AGGRESSIVE_POSTURE`, `SUSPICIOUS_TAMPERING`, and `ERRATIC_BEHAVIOR`. |
| **Relational Crime Intelligence** | Evaluates multi-entity interactions: `FIGHT_DETECTION`, `ASSAULT_STRIKE`, `CHASE_DETECTED`, `ROBBERY_THREAT`, `PICKPOCKETING`, `BAG_SNATCHING`, `THEFT_ATTEMPT`, `ARMED_THREAT`, `WEAPON_DETECTED`, `BAG_LEFT_BEHIND` → `UNATTENDED_OBJECT` (passerby-safe timer). |
| **Hazards & Traffic Accidents** | Detects flickering `FIRE_DETECTED` and dynamic `SMOKE_DETECTED` (HSV + YCrCb + temporal flicker verification) as well as vehicle–pedestrian / vehicle–vehicle `ACCIDENT_DETECTED`. |
| **Interactive Spatial Zones & Tripwires** | Aspect-locked SVG canvas editor to draw `RESTRICTED`, `DANGER`, `ENTRY_EXIT`, and `PUBLIC` polygons plus directional virtual tripwires (`FORWARD`, `REVERSE`, `ANY`) with live hot-reload. |
| **Multi-Stage Narrative Sequencer** | Reconstructs multi-step threat timelines (`UNAUTHORIZED_ACCESS_AND_ESCAPE`, `COVERT_CASING_AND_TAMPERING`, `PURSUIT_AND_VIOLENT_ALTERCATION`, `ARMED_ROBBERY_INCIDENT`, `THEFT_AND_FLIGHT`, `MEDICAL_DISTRESS_COLLAPSE`). |
| **Forensic Dossiers & Live Alerts** | Generates JPEG snapshots, pre-event MP4 clips, printable HTML & JSON forensic dossiers, and real-time WebSocket alerts via Redis Pub/Sub (with automatic in-memory fallback when Redis is offline). |

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    A["Video / RTSP / Webcam"] --> B["YOLOv8n-Pose + ByteTrack"]
    A --> C["SecurityObjectDetector (YOLOv8n / Custom)"]
    A --> D["HazardDetector (Fire / Smoke)"]
    B --> E["PoseAnalyzer & ActivityAnalyzer"]
    C --> F["InteractionAnalyzer & Accident Logic"]
    E --> F
    E --> G["ZoneManager (Polygons & Tripwires)"]
    F --> H["ContextualThreatEngine & ThreatClassifier (46 Classes)"]
    G --> H
    D --> H
    H --> I["TemporalEventManager & EventChainManager"]
    I --> J["IncidentManager + EvidencePackager (Snapshots / Clips / Dossiers)"]
    I --> K["EventBus (Redis Pub/Sub or Local Fallback) -> WebSocket"]
    J --> L["React 19 + Vite Dashboard"]
    K --> L
```

---

## 📊 Measured Performance & Benchmarks

Measured locally on **CPU-only hardware** (`13th Gen Intel Core i5-13450HX`, `CUDA: False`):

| Benchmark | Measured Result | Test Scope |
| :--- | :--- | :--- |
| **YOLOv8n-Pose + ByteTrack** | **36.20 FPS** (`27.6 ms/frame`) | 120 frames of `test_video.mp4` (`1280×720`) |
| **Full End-to-End Pipeline** | **18.85 FPS** (`53.1 ms/frame`) | All 240 frames of `test_video.mp4` (`1280×720`, Pose + Object + Hazard + Zones + Narrative) |
| **Alert & EventBus Dispatch** | **31.62 ms** per alert | Mean over 50 alerts (JPEG evidence write + Redis Pub/Sub publish) |
| **Bag Detection Frame Coverage** | **60 / 60 frames (100%)** | First 60 frames each of `test_video2.mp4` & `test_video5.mp4` (`imgsz=960`) |
| **Classification Taxonomy** | **46 classes / 21 categories** | `ThreatClassifier` (`0–5` threat scoring: `NORMAL`, `SUSPICIOUS`, `HIGH RISK`) |
| **Automated Test Suite** | **54 / 54 passing** (`0.576s`) | `python -m unittest discover -s tests` |

---

## 🗂️ Project Structure

```text
AEGISv1/
├── api/                         # FastAPI Backend & WebSocket Server
│   ├── main.py                  # App entry, incidents, stats, settings, dossiers, SPA serving
│   ├── live_routes.py           # Multi-camera start/stop, MJPEG feeds, snapshots, preview frames
│   ├── video_routes.py          # Video upload, async analysis jobs, annotated streaming
│   ├── zone_routes.py           # Polygon zone & virtual tripwire CRUD
│   ├── redis_listener.py        # Redis Pub/Sub + local queue WebSocket broadcaster
│   └── websocket_manager.py     # Active WebSocket client pool
├── src/                         # Core Computer Vision & Intelligence Engine
│   ├── pose_analyzer.py         # 17-keypoint posture & biomechanical cue extractor
│   ├── activity_analyzer.py     # Spatial-anchor loitering decay, velocity, falls, erratic pacing
│   ├── object_detector.py       # Base COCO + optional custom weights (bags, weapons, vehicles)
│   ├── hazard_detector.py       # Flicker-verified fire, smoke & vehicle accident detector
│   ├── interaction_analyzer.py  # Fight, assault, chase, robbery, pickpocketing, bag tracking
│   ├── zone_manager.py          # Ray-casting PIP zones, directional tripwires, hot-reload
│   ├── contextual_threat_engine.py # Context-aware threat fusion matrix
│   ├── threat_classifier.py     # 46-class threat score & category mapper
│   ├── temporal_event_manager.py# Event smoothing & duration tracking
│   ├── event_chain_manager.py   # Multi-stage security narrative sequencer
│   ├── evidence_packager.py     # Rolling frame buffer, MP4 clips, HTML/JSON dossiers
│   ├── live_tracker.py          # Multi-threaded CameraWorker & LiveTrackerService
│   ├── video_processor.py       # Batch video pipeline & H.264 annotated export
│   ├── video_job_manager.py     # ThreadPool job manager with crash recovery
│   ├── alert_manager.py         # Cooldown-gated alert & evidence snapshot generator
│   ├── incident_manager.py      # Incident JSON persistence
│   ├── event_bus.py             # Redis Pub/Sub with standalone in-memory fallback
│   └── settings_manager.py      # Persistent runtime configuration (data/settings.json)
├── frontend/                    # React 19 + Vite Dashboard
│   ├── pages/                   # LiveDetection, VideoAnalysis, Incidents, Analytics, Settings
│   ├── components/              # Header, Sidebar, Icon, ZoneCanvasEditor
│   └── src/                     # App router, API client, classification metadata & CSS
├── training/                    # Google Colab T4 Custom Model Training Kit (Path A)
│   ├── AEGIS_Custom_YOLOv8_Training.ipynb
│   └── README_TRAINING.md
├── tests/                       # 54 automated unit & scenario tests
├── Dockerfile                   # Multi-stage production container (React + FastAPI + OpenCV)
├── docker-compose.yml           # Unified AEGIS + Redis stack
├── start_aegis.ps1              # One-click Windows launcher (Production or -Dev mode)
├── cleanup_demo.ps1             # Pre-demo workspace cleaner
└── requirements.txt             # Python dependencies
```

---

## 🚀 Quick Start

### Option 1: One-Click Windows Launcher (Recommended for Local Demo)

```powershell
# 1. Create & activate virtual environment
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt

# 2. Install frontend dependencies
cd frontend
npm install
cd ..

# 3. Launch unified production server at http://127.0.0.1:8000
.\start_aegis.ps1

# Or run separate Backend (8000) + Vite HMR Dev Server (5173):
.\start_aegis.ps1 -Dev
```

### Option 2: Manual Setup (Cross-Platform)

```bash
# Terminal 1 — Backend API (FastAPI)
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend Dashboard (Vite)
cd frontend && npm run dev
```

- **Dashboard (Dev):** `http://localhost:5173`
- **Unified Production UI:** `http://127.0.0.1:8000`
- **Interactive API Docs:** `http://127.0.0.1:8000/docs`

> **Note on Redis:** Redis is optional. If a local Redis server is running on `localhost:6379`, AEGIS uses Redis Pub/Sub; if not, `EventBus` automatically switches to its built-in in-memory queue so WebSocket alerts still work out of the box.

### Option 3: Docker Compose

```bash
docker compose up --build
```
Serves AEGIS + Redis on `http://localhost:8000` with persistent volumes for `data/`, `evidence/`, and `video_uploads/`.

---

## 🎯 Custom Security Model Training (Optional Accuracy Upgrade)

AEGIS ships ready to run with `yolov8n-pose.pt` + `yolov8n.pt`. To detect specialized CCTV targets natively (such as **firearms/pistols**, **knives**, **fire**, **smoke**, and **custom bag/package styles**):

1. Open [`training/AEGIS_Custom_YOLOv8_Training.ipynb`](training/AEGIS_Custom_YOLOv8_Training.ipynb) in Google Colab (`T4 GPU`).
2. Follow [`training/README_TRAINING.md`](training/README_TRAINING.md) to train and export `aegis_custom.pt`.
3. Place the weights at `models/aegis_custom.pt` — `SecurityObjectDetector` detects and loads it automatically.

---

## 🔌 Core API Reference

| Category | Endpoints |
| :--- | :--- |
| **System & Settings** | `GET /api/health`, `GET /api/system/status`, `GET /api/settings`, `PUT /api/settings` |
| **Live Cameras** | `GET /api/live/cameras`, `POST /api/live/start`, `POST /api/live/stop`, `GET /api/live/feed/{camera_id}`, `GET /api/live/snapshot/{camera_id}`, `GET /api/live/preview-frame/{camera_id}` |
| **Video Analysis** | `POST /api/video/upload`, `POST /api/video/analyze/{video_id}`, `POST /api/video/analyze-sample`, `GET /api/video/jobs/{job_id}`, `GET /api/video/stream/{video_id}`, `GET /api/video/stream-annotated/{video_id}`, `GET /api/video/preview-frame/{video_id}` |
| **Spatial Zones** | `GET /api/zones`, `POST /api/zones`, `DELETE /api/zones/{zone_id}`, `GET /api/zones/tripwires`, `POST /api/zones/tripwires`, `DELETE /api/zones/tripwires/{tripwire_id}`, `DELETE /api/zones/clear/all`, `POST /api/zones/reset-defaults` |
| **Incidents & Forensics** | `GET /api/incidents`, `PATCH /api/incidents/{index}/status`, `DELETE /api/incidents`, `GET /api/stats`, `GET /api/incidents/{alert_id}/dossier`, `GET /api/incidents/{alert_id}/dossier/html`, `WS /ws/alerts` |

---

## 🧪 Verification & Pre-Demo Maintenance

```powershell
# Run all 54 automated backend tests
.\venv\Scripts\python.exe -m unittest discover -s tests

# Lint & build frontend
cd frontend && npm run lint && npm run build

# Clear old test incidents, uploads & evidence before a live presentation
.\cleanup_demo.ps1
```

---

## 🛠️ Tech Stack

- **AI / Computer Vision:** Python 3.10+, Ultralytics YOLOv8 (`yolov8n-pose.pt`, `yolov8n.pt`), ByteTrack, OpenCV, PyTorch, NumPy
- **Backend & Messaging:** FastAPI, Uvicorn, Pydantic, Redis Pub/Sub (with in-memory fallback), WebSockets
- **Frontend:** React 19, Vite 8, React Router DOM 7, SVG Interactive Zone Canvas, Vanilla CSS Dark Surveillance UI
- **Deployment:** Docker, Docker Compose, FFmpeg (`libx264` H.264 remuxing), PowerShell Launchers
