import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Union

import cv2
import numpy as np
from ultralytics import YOLO

from src.activity_analyzer import ActivityAnalyzer
from src.threat_classifier import ThreatClassifier
from src.alert_manager import AlertManager
from src.incident_manager import IncidentManager
from src.event_bus import EventBus
from src.incident_decision import IncidentDecision
from src.temporal_event_manager import TemporalEventManager
from src.zone_manager import ZoneManager
from src.contextual_threat_engine import ContextualThreatEngine
from src.interaction_analyzer import InteractionAnalyzer
from src.event_chain_manager import EventChainManager
from src.evidence_packager import EvidencePackager
from src.object_detector import SecurityObjectDetector, WEAPON_NAMES, LUGGAGE_NAMES
from src.hazard_detector import HazardDetector
from src.settings_manager import SettingsManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class CameraWorker:
    """Individual worker thread processing a dedicated camera or video source."""

    def __init__(
        self,
        camera_id: str,
        name: str,
        default_source: Union[int, str] = 0,
        model_path: str = "yolov8n-pose.pt"
    ):
        self.camera_id = camera_id
        self.name = name
        self.source: Union[int, str] = default_source
        self.model_path = model_path

        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        self.is_running = False
        self.fps = 0.0
        self.current_tracks_count = 0
        self.latest_jpeg: Optional[bytes] = None
        self.last_error: Optional[str] = None
        self.active_threat_level = "NORMAL"
        self.active_threat_activity = ""

    def start(self, source: Optional[Union[int, str]] = None):
        with self._lock:
            target_source = source if source is not None else self.source
            if self.is_running:
                if self.source == target_source:
                    return {
                        "status": "ALREADY_RUNNING",
                        "camera_id": self.camera_id,
                        "name": self.name,
                        "source": str(self.source)
                    }
                # Source switched: stop and restart
                self.stop()

            self.source = target_source
            self.last_error = None
            self.latest_jpeg = None
            self.active_threat_level = "NORMAL"
            self.active_threat_activity = ""
            self._stop_event.clear()
            self.is_running = True

            self._thread = threading.Thread(
                target=self._run_loop,
                name=f"camera-worker-{self.camera_id}",
                daemon=True
            )
            self._thread.start()

            return {
                "status": "STARTED",
                "camera_id": self.camera_id,
                "name": self.name,
                "source": str(self.source)
            }

    def stop(self):
        with self._lock:
            if not self.is_running:
                return {"status": "NOT_RUNNING", "camera_id": self.camera_id}

            self._stop_event.set()
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=3.0)

            self.is_running = False
            self.fps = 0.0
            self.current_tracks_count = 0
            self.latest_jpeg = None
            self.active_threat_level = "NORMAL"
            self.active_threat_activity = ""
            return {"status": "STOPPED", "camera_id": self.camera_id}

    def get_status(self):
        with self._lock:
            return {
                "camera_id": self.camera_id,
                "name": self.name,
                "source": str(self.source),
                "is_running": self.is_running,
                "fps": round(self.fps, 1),
                "current_tracks_count": self.current_tracks_count,
                "active_threat_level": self.active_threat_level,
                "active_threat_activity": self.active_threat_activity,
                "error": self.last_error
            }

    def get_latest_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self.latest_jpeg

    def _run_loop(self):
        # Resolve source
        target_source: Union[int, str] = self.source
        if isinstance(target_source, str) and target_source.isdigit():
            target_source = int(target_source)
        elif (
            isinstance(target_source, str)
            and not target_source.startswith("rtsp://")
            and not Path(target_source).is_absolute()
        ):
            candidate = PROJECT_ROOT / target_source
            if candidate.exists():
                target_source = str(candidate)

        if isinstance(target_source, int):
            cap = cv2.VideoCapture(target_source, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(target_source)
        else:
            cap = cv2.VideoCapture(target_source)

        if not cap.isOpened():
            err_msg = f"Could not open source '{self.source}' for {self.camera_id}."
            print(f"[{self.camera_id}] {err_msg}")
            with self._lock:
                self.last_error = err_msg
                self.is_running = False
            return

        # Initialize local AI perception and intelligence pipelines
        cfg = SettingsManager().load()
        configured_pose = cfg.get("model_weights", self.model_path)
        weights = PROJECT_ROOT / configured_pose
        if not weights.exists():
            weights = PROJECT_ROOT / self.model_path
        model = YOLO(str(weights) if weights.exists() else self.model_path)

        person_conf = float(cfg.get("person_confidence", 0.28))
        nms_iou = float(cfg.get("nms_threshold", 0.50))

        threat_classifier = ThreatClassifier()
        alert_manager = AlertManager(
            evidence_dir=str(PROJECT_ROOT / "evidence"),
            cooldown_seconds=10,
            camera_id=self.camera_id
        )
        incident_manager = IncidentManager(data_file=str(PROJECT_ROOT / "data" / "incidents.json"))
        event_bus = EventBus()
        incident_decision = IncidentDecision()
        temporal_manager = TemporalEventManager(minimum_event_duration=1.0, max_missing_time=2.0)
        zone_manager = ZoneManager()
        contextual_threat_engine = ContextualThreatEngine()
        interaction_analyzer = InteractionAnalyzer(
            unattended_time_threshold=float(cfg.get("unattended_bag_time", 5.0))
        )
        event_chain_manager = EventChainManager()
        evidence_packager = EvidencePackager(evidence_dir=PROJECT_ROOT / "evidence")
        obj_weights = PROJECT_ROOT / cfg.get("object_model_weights", "yolov8n.pt")
        custom_weights = PROJECT_ROOT / cfg.get("custom_model_weights", "models/aegis_custom.pt")
        object_detector = SecurityObjectDetector(
            model_path=str(obj_weights) if obj_weights.exists() else None,
            custom_model_path=str(custom_weights) if custom_weights.exists() else None,
            detect_interval=4,
            conf_threshold=float(cfg.get("object_confidence", 0.16)),
            imgsz=640
        )
        hazard_detector = HazardDetector()
        activity_analyzer = ActivityAnalyzer(
            movement_threshold=10,
            loitering_time=float(cfg.get("loitering_time", 10.0)),
            walking_threshold=40,
            running_threshold=260,
            min_running_frames=4,
            speed_window=8,
            crowd_min_people=3,
            crowd_distance=150
        )

        active_security_events = {}
        frame_count = 0
        start_time = time.time()
        last_frame_ts = time.time()

        try:
            while not self._stop_event.is_set():
                ret, frame = cap.read()
                if not ret:
                    # Video loop
                    if isinstance(target_source, str):
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ret, frame = cap.read()
                    if not ret:
                        time.sleep(0.05)
                        continue

                now_ts = time.time()
                dt_real = max(0.01, min(0.5, now_ts - last_frame_ts))
                last_frame_ts = now_ts

                frame_count += 1
                elapsed = now_ts - start_time
                if elapsed >= 1.0:
                    self.fps = frame_count / elapsed
                    frame_count = 0
                    start_time = now_ts

                # Run YOLO tracking on frame
                results = model.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    classes=[0],
                    conf=person_conf,
                    iou=nms_iou,
                    verbose=False
                )

                result = results[0]
                detected_objects = object_detector.detect(frame)
                annotated_frame = frame.copy()

                # Render active polygon zones & virtual tripwires for this camera
                annotated_frame = zone_manager.draw_zones(annotated_frame, camera_id=self.camera_id)

                current_positions = {}
                current_boxes = {}
                current_statuses = {}
                person_data = []

                if result.boxes.id is not None:
                    boxes = result.boxes.xyxy.cpu().numpy()
                    track_ids = result.boxes.id.int().cpu().tolist()
                    confidences = result.boxes.conf.cpu().numpy()
                    keypoints_list = (
                        result.keypoints.data.cpu().numpy()
                        if (hasattr(result, "keypoints") and result.keypoints is not None)
                        else None
                    )

                    for i, (box, track_id, confidence) in enumerate(zip(boxes, track_ids, confidences)):
                        x1, y1, x2, y2 = map(int, box)
                        center_x = int((x1 + x2) / 2)
                        center_y = int((y1 + y2) / 2)
                        current_position = (center_x, center_y)

                        current_positions[track_id] = current_position
                        current_boxes[track_id] = (x1, y1, x2, y2)
                        kpt = (
                            keypoints_list[i]
                            if (keypoints_list is not None and i < len(keypoints_list))
                            else None
                        )
                        activity = activity_analyzer.analyze(
                            track_id,
                            current_position,
                            current_time=now_ts,
                            box=(x1, y1, x2, y2),
                            keypoints=kpt
                        )
                        current_statuses[track_id] = activity["status"]

                        person_data.append({
                            "box": (x1, y1, x2, y2),
                            "track_id": track_id,
                            "confidence": float(confidence),
                            "activity": activity,
                            "keypoints": kpt
                        })

                self.current_tracks_count = len(current_positions)
                crowd_info = activity_analyzer.analyze_crowd(
                    current_positions,
                    statuses=current_statuses,
                    boxes=current_boxes
                )
                crowd_detected = crowd_info["crowd_detected"]
                crowd_panic = crowd_info["crowd_panic"]

                # Purge missing tracks
                missing_tracks = set(active_security_events.keys()) - set(current_positions.keys()) - {"CROWD"}
                for tid in missing_tracks:
                    if not (isinstance(tid, str) and tid.startswith("OBJ_")):
                        active_security_events.pop(tid, None)
                        activity_analyzer.remove_track(tid)

                # Relational & Interaction Intelligence
                tracked_candidates = [
                    {
                        "track_id": p["track_id"],
                        "center": (float((p["box"][0] + p["box"][2]) / 2), float((p["box"][1] + p["box"][3]) / 2)),
                        "speed": p["activity"].get("movement_speed", 0.0),
                        "box": p["box"],
                        "status": p["activity"].get("status", "NORMAL"),
                        "is_striking": p["activity"].get("is_striking", False),
                        "high_kick": p["activity"].get("high_kick", False),
                        "wrist_speed_ratio": p["activity"].get("wrist_speed_ratio", 0.0),
                        "arm_extension_ratio": p["activity"].get("arm_extension_ratio", 0.0),
                        "extended_wrist": p["activity"].get("extended_wrist"),
                        "is_hands_raised": p["activity"].get("is_hands_raised", False),
                    }
                    for p in person_data
                ]
                interaction_report = interaction_analyzer.analyze_interactions(
                    tracked_candidates,
                    detected_objects=detected_objects,
                    dt=dt_real,
                    timestamp=now_ts
                )
                track_interactions = {}
                standalone_alerts = []
                for inter in interaction_report.get("interactions", []):
                    tids = inter.get("track_ids", [])
                    if tids:
                        for tid in tids:
                            prev_i = track_interactions.get(tid)
                            if prev_i is None or inter.get("score", 0) >= prev_i.get("score", 0):
                                track_interactions[tid] = inter
                    else:
                        standalone_alerts.append(inter)

                vehicle_alerts = object_detector.evaluate_vehicle_intrusions(
                    detected_objects, zone_manager, camera_id=self.camera_id
                )
                standalone_alerts.extend(vehicle_alerts)

                custom_hazard_alerts = object_detector.evaluate_custom_hazards(detected_objects)
                hazard_alerts = custom_hazard_alerts if custom_hazard_alerts else hazard_detector.detect_fire_and_smoke(frame)
                accident_alerts = hazard_detector.detect_accidents(
                    detected_objects, tracked_candidates, dt=dt_real
                )
                for h_alert in hazard_alerts + accident_alerts:
                    tids = h_alert.get("track_ids", [])
                    if tids:
                        for tid in tids:
                            prev_i = track_interactions.get(tid)
                            if prev_i is None or h_alert.get("score", 0) >= prev_i.get("score", 0):
                                track_interactions[tid] = h_alert
                    else:
                        standalone_alerts.append(h_alert)

                highest_threat_level = "NORMAL"
                highest_threat_activity = ""

                # Draw detected hazards (fire, smoke, accidents)
                for h_alert in hazard_alerts + accident_alerts:
                    hbox = h_alert.get("box")
                    if hbox and len(hbox) >= 4:
                        hx1, hy1, hx2, hy2 = [int(v) for v in hbox]
                        hcolor = (0, 69, 255) if "FIRE" in h_alert["interaction_type"] else (0, 0, 255)
                        cv2.rectangle(annotated_frame, (hx1, hy1), (hx2, hy2), hcolor, 2)
                        cv2.putText(
                            annotated_frame,
                            f"{h_alert['interaction_type']} {int(h_alert.get('confidence', 0.85) * 100)}%",
                            (hx1, max(16, hy1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.52,
                            hcolor,
                            2,
                            cv2.LINE_AA
                        )

                # Draw detected security objects (weapons & bags, highlighting abandoned/left-behind bags)
                unattended_obj_ids = {
                    u.get("object_id"): u.get("interaction_type")
                    for u in interaction_report.get("unattended_objects", [])
                }
                for obj in detected_objects:
                    obox = obj.get("box")
                    if not obox or len(obox) < 4:
                        continue
                    ocls = obj.get("class_name", "")
                    if ocls in WEAPON_NAMES:
                        ocolor = (0, 0, 255)
                        olabel = f"WEAPON: {ocls.upper()} {int(obj.get('confidence', 0) * 100)}%"
                    elif ocls in LUGGAGE_NAMES:
                        u_type = unattended_obj_ids.get(obj.get("id"))
                        if u_type == "UNATTENDED_OBJECT":
                            ocolor = (0, 0, 255)
                            olabel = f"ABANDONED {ocls.upper()}!"
                        elif u_type == "BAG_LEFT_BEHIND":
                            ocolor = (0, 165, 255)
                            olabel = f"UNATTENDED {ocls.upper()}"
                        else:
                            ocolor = (255, 200, 0)
                            olabel = f"BAG: {ocls.upper()} {int(obj.get('confidence', 0) * 100)}%"
                    else:
                        continue
                    ox1, oy1, ox2, oy2 = [int(v) for v in obox]
                    cv2.rectangle(annotated_frame, (ox1, oy1), (ox2, oy2), ocolor, 2)
                    cv2.putText(
                        annotated_frame,
                        olabel,
                        (ox1, max(14, oy1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.45,
                        ocolor,
                        1,
                        cv2.LINE_AA
                    )

                # Evaluate detections
                for person in person_data:
                    x1, y1, x2, y2 = person["box"]
                    track_id = person["track_id"]
                    confidence = person["confidence"]
                    activity = person["activity"]
                    status = activity["status"]

                    feet_pos = (float((x1 + x2) / 2), float(y2))
                    spatial_data = zone_manager.evaluate_target(
                        track_id=track_id,
                        feet_position=feet_pos,
                        dt=dt_real,
                        camera_id=self.camera_id
                    )

                    threat = contextual_threat_engine.evaluate(
                        activity_data=activity,
                        spatial_data=spatial_data,
                        crowd_detected=crowd_detected,
                        interaction_data=track_interactions.get(track_id)
                    )
                    situational_activity = threat["activity"]
                    threat_level = threat["threat_level"]
                    threat_score = threat["score"]
                    reasons = threat["reasons"]
                    zone_name = threat["primary_zone"]

                    if threat_level == "HIGH RISK":
                        highest_threat_level = "HIGH RISK"
                        highest_threat_activity = situational_activity
                    elif threat_level == "SUSPICIOUS" and highest_threat_level != "HIGH RISK":
                        highest_threat_level = "SUSPICIOUS"
                        highest_threat_activity = situational_activity

                    decision = incident_decision.evaluate({"threat_level": threat_level})
                    current_event_key = (situational_activity, threat_level)
                    previous_event_key = active_security_events.get(track_id)

                    new_security_event = (
                        decision["is_incident"] and previous_event_key != current_event_key
                    )

                    # Multi-stage narrative sequence
                    narrative = event_chain_manager.record_stage(
                        track_id=track_id,
                        activity=situational_activity,
                        threat_level=threat_level,
                        timestamp=time.time(),
                        duration=1.0,
                        zone=zone_name,
                        score=threat_score,
                        reasons=reasons
                    )

                    if new_security_event:
                        if threat_level == "SUSPICIOUS":
                            incident = incident_manager.add_security_incident(
                                track_id=track_id,
                                activity=situational_activity,
                                threat_level=threat_level,
                                confidence=confidence,
                                score=threat_score,
                                camera_id=self.camera_id,
                                zone=zone_name,
                                reasons=reasons,
                                narrative=narrative
                            )
                            try:
                                event_bus.publish_alert(incident)
                            except Exception:
                                pass
                            active_security_events[track_id] = current_event_key
                            try:
                                evidence_packager.export_dossier(incident)
                            except Exception:
                                pass

                        elif threat_level == "HIGH RISK":
                            alert = alert_manager.generate_alert(
                                activity=situational_activity,
                                threat_level=threat_level,
                                track_id=track_id,
                                confidence=confidence,
                                frame=annotated_frame,
                                score=threat_score,
                                zone=zone_name,
                                reasons=reasons,
                                narrative=narrative
                            )
                            if alert:
                                incident = incident_manager.add_incident(alert)
                                try:
                                    event_bus.publish_alert(incident)
                                    evidence_packager.export_dossier(incident)
                                    evidence_packager.compile_video_clip(alert_id=alert["alert_id"])
                                except Exception:
                                    pass
                                active_security_events[track_id] = current_event_key

                    elif decision["is_incident"]:
                        active_security_events[track_id] = current_event_key
                    else:
                        active_security_events.pop(track_id, None)

                    temporal_manager.update(
                        track_id=track_id,
                        activity=situational_activity,
                        threat_level=threat_level,
                        confidence=confidence,
                        score=threat_score
                    )

                    # Draw bounding box and label
                    if threat_level == "HIGH RISK":
                        box_color = (0, 0, 255)  # Red
                    elif threat_level == "SUSPICIOUS":
                        box_color = (0, 165, 255)  # Amber
                    else:
                        box_color = (0, 255, 0)  # Green

                    # Draw subtle skeleton
                    kpt = person.get("keypoints")
                    if kpt is not None:
                        SKELETON = [(5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16)]
                        for p1, p2 in SKELETON:
                            if kpt[p1][2] > 0.35 and kpt[p2][2] > 0.35:
                                pt1 = (int(kpt[p1][0]), int(kpt[p1][1]))
                                pt2 = (int(kpt[p2][0]), int(kpt[p2][1]))
                                cv2.line(annotated_frame, pt1, pt2, box_color, 1, cv2.LINE_AA)

                    cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), box_color, 2)
                    stat_dur = activity.get("stationary_duration", 0.0)
                    p_zone_badge = f" [{zone_name}]" if zone_name != "PUBLIC AREA" else ""
                    if status in ["LOITERING", "SITTING"] or stat_dur >= 3.0:
                        label = f"ID:{track_id} [{situational_activity}] {stat_dur:.1f}s | {int(confidence * 100)}%{p_zone_badge}"
                    else:
                        label = f"ID:{track_id} [{situational_activity}] | {int(confidence * 100)}%{p_zone_badge}"

                    (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                    cv2.rectangle(
                        annotated_frame,
                        (x1, max(0, y1 - 22)),
                        (x1 + lw + 6, max(0, y1)),
                        box_color,
                        -1
                    )
                    cv2.putText(
                        annotated_frame,
                        label,
                        (x1 + 3, max(14, y1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 0, 0) if threat_level != "HIGH RISK" else (255, 255, 255),
                        1,
                        cv2.LINE_AA
                    )

                # Evaluate standalone object/weapon/vehicle & crowd threats
                for alert in standalone_alerts:
                    s_act = alert["interaction_type"]
                    s_lvl = alert["threat_level"]
                    s_score = alert.get("score", 5)
                    s_tid_key = f"OBJ_{alert.get('object_id', s_act)}"
                    s_zone = alert.get("zone", "PUBLIC AREA")
                    s_reasons = alert.get("reasons", [])
                    s_conf = float(alert.get("confidence", 0.85))
                    if s_lvl == "HIGH RISK":
                        highest_threat_level = "HIGH RISK"
                        highest_threat_activity = s_act
                    s_key = (s_act, s_lvl)
                    if active_security_events.get(s_tid_key) != s_key:
                        gen_alert = alert_manager.generate_alert(
                            activity=s_act,
                            threat_level=s_lvl,
                            track_id=0,
                            confidence=s_conf,
                            frame=annotated_frame,
                            score=s_score,
                            zone=s_zone,
                            reasons=s_reasons,
                        )
                        if gen_alert:
                            incident = incident_manager.add_incident(gen_alert)
                            try:
                                event_bus.publish_alert(incident)
                                evidence_packager.export_dossier(incident)
                            except Exception:
                                pass
                            active_security_events[s_tid_key] = s_key

                if crowd_detected:
                    crowd_label = "CROWD_PANIC" if crowd_panic else "CROWD"
                    crowd_threat = threat_classifier.classify(crowd_label)
                    c_lvl = crowd_threat["threat_level"]
                    highest_threat_level = "HIGH RISK"
                    highest_threat_activity = crowd_label
                    c_key = (crowd_label, c_lvl)
                    if active_security_events.get("CROWD") != c_key:
                        gen_alert = alert_manager.generate_alert(
                            activity=crowd_label,
                            threat_level=c_lvl,
                            track_id=0,
                            confidence=1.0,
                            frame=annotated_frame,
                            score=crowd_threat["score"],
                            zone="PUBLIC AREA",
                            reasons=[f"{crowd_label} detected ({crowd_info['crowd_size']} people clustered)"]
                        )
                        if gen_alert:
                            incident = incident_manager.add_incident(gen_alert)
                            try:
                                event_bus.publish_alert(incident)
                                evidence_packager.export_dossier(incident)
                            except Exception:
                                pass
                            active_security_events["CROWD"] = c_key
                else:
                    active_security_events.pop("CROWD", None)

                self.active_threat_level = highest_threat_level
                self.active_threat_activity = highest_threat_activity

                # Camera header HUD
                hud_header = f"{self.camera_id} [{self.name}] | FPS: {self.fps:.1f} | People: {self.current_tracks_count}"
                cv2.putText(
                    annotated_frame,
                    hud_header,
                    (15, 25),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA
                )

                # Pre-event surveillance cache
                evidence_packager.push_live_frame(annotated_frame)

                # Encode to JPEG
                success, buffer = cv2.imencode(".jpg", annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if success:
                    with self._lock:
                        self.latest_jpeg = buffer.tobytes()

                time.sleep(0.01)

        finally:
            cap.release()
            with self._lock:
                self.is_running = False
                self.fps = 0.0
                self.latest_jpeg = None
                self.active_threat_level = "NORMAL"
                self.active_threat_activity = ""


class LiveTrackerService:
    """Manages the multi-camera real-time YOLO tracking and security surveillance matrix.

    Maintains independent CameraWorker instances for concurrent multi-camera feeds
    (e.g., CAM_01, CAM_02, CAM_03, CAM_04).
    """

    def __init__(self, model_path: Optional[str] = None):
        if model_path is None:
            pose_path = PROJECT_ROOT / "yolov8n-pose.pt"
            model_path = "yolov8n-pose.pt" if pose_path.exists() else "yolov8n.pt"
        self.model_path = model_path

        # Pre-configured default surveillance cameras
        self.workers: Dict[str, CameraWorker] = {
            "CAM_01": CameraWorker("CAM_01", "Perimeter Gate", default_source=0, model_path=self.model_path),
            "CAM_02": CameraWorker("CAM_02", "Main Lobby", default_source="test_video.mp4", model_path=self.model_path),
            "CAM_03": CameraWorker("CAM_03", "Restricted Vault", default_source="test_video.mp4", model_path=self.model_path),
            "CAM_04": CameraWorker("CAM_04", "Emergency Exit", default_source="test_video.mp4", model_path=self.model_path),
        }

    def get_worker(self, camera_id: str = "CAM_01") -> CameraWorker:
        if camera_id not in self.workers:
            # Dynamically instantiate new worker if unknown camera requested
            self.workers[camera_id] = CameraWorker(
                camera_id=camera_id,
                name=f"Camera {camera_id}",
                default_source="test_video.mp4",
                model_path=self.model_path
            )
        return self.workers[camera_id]

    def list_cameras(self) -> List[Dict]:
        return [w.get_status() for w in self.workers.values()]

    def start(self, source: Optional[Union[int, str]] = None, camera_id: str = "CAM_01"):
        worker = self.get_worker(camera_id)
        return worker.start(source=source)

    def stop(self, camera_id: Optional[str] = None):
        if camera_id is None or camera_id == "all":
            results = {}
            for cid, worker in self.workers.items():
                if worker.is_running:
                    results[cid] = worker.stop()
            return {"status": "ALL_STOPPED", "stopped": list(results.keys())}
        worker = self.get_worker(camera_id)
        return worker.stop()

    def get_status(self, camera_id: str = "CAM_01"):
        if camera_id == "all":
            return {
                "cameras": self.list_cameras(),
                "any_running": any(w.is_running for w in self.workers.values()),
                "total_active_tracks": sum(w.current_tracks_count for w in self.workers.values() if w.is_running)
            }
        worker = self.get_worker(camera_id)
        return worker.get_status()

    def get_latest_jpeg(self, camera_id: str = "CAM_01") -> Optional[bytes]:
        worker = self.get_worker(camera_id)
        return worker.get_latest_jpeg()

    # ========================================================
    # Backward-compatible Property Delegators (CAM_01 Primary)
    # ========================================================

    @property
    def is_running(self) -> bool:
        return any(w.is_running for w in self.workers.values())

    @property
    def source(self) -> Union[int, str]:
        return self.get_worker("CAM_01").source

    @property
    def camera_id(self) -> str:
        return "CAM_01"

    @property
    def fps(self) -> float:
        return self.get_worker("CAM_01").fps

    @property
    def current_tracks_count(self) -> int:
        return sum(w.current_tracks_count for w in self.workers.values() if w.is_running)

    @property
    def latest_jpeg(self) -> Optional[bytes]:
        return self.get_worker("CAM_01").get_latest_jpeg()

    @property
    def last_error(self) -> Optional[str]:
        return self.get_worker("CAM_01").last_error


# Global singleton instance of the live tracker service
live_tracker = LiveTrackerService()
