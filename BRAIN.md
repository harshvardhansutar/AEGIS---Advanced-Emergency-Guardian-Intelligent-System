# 🧠 AEGIS AI — Project Brain & Master Architecture Document

> **Single Source of Truth** for AEGIS (AI-Based Intelligent Surveillance & Threat Detection System).  
> **Purpose:** Read this document whenever onboarding a new developer, migrating to a new machine, or starting a fresh AI assistant session.
> 
> 🚨 **MANDATORY PROTOCOL FOR ALL AI ASSISTANTS:**
> **You MUST update this `BRAIN.md` file after EVERY task or architectural change.** Whenever you add an endpoint, modify an algorithm, adjust thresholds, add a test, or alter directory files, immediately reflect those changes in this document. Never leave this file stale.

---

## 1. Executive Summary & Vision

**AEGIS** is an enterprise-grade AI video surveillance and activity reasoning platform. It moves beyond raw object detection by combining **spatial-temporal tracking**, **human pose/posture estimation (17 keypoints)**, and **threat classification heuristics** to detect real-world physical security events in real-time.

### Primary Capabilities
- **Live Camera / RTSP Surveillance:** Real-time ingestion via OpenCV (`cv2.CAP_DSHOW` on Windows) with real-time HUD overlays, FPS metrics, and thread-safe streaming.
- **Offline Video Analysis:** Multi-worker batch upload, processing, and H.264-compatible annotated video export.
- **Pose & Posture Recognition:** Differentiates sitting, standing, crouching, falling/lying down, and hands-raised gestures using skeletal joints.
- **Defensible Loitering Engine:** Uses spatial anchors with graceful decay and lingering memory—never abruptly resetting timers on minor weight shifts.
- **Incident Dispatch & Dashboard:** Redis pub/sub (`aegis_alerts`) with WebSocket streaming to a React/Vite web dashboard.

---

## 2. System Architecture & Tech Stack

```mermaid
graph TD
    A[Video Source: RTSP / Webcam / MP4] --> B[YOLOv8 Pose Engine: yolov8n-pose.pt]
    B --> C[ByteTrack Multi-Object Tracking]
    C --> D[PoseAnalyzer: 17 Keypoint Geometry]
    C --> E[ActivityAnalyzer: Spatial Anchors & Temporal Tracking]
    D --> E
    E --> F[ThreatClassifier: Threat Scores 0-5]
    F --> G[IncidentDecision: High Risk / Suspicious / Normal]
    G --> H[TemporalEventManager: Event Smoothing]
    H --> I[IncidentManager: JSON Storage & Evidence Capture]
    H --> J[EventBus: Redis Pub/Sub aegis_alerts]
    J --> K[RedisAlertListener: Async Background Worker]
    K --> L[WebSocketManager: Broadcast to Clients]
    L --> M[React Frontend Dashboard]
```

### Technology Matrix
- **Core Backend:** Python 3.10+, FastAPI, Uvicorn, asyncio
- **Vision & ML:** Ultralytics YOLO (`yolov8n-pose.pt` / `yolov8n.pt`), OpenCV (`opencv-python`), PyTorch
- **Tracking:** ByteTrack (`bytetrack.yaml`) via Ultralytics
- **Message Broker:** Redis (Pub/Sub on channel `aegis_alerts`)
- **Frontend:** React 19, Vite 8, React Router DOM 7, Vanilla CSS design system
- **Storage:** Local JSON ledger (`data/incidents.json`), local video store (`video_uploads/`), evidence crops (`evidence/`)

---

## 3. Core Intelligence & Reasoning (The "Brain")

### 3.1 Posture & Threat Activity Hierarchy

| Activity / Posture | Threat Level | Score | Primary Detection Mechanism |
| :--- | :--- | :---: | :--- |
| **`FALL_DETECTED` / `LYING_DOWN`** | **`HIGH RISK`** | **5** | Torso angle horizontal ($\Delta x > 1.15 \Delta y$) and $H/W < 1.15$ |
| **`LOITERING`** | **`HIGH RISK`** | **4** | Upright person in spatial anchor vicinity for $\ge 10.0\text{s}$ |
| **`CROWD`** | **`HIGH RISK`** | **4** | $\ge 3$ persons clustered within $150\text{px}$ Euclidean radius |
| **`HANDS_RAISED`** | **`SUSPICIOUS`** | **3** | Both wrists elevated above shoulders/head ($y_{\text{wrist}} < y_{\text{shoulder}} - 12\text{px}$) |
| **`RUNNING`** | **`SUSPICIOUS`** | **2** | Speed ratio $\ge 1.6 \times \text{body height/s}$ or velocity $\ge 240\text{px/s}$ over $\ge 4$ frames |
| **`CROUCHING`** | **`SUSPICIOUS`** | **2** | Torso upright, hip-ankle vertical span $< 0.45 \times \text{height}$, $H/W < 1.60$ for $\ge 2.0\text{s}$ |
| **`PROLONGED_SITTING`** | **`NORMAL`** | **1** | Seated posture maintained in place for extended durations |
| **`SITTING`** | **`NORMAL`** | **0** | Horizontal thigh vector ($\Delta y_{\text{thigh}} < 0.45 \Delta y_{\text{torso}}$) or $H/W < 2.25$ |
| **`STANDING`** | **`NORMAL`** | **0** | Upright vertical torso and extended legs ($H/W \ge 2.25$) |
| **`WALKING`** | **`NORMAL`** | **0** | Active spatial transit breaking vicinity radius |
| **`NORMAL`** | **`NORMAL`** | **0** | Default baseline |

---

### 3.2 The Loitering Reasoning Engine (V1.2)

Earlier iterations suffered from two classic surveillance bugs:
1. **False Positives on Seated People:** People sitting on benches/ledges were flagged as loitering because they were stationary.
2. **Timer Zeroing on Minor Body Movement:** When a loitering target swayed 7 pixels or shifted weight, instantaneous speed spiked, wiping the stationary timer to 0 and turning the bounding box green.

#### How AEGIS Solved Both Issues:
1. **Sitting vs. Standing Bifurcation:**
   - `PoseAnalyzer` inspects the 17 skeletal joints. If hips and knees are vertically level ($\Delta y_{\text{thigh}}$ is small while thigh extends horizontally), or the aspect ratio is $< 2.25$, posture is **`SITTING`**.
   - `ThreatClassifier` assigns `SITTING` a score of **0 (`NORMAL`)** with green bounding boxes and 0 alerts.
2. **Spatial Anchors & Graceful Timer Decay:**
   - Each target is assigned a spatial anchor centered at their feet.
   - **Local Vicinity Radius:** $1.6 \times \text{body height}$.
   - When a person shifts slightly in place ($< 1.6 \times \text{height}$), the stationary duration **decays smoothly** (`timer_decay_rate = 1.0 s/s`) instead of dropping to zero.
   - If a person has been loitering for 14 seconds and shifts for 1.5 seconds, their timer decays to $12.5\text{s}$. Since $12.5\text{s} \ge 10\text{s}$, **they remain continuously in `LOITERING`**.
3. **Loitering Memory (`was_loitering`) & Fast Re-Trigger:**
   - Once a target triggers `LOITERING`, `was_loitering[track_id] = True`.
   - If they take a few steps and stop again, the re-trigger threshold is only **$3.0\text{s}$** (`retrigger_loitering_time`) rather than a brand-new 10-second wait.
   - Only continuous walking away across the scene for $> 3.5\text{s}$ or exiting the camera field resets the memory.
4. **HUD Badge Separation:**
   - AEGIS **never** displays `LOITERING 81%` (which misleadingly implies 81% loitering confidence).
   - HUD badges cleanly separate:
     - Target ID: `ID:5`
     - Activity Status: `[LOITERING]` or `[SITTING]` or `[WALKING]`
     - Duration: `14.2s`
     - YOLO Detection Confidence: `95%`
     - *Format:* `ID:5 [LOITERING] 14.2s | 95%`

---

## 4. Repository & File Directory Map

```
AEGISv1/
├── BRAIN.md                     # <-- YOU ARE HERE: Master architectural brain
├── requirements.txt             # Pinned Python package dependencies
├── yolov8n-pose.pt              # YOLOv8 Nano Pose weights (17 keypoints, 6.5 MB)
├── yolov8n.pt                   # YOLOv8 Nano Detection weights (fallback)
├── test_video.mp4               # Reference video clip for verification
│
├── api/                         # FastAPI Backend
│   ├── main.py                  # App entry point, lifecycle events, incident CRUD, stats
│   ├── live_routes.py           # Start/stop live streams, /snapshot, /stream endpoints
│   ├── video_routes.py          # Video upload, async background jobs, download endpoints
│   ├── redis_listener.py        # Background asyncio listener reading aegis_alerts
│   └── websocket_manager.py     # Thread-safe WebSocket connection pool
│
├── src/                         # Core Intelligence & Computer Vision Modules
│   ├── pose_analyzer.py         # Skeletal keypoint geometry (falls, hands-up, sitting, crouching)
│   ├── activity_analyzer.py     # Spatial anchors, graceful decay, velocity, crowd clustering
│   ├── threat_classifier.py     # Threat matrix (scores 0-5, NORMAL/SUSPICIOUS/HIGH RISK)
│   ├── incident_decision.py     # Evaluates threat scores against incident criteria
│   ├── temporal_event_manager.py# Smooths flickering states and manages active event lifetimes
│   ├── incident_manager.py      # Persists incidents to data/incidents.json
│   ├── alert_manager.py         # Generates alert cards with crop evidence snapshots
│   ├── event_bus.py             # Publishes alerts to Redis channel 'aegis_alerts'
│   ├── live_tracker.py          # Real-time multi-threaded camera ingestion & HUD drawing
│   ├── video_processor.py       # Full-video tracking pipeline with MP4 writer & HUD overlay
│   ├── video_job_manager.py     # ThreadPool job executor for video uploads
│   └── detection.py             # Standalone frame detector (legacy utility)
│
├── frontend/                    # Modern React 19 + Vite Dashboard
│   ├── package.json             # Frontend NPM scripts & dependencies
│   ├── vite.config.js           # Vite build & proxy config
│   ├── src/                     # React application root
│   │   ├── App.jsx              # Navigation routes & layout shell
│   │   ├── api.js               # Centralized fetch wrapper for backend endpoints
│   │   └── index.css            # Dark-mode surveillance design tokens & styles
│   ├── pages/                   # Top-level Dashboard Views
│   │   ├── LiveDetection.jsx    # Real-time surveillance camera HUD & control panel
│   │   ├── VideoAnalysis.jsx    # Drag-and-drop video upload, job progress & playback
│   │   ├── Incidents.jsx        # Security incident feed, filters, and resolution flow
│   │   ├── Analytics.jsx        # Statistical breakdown of threat levels & activities
│   │   └── Settings.jsx         # System thresholds & camera configuration
│   └── components/              # Shared UI components (Header, Sidebar, Icon)
│
├── data/                        # Persistent Data Store
│   └── incidents.json           # Array of recorded security incidents
│
├── evidence/                    # Cropped image snapshots of high-risk security incidents
├── video_uploads/               # Uploaded raw MP4s and temporary files
├── annotated/                   # Exported annotated videos with tracking HUD
└── tests/                       # Automated Test Suites
    ├── test_v1_1_scenarios.py   # 7 Unit tests: walking toward cam, sideways, running, jitter
    └── test_v1_2_posture_and_loitering_decay.py # 4 Unit tests: timer decay, fast retrigger, pose
```

---

## 5. Setup & Installation on a New System

### Step 1: System Prerequisites
- **Python:** 3.10 or 3.11 recommended (64-bit).
- **Node.js:** v18+ with `npm`.
- **Redis Server:** Redis installed and running locally on port `6379`.
  - *Windows:* Run Redis via WSL (`sudo service redis-server start`) or native Windows Redis port.
  - *Linux/macOS:* `sudo systemctl start redis` or `brew services start redis`.

### Step 2: Python Backend Setup
```powershell
# In project root: AEGISv1/
python -m venv venv

# Activate Virtual Environment:
# On Windows:
.\venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate

# Install dependencies:
pip install -r requirements.txt
```

### Step 3: Verify Weights
Ensure `yolov8n-pose.pt` is in the project root. If missing, download it via:
```powershell
python -c "from ultralytics import YOLO; YOLO('yolov8n-pose.pt')"
```

### Step 4: Run the Test Suite
Confirm all 15 automated test cases pass:
```powershell
python -m unittest discover -s tests
```
*(Expected output: `Ran 15 tests ... OK`)*

### Step 5: Frontend Setup
```powershell
cd frontend
npm install
cd ..
```

---

## 6. How to Run AEGIS

Always run the backend and frontend in two separate terminals.

### Terminal 1: Backend API
```powershell
# Make sure virtualenv is activated
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```
- API Docs: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/`

### Terminal 2: Frontend Dashboard
```powershell
cd frontend
npm run dev
```
- Web Dashboard: `http://localhost:5173/`

---

## 7. API Reference & Contract

### Incident Management
- `GET /api/incidents` — List all logged security incidents.
- `GET /api/incidents/{alert_id}` — Get details for a specific alert.
- `PATCH /api/incidents/{incident_index}/status` — Update incident status (`PENDING`, `REVIEWED`, `RESOLVED`, `CRITICAL`).
- `DELETE /api/incidents` — Clear all incidents and reset dashboard metrics.
- `GET /api/stats` — High-level metrics (total, pending, reviewed, resolved, high-risk counts).

### Live Tracking Engine
- `POST /api/live/start` — Start tracking (`{"source": 0, "camera_id": "CAM_01"}`).
- `POST /api/live/stop` — Stop live stream and release camera.
- `GET /api/live/status` — Live status (`is_running`, `fps`, `current_tracks_count`).
- `GET /api/live/snapshot` — Current annotated JPEG frame.
- `GET /api/live/stream` — Multipart MJPEG stream for `<img>` tags.

### Video Analysis (File Processing)
- `POST /api/video/upload` — Upload video (`multipart/form-data`). Returns `video_id`.
- `POST /api/video/process/{video_id}` — Enqueue video for tracking & annotation.
- `GET /api/video/status/{video_id}` — Polling endpoint for progress (`progress_percent`, `status`).
- `GET /api/video/results/{video_id}` — Full summary report (events, duration, people count).
- `GET /api/video/download/{video_id}` — Download final annotated `.mp4` video.

### Spatial Intelligence & Operator Zones
- `GET /api/zones` — List all defined polygon zones.
- `POST /api/zones` — Create or update a polygon zone (`zone_id`, `name`, `zone_type`, `polygon`, `dwell_threshold`).
- `DELETE /api/zones/{zone_id}` — Remove a spatial zone.
- `GET /api/zones/tripwires` — List all virtual tripwires.
- `POST /api/zones/tripwires` — Create or update a virtual tripwire (`tripwire_id`, `start_point`, `end_point`, `direction`).
- `DELETE /api/zones/tripwires/{tripwire_id}` — Remove a tripwire.
- `POST /api/zones/reset-defaults` — Reset zones to standard factory defaults.

### WebSocket Alert Feed
- `WS /ws/alerts` — Real-time event push stream connected directly to Redis alert listener.

---

## 8. Important Engineering Rules & Guidelines

1. **Port 8000 Exclusivity:** Always check whether a process is running on port 8000 before starting `uvicorn`. If port collision occurs (`[Errno 10048]`), identify the PID and terminate the stale process cleanly.
2. **Windows Camera Backend:** Always specify `cv2.CAP_DSHOW` when opening integer camera sources (`0`, `1`) on Windows. The default MSMF backend can hang for 60–90 seconds during DirectShow handshakes.
3. **Never Zero Stationary Timers Abruptly:** Any new activity heuristic must use decay and spatial hysteresis. Real humans shift posture; surveillance must evaluate lingering presence over space, not single-frame pixel changes.
4. **Clean Decoupled Crowd Logic:** `detect_crowd` operates across target pairs. A single individual must never be marked as a `CROWD` incident.
5. **Always Preserve Automated Tests:** After any modification to `src/activity_analyzer.py`, `src/pose_analyzer.py`, or `src/threat_classifier.py`, run `python -m unittest discover -s tests` to ensure zero regressions.

---

## 9. Version History & Evolutionary Changelog

*AI Assistants & Maintainers: Record any future architectural or algorithmic changes here.*

### **v2.9 (Current) — Path A Custom Model Support, Passerby-Safe Bag Tracking & Demo Polish**
- **Passerby-Safe Abandoned Bag Tracking & 2-Stage Alerts:**
  - Updated [`InteractionAnalyzer.evaluate_unattended_objects()`](file:///p:/@Python%20Oriented/AEGISv1/src/interaction_analyzer.py) so passersby walking past a stationary bag do not reset its unattended timer (only original owner return or physical movement resets it), and added early `BAG_LEFT_BEHIND` (`SUSPICIOUS`, 2s) escalation before `UNATTENDED_OBJECT` (`HIGH RISK`, 5s).
- **Path A Custom YOLOv8 Model Integration & Training Kit:**
  - Upgraded [`SecurityObjectDetector`](file:///p:/@Python%20Oriented/AEGISv1/src/object_detector.py) to auto-load `models/aegis_custom.pt` alongside `yolov8n.pt`, map custom classes (`gun`, `pistol`, `knife`, `fire`, `smoke`, `bag`), and emit direct YOLO `FIRE_DETECTED` / `SMOKE_DETECTED` via `evaluate_custom_hazards()`.
  - Added [`training/AEGIS_Custom_YOLOv8_Training.ipynb`](file:///p:/@Python%20Oriented/AEGISv1/training/AEGIS_Custom_YOLOv8_Training.ipynb) and [`training/README_TRAINING.md`](file:///p:/@Python%20Oriented/AEGISv1/training/README_TRAINING.md) for Google Colab T4 training.
- **Jury Demo Reliability:**
  - Added automatic stuck-job recovery on startup in [`VideoJobManager`](file:///p:/@Python%20Oriented/AEGISv1/src/video_job_manager.py), wired confidence & frame-skip sliders from [`VideoAnalysis.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/VideoAnalysis.jsx) into `POST /api/video/analyze/{video_id}`, tuned live camera object detection to `imgsz=640`/`interval=4` for smoother CPU FPS, resolved all ESLint errors, and added [`cleanup_demo.ps1`](file:///p:/@Python%20Oriented/AEGISv1/cleanup_demo.ps1).

### **v2.8 — High-Recall Bag Detection, Settings Persistence & Deployment Packaging**
- **Bag / Luggage Recall & ID Persistence ([`SecurityObjectDetector`](file:///p:/@Python%20Oriented/AEGISv1/src/object_detector.py)):**
  - Upgraded inference to `imgsz=960` with class-specific confidence thresholds (`0.16` for luggage `backpack`/`handbag`/`suitcase`, `0.28` for vehicles, `0.40` for weapons) and persistent `_object_memory` (`missing_ttl_cycles=4`) across `backpack`/`handbag`/`suitcase` label flickers so abandoned bag timers don't reset.
  - Lowered YOLO-Pose tracking `conf` from `0.35` to `0.28` in [`VideoProcessor`](file:///p:/@Python%20Oriented/AEGISv1/src/video_processor.py) and [`CameraWorker`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py), and highlighted abandoned bags in red (`ABANDONED <BAG>!`) on annotated frames.
- **Standalone / Redis-Optional Alert Bus ([`EventBus`](file:///p:/@Python%20Oriented/AEGISv1/src/event_bus.py), [`RedisAlertListener`](file:///p:/@Python%20Oriented/AEGISv1/api/redis_listener.py)):**
  - Added automatic thread-safe in-process queue fallback so `/ws/alerts` and live incident notifications work even when Redis is offline.
- **Runtime Settings & Unified Deployment:**
  - Created [`SettingsManager`](file:///p:/@Python%20Oriented/AEGISv1/src/settings_manager.py) (`data/settings.json`) and wired `GET /api/settings` and `PUT /api/settings` in [`api/main.py`](file:///p:/@Python%20Oriented/AEGISv1/api/main.py) and [`Settings.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Settings.jsx).
  - Added production SPA static serving from `frontend/dist` in [`api/main.py`](file:///p:/@Python%20Oriented/AEGISv1/api/main.py), relative API/WebSocket support in [`api.js`](file:///p:/@Python%20Oriented/AEGISv1/frontend/src/api.js), [`Dockerfile`](file:///p:/@Python%20Oriented/AEGISv1/Dockerfile), [`docker-compose.yml`](file:///p:/@Python%20Oriented/AEGISv1/docker-compose.yml), [`start_aegis.ps1`](file:///p:/@Python%20Oriented/AEGISv1/start_aegis.ps1), and [`.env.example`](file:///p:/@Python%20Oriented/AEGISv1/.env.example).

### **v2.7 — Hazard/Accident Detection, Zone Reliability & Sorted UI**
- **Environmental Hazards, Accidents & Medical Escalation:**
  - Created [`HazardDetector`](file:///p:/@Python%20Oriented/AEGISv1/src/hazard_detector.py) detecting flickering **`FIRE_DETECTED`** (HSV + YCrCb + temporal flicker check to reject static red objects), **`SMOKE_DETECTED`**, and vehicle/pedestrian **`ACCIDENT_DETECTED`**.
  - Added **`UNCONSCIOUS_FALL`** escalation in [`ActivityAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/activity_analyzer.py) when a fallen person remains motionless for `>= 5.0s`.
- **Eliminated Fight False Positives & Improved Bag/Theft Detection:**
  - Tightened [`InteractionAnalyzer._evaluate_fight_pair()`](file:///p:/@Python%20Oriented/AEGISv1/src/interaction_analyzer.py) to require relative-velocity reversals (`reversals >= 2`) or strong skeletal strikes (`wrist_speed_ratio >= 2.6`), preventing close walking/standing people from triggering `FIGHT_DETECTION`.
  - Added a `2.5s` missing-frame grace period + scale-adaptive abandon radius for `UNATTENDED_OBJECT` (abandoned bags) and **`THEFT_ATTEMPT`** detection when a non-owner tampers with an unattended bag.
- **Zone Engine & Editor Fixes:**
  - [`ZoneManager`](file:///p:/@Python%20Oriented/AEGISv1/src/zone_manager.py) now hot-reloads `zones.json` inside `evaluate_target()` using `(st_mtime_ns, st_size)`.
  - Added `/api/live/preview-frame/{camera_id}`, `/api/video/preview-frame/{video_id}`, and `DELETE /api/zones/clear/all`.
  - Fixed [`ZoneCanvasEditor.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/components/ZoneCanvasEditor.jsx) aspect-locked SVG overlay alignment and item selection IDs (`zone_id` / `tripwire_id`), and integrated Zone Editor into [`VideoAnalysis.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/VideoAnalysis.jsx).
- **UI Simplification & Sorting:** Added shared [`classificationMeta.js`](file:///p:/@Python%20Oriented/AEGISv1/frontend/src/classificationMeta.js), category filters & sorting across [`Incidents.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Incidents.jsx), [`VideoAnalysis.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/VideoAnalysis.jsx), [`LiveDetection.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/LiveDetection.jsx), [`Analytics.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Analytics.jsx), and wired global search in [`Header.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/components/Header.jsx).

### **v2.6 — Accuracy Calibration, Biomechanical Actions & Expanded Crime Taxonomy**
- **Bug Fixes & Accuracy Calibration:**
  1. [`ThreatClassifier`](file:///p:/@Python%20Oriented/AEGISv1/src/threat_classifier.py): Fixed missing mappings for `FALL_DETECTED`, `LYING_DOWN`, `HANDS_RAISED`, `CROUCHING`, and V2 situational classes (previously defaulting to score `0`/`NORMAL`), and expanded taxonomy to 38+ activity/crime classes with `category` metadata (`VIOLENCE`, `WEAPON`, `THEFT`, `ROBBERY`, `TRESPASS`, `PERIMETER`, `VANDALISM`, `MEDICAL`, `DISTRESS`, `CROWD`, `SUSPICIOUS_OBJECT`, `BEHAVIORAL`).
  2. [`PoseAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/pose_analyzer.py): Fixed occluded `(0, 0)` keypoint midpoint corruption using confidence-filtered `_valid_pt` / `_safe_midpoint` helpers, added knee-angle crouch detection, scale-normalized wrist elevation, and extracted biomechanical cues (`arm_extension_ratio`, `high_kick`, `single_hand_raised`, `wrists`, `ankles`).
  3. [`ActivityAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/activity_analyzer.py): Added geometry-only fall-glitch confirmation (requiring 3 frames or sudden vertical drop), scale-normalized running detection for distant subjects (`speed_ratio >= 1.6` with `105 px/s` floor), adaptive scale-aware crowd clustering (`CROWD` vs `CROWD_PANIC`), and new temporal action detectors (`AGGRESSIVE_POSTURE`, `SUSPICIOUS_TAMPERING`, `ERRATIC_BEHAVIOR`).
  4. [`LiveTrackerService`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py): Replaced hardcoded `dt=0.04` with real wall-clock `dt_real` so live loitering/dwell timers match real time regardless of CPU FPS, and wired `CROWD` / `CROWD_PANIC` and standalone object/weapon/vehicle alerts into live incident generation.
- **Dual-Model Object, Weapon & Vehicle Detection:**
  - Created [`SecurityObjectDetector`](file:///p:/@Python%20Oriented/AEGISv1/src/object_detector.py) using `yolov8n.pt` every 3 frames alongside `yolov8n-pose.pt` to detect weapons (`knife`, `scissors`, `baseball bat`), luggage (`backpack`, `handbag`, `suitcase`), and vehicles (`car`, `motorcycle`, `bicycle`, `bus`, `truck`) with spatial ID persistence and `evaluate_vehicle_intrusions()`.
- **Expanded Relational Crimes & Narratives:**
  - Upgraded [`InteractionAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/interaction_analyzer.py) with scale-aware fight proximity + skeletal strike detection (`FIGHT_DETECTION`, `ASSAULT_STRIKE`), coercive hold-up (`ROBBERY_THREAT`), stealth reach (`PICKPOCKETING`), bag snatching (`BAG_SNATCHING`), and weapon association (`ARMED_THREAT`, `WEAPON_DETECTED`).
  - Updated [`ContextualThreatEngine`](file:///p:/@Python%20Oriented/AEGISv1/src/contextual_threat_engine.py) to preserve critical interaction/crime labels inside restricted/danger zones, and added `ARMED_ROBBERY_INCIDENT`, `THEFT_AND_FLIGHT`, and `VIOLENT_ASSAULT_ESCALATION` narratives in [`EventChainManager`](file:///p:/@Python%20Oriented/AEGISv1/src/event_chain_manager.py).
- **Automated Test Suite:** Added `tests/test_v2_6_accuracy_and_crimes.py` expanding test coverage to **48 passing unit tests**.

### **v2.5 — Multi-Camera Matrix & Stream Switcher**
- **Concurrent Multi-Camera Architecture:** Refactored [`LiveTrackerService`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py) into an extensible multi-worker engine featuring [`CameraWorker`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py):
  1. Independent camera threads: Each camera (`CAM_01` to `CAM_04` + dynamic cameras) manages its own video capture loop, isolated ByteTrack tracking state, and HUD rendering.
  2. Independent threat evaluation: Each camera runs localized spatial zones, interaction analysis, and event chain sequencing with real-time `active_threat_level` and `active_threat_activity` telemetry.
  3. Dynamic hot-switching: Per-camera stream switching across webcams (`0`, `1`), video files (`test_video.mp4`), and RTSP network streams.
  4. Per-camera zone HUD overlays: Integrated `zone_manager.draw_zones()` directly into each camera's live annotated feed.
- **REST Multi-Camera Endpoints:** Updated [`api/live_routes.py`](file:///p:/@Python%20Oriented/AEGISv1/api/live_routes.py):
  - `GET /api/live/cameras`: Lists all configured cameras with running state, FPS, track count, and active threat status.
  - `POST /api/live/start`: Starts tracking on a specific camera with custom source.
  - `POST /api/live/stop`: Stops a specific camera or all cameras (`camera_id="all"`).
  - `GET /api/live/feed/{camera_id}`: Streams dedicated MJPEG video feed for that camera.
  - `GET /api/live/snapshot/{camera_id}`: Retrieves latest JPEG snapshot for that camera.
- **Frontend Multi-Camera Surveillance Matrix:** Overhauled [`LiveDetection.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/LiveDetection.jsx) and [`index.css`](file:///p:/@Python%20Oriented/AEGISv1/frontend/src/index.css):
  - **View Mode Toggle:** Switch seamlessly between **🔲 Focus (1x1)** single camera and **▦ Matrix (2x2)** command grid.
  - **2x2 Matrix Command Grid:** 4 concurrent camera tiles with live HUD status badges (`● LIVE`, `STANDBY`, `⚠️ HIGH RISK`, `⚠️ SUSPICIOUS`), real-time track counters, individual start/stop controls, and pulsating threat border indicators.
  - **Single Camera Focus Switcher:** Tab bar to switch between `CAM_01`, `CAM_02`, `CAM_03`, and `CAM_04` with full source configuration and per-camera Zone Editor modal integration.
- **Automated Test Suite:** Created `tests/test_v2_multi_camera_matrix.py` expanding test coverage to **38 passing unit tests** with 0 regressions.

### **v2.4 — Evidence Packages & Visual Dossier Engine (USP #5)**
- **Forensic Evidence Engine:** Implemented [`EvidencePackager`](file:///p:/@Python%20Oriented/AEGISv1/src/evidence_packager.py) featuring:
  1. `FrameRingBuffer`: Thread-safe rolling ring buffer capturing continuous pre-event surveillance footage (3.0s window).
  2. Automated MP4 Clip Compilation: Compiles buffered pre-event and post-event frames into forensic evidence clips stored in `evidence/clips/`.
  3. Standalone Cyber-Surveillance HTML Dossier: Produces self-contained, printable dark-themed intelligence reports featuring HUD metadata cards, XAI justification lists, multi-stage narrative steppers, keyframe snapshots, and cryptographic audit seals with `@media print` support.
  4. Structured JSON Manifests: Exports forensic metadata packets stored in `evidence/dossiers/`.
- **Live Pipeline Ring Buffer:** Wired `EvidencePackager` into [`LiveTrackerService`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py) with automatic pre-event caching on every frame and automatic dossier and video clip archiving upon security incident generation.
- **REST Endpoints for Forensic Retrieval:**
  - `GET /api/incidents/{alert_id}/dossier`: Returns structured forensic JSON manifest.
  - `GET /api/incidents/{alert_id}/dossier/html`: Serves standalone printable HTML dossier.
  - `GET /api/evidence/clips/{filename}`: Streams recorded MP4 evidence clips.
  - `GET /api/evidence/dossiers/{filename}`: Serves dossier assets with traversal protection.
- **Frontend Forensic Dossier Button:** Added dedicated "Forensic Dossier" action button in [`Incidents.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Incidents.jsx) and API bindings in [`frontend/src/api.js`](file:///p:/@Python%20Oriented/AEGISv1/frontend/src/api.js) for one-click audit and printing.
- **Automated Test Suite:** Created `tests/test_v2_evidence_packager.py` expanding test coverage to **33 passing unit tests** with 0 regressions.

### **v2.3 — Temporal Event Chains & Narrative Sequencer (USP #4)**
- **Narrative Sequencer Engine:** Implemented [`EventChainManager`](file:///p:/@Python%20Oriented/AEGISv1/src/event_chain_manager.py) tracking multi-stage temporal progression across a sliding 60-second window to synthesize cohesive incident narratives.
- **Narrative Archetypes Recognized:**
  1. `UNAUTHORIZED_ACCESS_AND_ESCAPE`: Initial restricted zone intrusion $\to$ high-speed evasion sprint towards boundary.
  2. `COVERT_CASING_AND_TAMPERING`: Surveillance loitering / prolonged sitting $\to$ sudden crouching / physical tampering.
  3. `PURSUIT_AND_VIOLENT_ALTERCATION`: Directional pursuit $\to$ close-contact physical combat between targets.
  4. `MEDICAL_DISTRESS_COLLAPSE`: Distress posturing (hands raised / crouching) $\to$ acute ground collapse.
  5. `SUSPICIOUS_PACKAGE_ABANDONMENT`: Unattended luggage left stationary $\to$ owner scene departure.
  6. `PERIMETER_INFILTRATION`: Virtual tripwire crossing $\to$ deep restricted sector penetration.
- **Explainable Evidence (XAI) UI:** Updated [`Incidents.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Incidents.jsx) and [`index.css`](file:///p:/@Python%20Oriented/AEGISv1/frontend/src/index.css) to display structured XAI reason bullets and an interactive multi-step narrative timeline stepper (`t=start → t=end`).
- **Incident & Alert Persistence:** [`IncidentManager`](file:///p:/@Python%20Oriented/AEGISv1/src/incident_manager.py) and [`AlertManager`](file:///p:/@Python%20Oriented/AEGISv1/src/alert_manager.py) updated to capture, persist, and broadcast structured narrative packages.
- **Automated Test Suite:** Created `tests/test_v2_narrative_intelligence.py` expanding test coverage to **29 passing unit tests** with 0 regressions.

### **v2.2 — Relational & Interaction Intelligence (Chase, Fight, Unattended Object)**
- **Relational Perception Engine:** Created [`InteractionAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/interaction_analyzer.py) establishing multi-entity reasoning across individuals and property.
- **Pursuit vs. Parallel Motion:** Implemented vector projection mathematics $(\vec{v}_A \cdot \vec{r}_{AB} / \|\vec{r}_{AB}\| > 0)$ and directional alignment $(\cos \theta \ge 0.4)$ to detect `CHASE_DETECTED` while discarding parallel jogging partners.
- **Physical Altercation Detector:** Implemented `FIGHT_DETECTION` using tight spatial proximity ($< 85\text{ px}$) combined with kinetic variance and alternating velocity swings $(\sigma_v \ge 15.0)$.
- **Luggage Ownership & Abandonment:** Built unattended baggage state tracking for `backpack`, `handbag`, and `suitcase`. Associates closest initial owner, tracks separation distance ($> 200\text{ px}$), and triggers `UNATTENDED_OBJECT` after duration threshold ($5.0\text{s}$).
- **Threat Engine Integration:** Extended [`ContextualThreatEngine`](file:///p:/@Python%20Oriented/AEGISv1/src/contextual_threat_engine.py) to incorporate interaction alerts into multi-factor situational scoring with structured reason bullets.
- **Pipeline Integration:** Fully wired `InteractionAnalyzer` into both [`VideoProcessor`](file:///p:/@Python%20Oriented/AEGISv1/src/video_processor.py) and [`LiveTracker`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py) with HUD badges.
- **Automated Test Suite:** Created `tests/test_v2_relational_intelligence.py` covering chasing, parallel jogging, fights, and luggage abandonment, bringing total test suite to **24 passing tests** with 0 regressions.

### **v2.1 — Spatial Intelligence & Operator Polygon Zones**
- **Spatial Zone Engine:** Implemented [`ZoneManager`](file:///p:/@Python%20Oriented/AEGISv1/src/zone_manager.py) and [`SpatialZone`](file:///p:/@Python%20Oriented/AEGISv1/src/zone_manager.py) supporting Ray-Casting Point-in-Polygon (`PUBLIC`, `RESTRICTED`, `DANGER`, `ENTRY_EXIT`) and per-zone dwell time thresholds.
- **Directional Virtual Tripwires:** Implemented [`VirtualTripwire`](file:///p:/@Python%20Oriented/AEGISv1/src/zone_manager.py) using 2D cross-product line segment intersection testing with directional filtering (`FORWARD`, `REVERSE`, `ANY`).
- **Contextual Threat Engine:** Built [`ContextualThreatEngine`](file:///p:/@Python%20Oriented/AEGISv1/src/contextual_threat_engine.py) multi-factor situational evaluator ($Activity \times Zone \times Dwell \times Speed \times Tripwire$) providing explainable bullet reasons (e.g. `ESCAPE_ATTEMPT`, `PERIMETER_BREACH`, `INTRUSION`).
- **Interactive React Drawing Canvas:** Created [`ZoneCanvasEditor.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/components/ZoneCanvasEditor.jsx) featuring interactive polygon vertex placement, rubberband previews, directional tripwires, dwell-time controls, and direct API persistence.
- **W3C SVG Matrix Inversion:** Implemented `getScreenCTM().inverse()` coordinate mapping so operator clicks scale 1:1 to native OpenCV pixel resolution across any screen or aspect ratio.
- **Dynamic Hot-Reloading:** Added `load_configuration_if_modified()` file mtime tracking so live tracker loops pick up newly drawn zones instantly without restarting the stream.
- **Pipeline Integration:** Fully integrated spatial evaluation and HUD overlays (`draw_zones`, `[ZONE: RESTRICTED]`) into both [`VideoProcessor`](file:///p:/@Python%20Oriented/AEGISv1/src/video_processor.py) and [`LiveTracker`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py).
- **Incident & Alert Extension:** [`IncidentManager`](file:///p:/@Python%20Oriented/AEGISv1/src/incident_manager.py) and [`AlertManager`](file:///p:/@Python%20Oriented/AEGISv1/src/alert_manager.py) updated to capture and broadcast `zone` and `reasons` fields.
- **REST Endpoints:** Added `api/zone_routes.py` registered under `/api/zones` for live CRUD operations.
- **Automated Test Suite:** Created `tests/test_v2_spatial_intelligence.py` expanding automated test suite to 19 passing tests with 0 regressions.

### **v1.2**
- **Pose / Posture Subsystem:** Integrated `yolov8n-pose.pt` with 17 COCO body keypoints via [`PoseAnalyzer`](file:///p:/@Python%20Oriented/AEGISv1/src/pose_analyzer.py).
- **New Threats & Postures:** Added `FALL_DETECTED` (score 5, High Risk), `HANDS_RAISED` (score 3, Suspicious), and `CROUCHING` (score 2, Suspicious).
- **Graceful Timer Decay:** Replaced sudden timer resets with continuous decay (`1.0 s/s`) in local vicinity ($1.6 \times \text{height}$) so loiterers shifting weight do not flip green or reset timers.
- **Fast Loitering Re-Trigger:** Lingering memory (`was_loitering`) enables fast re-triggering within $3.0\text{s}$ when a previous loiterer pauses again.
- **HUD Badge Overhaul:** Strictly separated YOLO detection % from AEGIS activity status and temporal duration (`ID:X [STATUS] DURATION | CONF%`).
- **Test Suite Expanded:** Added `tests/test_v1_2_posture_and_loitering_decay.py` bringing test coverage to 15 passing tests.

### **v1.1**
- **Spatial Anchors & Approach Fix:** Added ground contact (feet) and optical scale expansion tracking so people walking toward the camera do not trigger false loitering.
- **Sitting Posture Bifurcation:** Calibrated `sitting_aspect_ratio_threshold = 2.25` and mapped `SITTING` to `NORMAL` threat level.
- **Created Core Scenarios Test Suite:** 7 automated unit tests covering walking, running, jitter, and sitting in `tests/test_v1_1_scenarios.py`.

### **v1.0**
- **Initial Working Baseline:** FastAPI backend with ByteTrack YOLOv8 detection, Redis pub/sub alert listener, WebSocket alert broadcasting, and React/Vite surveillance dashboard.

---

## 10. 🛡️ AEGIS V2 — Situation Intelligence Master Blueprint

> **The V2 Paradigm Shift:** Moving from isolated individual activity detection to holistic **Situation Intelligence**.
> 
> *“AEGIS doesn't just detect activities. It understands evolving security situations by combining people, objects, movement, posture, location, interactions, time, and event history.”*

### 10.1 The Architecture Pipeline

```mermaid
graph TD
    subgraph PERCEPTION
        P1[Person Detection & Keypoints]
        P2[Object Detection: Bags, Vehicles]
        P3[ByteTrack Trajectory Vectors]
    end

    subgraph CONTEXT
        C1[Operator Spatial Zones: Restricted, Entry, Public]
        C2[Virtual Tripwires & Direction Rules]
        C3[Temporal Context: Time-of-day, Dwell Times]
        C4[Camera Profiles & Site Rules]
    end

    subgraph REASONING
        R1[Relationship Analyzer: Person ↔ Person, Person ↔ Object]
        R2[Interaction Engine: Chasing, Fighting, Unattended Bags]
        R3[Event Chain Sequencer: Multi-Stage Narratives]
        R4[Contextual Threat Engine: Multi-Factor Threat Scoring]
    end

    subgraph INCIDENT_INTELLIGENCE
        I1[Explainable Incident Builder: Reason Bullet Points]
        I2[Evidence Package: Pre-Event, Event, Post-Event]
        I3[Alert Dispatch: Redis Pub/Sub → WebSocket → Dashboard]
    end

    PERCEPTION --> REASONING
    CONTEXT --> REASONING
    REASONING --> INCIDENT_INTELLIGENCE
```

---

### 10.2 The 5 Core V2 USPs

#### USP #1 — Behavioral Intelligence (Contextual Motion)
* Motion gains meaning through context.
* `RUNNING` in a public gym/park $\to$ **`NORMAL` / `LOW CONCERN`**
* `RUNNING` away from a secure perimeter $\to$ **`SUSPICIOUS`**
* `RUNNING` + decreasing distance behind another fleeing person $\to$ **`CHASE DETECTED` (`HIGH RISK`)**

#### USP #2 — Spatial Intelligence (Zone & Tripwire Engine)
Operators define polygon zones and directional tripwires in the UI:
- **`PUBLIC_ZONE`**: Standard thresholds apply.
- **`RESTRICTED_ZONE`**: Any entry exceeding $2.0\text{s}$ generates **`INTRUSION` (`HIGH RISK`)**.
- **`DANGER_ZONE`**: Immediate trigger upon perimeter breach.
- **`ENTRY_EXIT_ZONE`**: Directional tripwires detect **`WRONG_WAY_TRANSIT`**.
- **`ZONE_DWELL_TIME`**: Customized loitering/standing limits per zone.

#### USP #3 — Relationship & Interaction Intelligence
Moving from $1$-person tracking to relational reasoning:
1. **Person $\leftrightarrow$ Person Interactions:**
   - **`CHASE_DETECTED`**: Target A moving fast + Target B moving fast + Distance vector decreasing over $\ge 2.0\text{s}$ along identical trajectory.
   - **`FIGHT_DETECTION` / `PHYSICAL_ALTERCATION`**: Persistent proximity ($< 1.2\text{m}$) + rapid alternating keypoint velocities + erratic torso angle swings.
2. **Person $\leftrightarrow$ Object Interactions (Abandoned Bag / Luggage):**
   - Object class (`backpack`, `suitcase`, `handbag`) detected stationary.
   - Track ID of last interacting person determined.
   - Owner distance increases beyond threshold ($> 15\text{m}$).
   - Bag remains unattended for $\ge 20.0\text{s}$ $\to$ **`UNATTENDED_OBJECT` (`HIGH RISK`)**.

#### USP #4 — Event Chains & Narrative Sequencer
Instead of treating events in isolation, AEGIS stitches temporal chains into coherent security narratives:
$$\text{Enter Restricted Zone} \longrightarrow \text{Loiter / Look Around} \longrightarrow \text{Sudden Sprint} \longrightarrow \text{Pursuit} \longrightarrow \text{Exit Breach}$$
- **Incident Output:** `Possible Unauthorized Access & Escape Sequence` (Confidence: $89\%$, Severity: `HIGH RISK`).

#### USP #5 — Explainable AI (XAI) & Evidence Packages
Operators receive structured justification, not a black-box label:
```json
{
  "incident_id": "INC_00284",
  "camera_id": "CAM_02",
  "threat_level": "HIGH RISK",
  "activity": "PERIMETER_INTRUSION_AND_ESCAPE",
  "duration": 14.8,
  "confidence": 0.91,
  "reasons": [
    "Target ID 14 entered Restricted Zone B without clearance",
    "Remained stationary near access panel for 11.2 seconds",
    "Rapid acceleration (> 220 px/s) toward perimeter fence",
    "Target ID 19 initiated pursuit behind Target 14"
  ],
  "evidence": {
    "snapshot": "/evidence/INC_00284.jpg",
    "pre_event_buffer_sec": 10.0,
    "post_event_buffer_sec": 10.0
  }
}
```

---

### 10.3 V2 Modular Architecture & Roadmap

1. ✅ [`src/zone_manager.py`](file:///p:/@Python%20Oriented/AEGISv1/src/zone_manager.py): Polygon intersection (Ray casting), virtual tripwires, directional vectors, zone dwell clocks. *(Implemented & Integrated)*
2. ✅ [`src/interaction_analyzer.py`](file:///p:/@Python%20Oriented/AEGISv1/src/interaction_analyzer.py): Person-person distance/velocity metrics (chase, fight heuristics), person-object association (unattended luggage). *(Implemented & Integrated)*
3. ✅ [`src/contextual_threat_engine.py`](file:///p:/@Python%20Oriented/AEGISv1/src/contextual_threat_engine.py): Multi-factor scoring ($Activity \times Zone \times Dwell \times Speed \times Interaction$). *(Implemented & Integrated)*
4. ✅ **Frontend Zone Editor:** Interactive Polygon Zone & Tripwire drawing canvas on camera views ([`ZoneCanvasEditor.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/components/ZoneCanvasEditor.jsx)). *(Implemented & Integrated)*
5. ✅ [`src/event_chain_manager.py`](file:///p:/@Python%20Oriented/AEGISv1/src/event_chain_manager.py): Stateful FSM tracking multi-stage security narratives across time (e.g., *Restricted Intrusion $\to$ Tampering $\to$ Chase $\to$ Escape Breach*). *(Implemented & Integrated)*
6. ✅ **Frontend Incident Narrative & XAI Timeline:** Enhanced Incident Detail Modal displaying multi-stage narrative sequence and timeline stepper in [`Incidents.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Incidents.jsx). *(Implemented & Integrated)*
7. ✅ **Phase 2.4: Evidence Packages & Visual Dossier Engine:** Pre-event rolling frame ring buffer, automated MP4 video compilation, standalone printable cyber-defense HTML incident dossiers, structured JSON manifests, and frontend "Forensic Dossier" audit export button ([`EvidencePackager`](file:///p:/@Python%20Oriented/AEGISv1/src/evidence_packager.py), [`Incidents.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/Incidents.jsx)). *(Implemented & Integrated)*
8. ✅ **Phase 2.5: Multi-Camera Matrix & Stream Switcher:** Concurrent multi-camera worker architecture, 2x2 surveillance command matrix, independent RTSP/webcam/video source switching, per-camera zone HUD overlays, and dynamic threat border pulsing ([`CameraWorker`](file:///p:/@Python%20Oriented/AEGISv1/src/live_tracker.py), [`LiveDetection.jsx`](file:///p:/@Python%20Oriented/AEGISv1/frontend/pages/LiveDetection.jsx)). *(Implemented & Integrated)*


