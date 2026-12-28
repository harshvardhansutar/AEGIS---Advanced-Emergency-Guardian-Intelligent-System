import subprocess
from pathlib import Path
import cv2

from ultralytics import YOLO

from src.activity_analyzer import ActivityAnalyzer
from src.threat_classifier import ThreatClassifier
from src.temporal_event_manager import TemporalEventManager
from src.incident_decision import IncidentDecision
from src.zone_manager import ZoneManager
from src.contextual_threat_engine import ContextualThreatEngine
from src.interaction_analyzer import InteractionAnalyzer
from src.event_chain_manager import EventChainManager
from src.object_detector import SecurityObjectDetector, WEAPON_NAMES, LUGGAGE_NAMES
from src.hazard_detector import HazardDetector
from src.settings_manager import SettingsManager


class VideoProcessor:

    def __init__(
        self,
        model_path=None,
        person_confidence=None,
        frame_skip=None
    ):
        cfg = SettingsManager().load()
        if model_path is None:
            configured = cfg.get("model_weights", "yolov8n-pose.pt")
            model_path = configured if Path(configured).exists() else ("yolov8n-pose.pt" if Path("yolov8n-pose.pt").exists() else "yolov8n.pt")

        self.person_conf = float(person_confidence if person_confidence is not None else cfg.get("person_confidence", 0.28))
        self.nms_iou = float(cfg.get("nms_threshold", 0.50))
        self.frame_skip = max(0, int(frame_skip if frame_skip is not None else cfg.get("frame_skip", 0)))

        self.model = YOLO(
            model_path
        )
        obj_weights = cfg.get("object_model_weights", "yolov8n.pt")
        custom_weights = cfg.get("custom_model_weights", "models/aegis_custom.pt")
        self.object_detector = SecurityObjectDetector(
            model_path=obj_weights if Path(obj_weights).exists() else None,
            custom_model_path=custom_weights if Path(custom_weights).exists() else None,
            detect_interval=3,
            conf_threshold=float(cfg.get("object_confidence", 0.16)),
            imgsz=960
        )
        self.hazard_detector = HazardDetector()

        self.activity_analyzer = ActivityAnalyzer(
            movement_threshold=10,
            loitering_time=float(cfg.get("loitering_time", 10.0)),
            walking_threshold=40,
            running_threshold=260,
            min_running_frames=4,
            speed_window=8,
            crowd_min_people=3,
            crowd_distance=150
        )

        self.zone_manager = ZoneManager()
        self.contextual_threat_engine = ContextualThreatEngine()
        self.interaction_analyzer = InteractionAnalyzer(
            unattended_time_threshold=float(cfg.get("unattended_bag_time", 5.0))
        )
        self.event_chain_manager = EventChainManager()
        self.threat_classifier = ThreatClassifier()

        self.event_manager = (
            TemporalEventManager(
                minimum_event_duration=1.0,
                max_missing_time=2.0
            )
        )
        self.incident_decision = IncidentDecision()

    def _enrich_and_record_event(self, event, last_context, results_summary):
        decision = self.incident_decision.evaluate(event)
        event["is_incident"] = decision["is_incident"]
        event["priority"] = decision["priority"]
        event["incident_reason"] = decision["reason"]

        ctx = last_context.get(event["track_id"], {})
        if "zone" not in event:
            event["zone"] = ctx.get("zone", "PUBLIC AREA")
        if "reasons" not in event:
            event["reasons"] = ctx.get("reasons", [])
        if "category" not in event:
            event["category"] = self.threat_classifier.get_category(event["activity"])

        if isinstance(event["track_id"], int):
            narrative = self.event_chain_manager.record_stage(
                track_id=event["track_id"],
                activity=event["activity"],
                threat_level=event["threat_level"],
                timestamp=event["end_time"],
                duration=event["duration"],
                zone=event["zone"],
                score=event["score"],
                reasons=event.get("reasons", [])
            )
            if narrative:
                event["narrative"] = narrative
                results_summary["narratives"].append(narrative)

        results_summary["events"].append(event)

    def process_video(self, video_path, progress_callback=None, output_path=None, camera_id="CAM_01"):

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError("Could not open video")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0:
            fps = 30.0
        if total_frames <= 0:
            cap.release()
            raise ValueError("Video contains no readable frames")

        writer = None
        temp_raw_path = None
        if output_path:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            temp_raw_path = output_path.parent / f".tmp_{output_path.name}"
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(temp_raw_path), fourcc, fps, (width, height))
            if not writer.isOpened():
                print(f"[VideoProcessor] Warning: Could not initialize VideoWriter for {temp_raw_path}")
                writer = None

        results_summary = {
            "total_frames": total_frames,
            "fps": fps,
            "frames_processed": 0,
            "unique_people": 0,
            "suspicious_events": 0,
            "high_risk_events": 0,
            "loitering_events": 0,
            "running_events": 0,
            "walking_events": 0,
            "crowd_events": 0,
            "fall_events": 0,
            "violence_events": 0,
            "theft_events": 0,
            "weapon_events": 0,
            "intrusion_events": 0,
            "tampering_events": 0,
            "distress_events": 0,
            "unattended_object_events": 0,
            "vehicle_intrusion_events": 0,
            "hazard_events": 0,
            "accident_events": 0,
            "category_breakdown": {},
            "narratives": [],
            "events": []
        }

        self.activity_analyzer.reset()
        self.interaction_analyzer.reset()
        self.event_chain_manager.reset()
        self.object_detector.reset()
        self.hazard_detector.reset()
        self.event_manager.active_events.clear()
        self.event_manager.completed_events.clear()

        unique_people = set()
        last_track_context = {}
        frame_number = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if self.frame_skip > 0 and (frame_number % (self.frame_skip + 1) != 0):
                results_summary["frames_processed"] += 1
                frame_number += 1
                continue

            video_time = frame_number / fps

            results = self.model.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                classes=[0],
                conf=self.person_conf,
                iou=self.nms_iou,
                verbose=False
            )
            result = results[0]

            # Secondary security object detection (weapons, bags, vehicles)
            detected_objects = self.object_detector.detect(frame)

            current_positions = {}
            current_boxes = {}
            current_statuses = {}
            frame_people = []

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
                    position = (center_x, center_y)

                    current_positions[track_id] = position
                    current_boxes[track_id] = (x1, y1, x2, y2)
                    unique_people.add(track_id)

                    kpt = (
                        keypoints_list[i]
                        if (keypoints_list is not None and i < len(keypoints_list))
                        else None
                    )

                    activity = self.activity_analyzer.analyze(
                        track_id,
                        position,
                        video_time,
                        box=(x1, y1, x2, y2),
                        keypoints=kpt
                    )
                    current_statuses[track_id] = activity["status"]

                    frame_people.append({
                        "track_id": track_id,
                        "confidence": float(confidence),
                        "activity": activity,
                        "box": (x1, y1, x2, y2),
                        "keypoints": kpt
                    })

            # ==========================================
            # CROWD & PANIC DETECTION
            # ==========================================
            crowd_info = self.activity_analyzer.analyze_crowd(
                current_positions,
                statuses=current_statuses,
                boxes=current_boxes
            )
            crowd_detected = crowd_info["crowd_detected"]
            crowd_panic = crowd_info["crowd_panic"]

            # ==========================================
            # RELATIONAL & OBJECT INTERACTIONS
            # ==========================================
            current_track_ids = set(current_positions.keys())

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
                for p in frame_people
            ]
            interaction_report = self.interaction_analyzer.analyze_interactions(
                tracked_people=tracked_candidates,
                detected_objects=detected_objects,
                dt=1.0 / fps,
                timestamp=video_time
            )
            track_interactions = {}
            standalone_alerts = []
            for inter in interaction_report.get("interactions", []):
                tids = inter.get("track_ids", [])
                if tids:
                    for tid in tids:
                        # Keep highest priority interaction per track
                        prev_i = track_interactions.get(tid)
                        if prev_i is None or inter.get("score", 0) >= prev_i.get("score", 0):
                            track_interactions[tid] = inter
                else:
                    standalone_alerts.append(inter)

            # Vehicle intrusion checks against spatial zones
            vehicle_alerts = self.object_detector.evaluate_vehicle_intrusions(
                detected_objects, self.zone_manager, camera_id=camera_id
            )
            standalone_alerts.extend(vehicle_alerts)

            # Custom YOLO Fire/Smoke + Visual Fire/Smoke + Traffic Accident detection
            custom_hazard_alerts = self.object_detector.evaluate_custom_hazards(detected_objects)
            hazard_alerts = custom_hazard_alerts if custom_hazard_alerts else self.hazard_detector.detect_fire_and_smoke(frame)
            accident_alerts = self.hazard_detector.detect_accidents(
                detected_objects, tracked_candidates, dt=1.0 / fps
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

            # ==========================================
            # INDIVIDUAL CONTEXTUAL EVALUATION
            # ==========================================
            for person in frame_people:
                activity = person["activity"]
                confidence = person["confidence"]
                bx1, by1, bx2, by2 = person["box"]
                feet_pos = (float((bx1 + bx2) / 2), float(by2))

                spatial_data = self.zone_manager.evaluate_target(
                    track_id=person["track_id"],
                    feet_position=feet_pos,
                    dt=1.0 / fps,
                    camera_id=camera_id
                )
                person["spatial_data"] = spatial_data

                threat = self.contextual_threat_engine.evaluate(
                    activity_data=activity,
                    spatial_data=spatial_data,
                    crowd_detected=crowd_detected,
                    interaction_data=track_interactions.get(person["track_id"])
                )

                threat_level = threat["threat_level"]
                situational_activity = threat["activity"]
                person["threat_level"] = threat_level
                person["situational_activity"] = situational_activity
                person["threat"] = threat

                last_track_context[person["track_id"]] = {
                    "zone": threat["primary_zone"],
                    "reasons": threat["reasons"]
                }

                completed_event = self.event_manager.update(
                    track_id=person["track_id"],
                    activity=situational_activity,
                    threat_level=threat_level,
                    confidence=confidence,
                    current_time=video_time,
                    score=threat["score"]
                )

                if completed_event:
                    self._enrich_and_record_event(completed_event, last_track_context, results_summary)

            # Standalone object/weapon/vehicle events
            for alert in standalone_alerts:
                syn_tid = f"OBJ_{alert.get('object_id', alert['interaction_type'])}"
                last_track_context[syn_tid] = {
                    "zone": alert.get("zone", "PUBLIC AREA"),
                    "reasons": alert.get("reasons", [])
                }
                completed_event = self.event_manager.update(
                    track_id=syn_tid,
                    activity=alert["interaction_type"],
                    threat_level=alert["threat_level"],
                    confidence=alert.get("confidence", 0.85),
                    current_time=video_time,
                    score=alert.get("score", 5)
                )
                if completed_event:
                    self._enrich_and_record_event(completed_event, last_track_context, results_summary)
                current_track_ids.add(syn_tid)

            # Crowd / Crowd Panic aggregate event stream
            if crowd_detected:
                crowd_label = "CROWD_PANIC" if crowd_panic else "CROWD"
                crowd_threat = self.threat_classifier.classify(crowd_label)
                last_track_context["CROWD"] = {
                    "zone": "PUBLIC AREA",
                    "reasons": [
                        f"{'Crowd panic/scatter' if crowd_panic else 'Dense crowd gathering'} detected "
                        f"({crowd_info['crowd_size']} individuals clustered)"
                    ]
                }
                completed_event = self.event_manager.update(
                    track_id="CROWD",
                    activity=crowd_label,
                    threat_level=crowd_threat["threat_level"],
                    confidence=1.0,
                    current_time=video_time,
                    score=crowd_threat["score"]
                )
                if completed_event:
                    self._enrich_and_record_event(completed_event, last_track_context, results_summary)
                current_track_ids.add("CROWD")

            # ==========================================
            # CLOSE LOST TRACKS
            # ==========================================
            closed_events = self.event_manager.close_missing_tracks(
                current_track_ids,
                video_time
            )
            for event in closed_events:
                self._enrich_and_record_event(event, last_track_context, results_summary)

            # ==========================================
            # ANNOTATED FRAME RENDERING
            # ==========================================
            if writer is not None:
                annotated_frame = frame.copy()
                annotated_frame = self.zone_manager.draw_zones(annotated_frame, camera_id=camera_id)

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

                for person in frame_people:
                    bx1, by1, bx2, by2 = person.get("box", (0, 0, 0, 0))
                    p_threat = person.get("threat_level", "NORMAL")
                    p_status = person["activity"]["status"]
                    p_sit_act = person.get("situational_activity", p_status)
                    p_conf = person["confidence"]
                    p_tid = person["track_id"]
                    p_zone = person.get("spatial_data", {}).get("primary_zone", "PUBLIC AREA")
                    p_zone_badge = f" [{p_zone}]" if p_zone != "PUBLIC AREA" else ""

                    if p_threat == "HIGH RISK":
                        color = (0, 0, 255)
                    elif p_threat == "SUSPICIOUS":
                        color = (0, 165, 255)
                    else:
                        color = (0, 255, 0)

                    kpt = person.get("keypoints")
                    if kpt is not None:
                        SKELETON = [
                            (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
                            (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16)
                        ]
                        for p1, p2 in SKELETON:
                            if kpt[p1][2] > 0.35 and kpt[p2][2] > 0.35:
                                pt1 = (int(kpt[p1][0]), int(kpt[p1][1]))
                                pt2 = (int(kpt[p2][0]), int(kpt[p2][1]))
                                cv2.line(annotated_frame, pt1, pt2, color, 1, cv2.LINE_AA)

                    cv2.rectangle(annotated_frame, (bx1, by1), (bx2, by2), color, 2)
                    p_stat_dur = person["activity"].get("stationary_duration", 0.0)
                    if p_status in ["LOITERING", "SITTING"] or p_stat_dur >= 3.0:
                        label = f"ID:{p_tid} [{p_sit_act}] {p_stat_dur:.1f}s | {int(p_conf * 100)}%{p_zone_badge}"
                    else:
                        label = f"ID:{p_tid} [{p_sit_act}] | {int(p_conf * 100)}%{p_zone_badge}"
                    (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                    cv2.rectangle(annotated_frame, (bx1, max(0, by1 - 22)), (bx1 + lw + 6, max(0, by1)), color, -1)
                    cv2.putText(
                        annotated_frame,
                        label,
                        (bx1 + 3, max(14, by1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 0, 0) if p_threat != "HIGH RISK" else (255, 255, 255),
                        1,
                        cv2.LINE_AA
                    )

                hud = f"AEGIS AI TRACKING | Time: {video_time:.1f}s | Targets: {len(frame_people)}"
                cv2.rectangle(annotated_frame, (10, 8), (420, 36), (15, 20, 26), -1)
                cv2.putText(annotated_frame, hud, (18, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (230, 240, 255), 1, cv2.LINE_AA)

                if crowd_detected:
                    banner_txt = "WARNING: CROWD PANIC" if crowd_panic else "WARNING: CROWD DETECTED"
                    cv2.rectangle(annotated_frame, (10, 42), (320, 70), (0, 0, 200), -1)
                    cv2.putText(annotated_frame, banner_txt, (18, 63), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)

                writer.write(annotated_frame)

            results_summary["frames_processed"] += 1
            frame_number += 1
            if progress_callback:
                progress = int((results_summary["frames_processed"] / total_frames) * 100)
                if progress % 5 == 0:
                    progress_callback(progress)

        cap.release()
        if writer is not None:
            writer.release()
            writer = None
            if temp_raw_path and temp_raw_path.exists():
                try:
                    cmd = [
                        "ffmpeg", "-y",
                        "-i", str(temp_raw_path),
                        "-c:v", "libx264",
                        "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart",
                        str(output_path)
                    ]
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                    if res.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
                        temp_raw_path.unlink(missing_ok=True)
                    else:
                        temp_raw_path.replace(output_path)
                except Exception as e:
                    print(f"[VideoProcessor] FFmpeg remux warning: {e}")
                    temp_raw_path.replace(output_path)

        # ==========================================
        # CLOSE REMAINING ACTIVE EVENTS
        # ==========================================
        video_end_time = frame_number / fps
        final_events = self.event_manager.close_missing_tracks(
            set(),
            video_end_time + self.event_manager.max_missing_time
        )
        for event in final_events:
            self._enrich_and_record_event(event, last_track_context, results_summary)

        # ==========================================
        # CALCULATE EVENT STATISTICS
        # ==========================================
        events = results_summary["events"]
        for event in events:
            event["start_timecode"] = self._format_timecode(event["start_time"])
            event["end_timecode"] = self._format_timecode(event["end_time"])

        results_summary["unique_people"] = len(unique_people)
        results_summary["suspicious_events"] = sum(1 for e in events if e["threat_level"] == "SUSPICIOUS")
        results_summary["high_risk_events"] = sum(1 for e in events if e["threat_level"] == "HIGH RISK")
        results_summary["loitering_events"] = sum(1 for e in events if e["activity"] in ("LOITERING", "RESTRICTED_LOITERING"))
        results_summary["running_events"] = sum(1 for e in events if e["activity"] == "RUNNING")
        results_summary["walking_events"] = sum(1 for e in events if e["activity"] == "WALKING")
        results_summary["crowd_events"] = sum(1 for e in events if e["activity"] in ("CROWD", "CROWD_PANIC"))
        results_summary["fall_events"] = sum(
            1 for e in events if e["activity"] in ("FALL_DETECTED", "LYING_DOWN", "UNCONSCIOUS_FALL")
        )
        results_summary["violence_events"] = sum(
            1 for e in events if e["activity"] in ("FIGHT_DETECTION", "ASSAULT_STRIKE", "AGGRESSIVE_POSTURE", "CHASE_DETECTED")
        )
        results_summary["theft_events"] = sum(
            1 for e in events if e["activity"] in ("PICKPOCKETING", "BAG_SNATCHING", "THEFT_ATTEMPT", "ROBBERY_THREAT")
        )
        results_summary["weapon_events"] = sum(1 for e in events if e["activity"] in ("ARMED_THREAT", "WEAPON_DETECTED"))
        results_summary["intrusion_events"] = sum(
            1 for e in events if e["activity"] in ("INTRUSION", "PERIMETER_BREACH", "TRIPWIRE_BREACH", "ESCAPE_ATTEMPT", "PORTAL_BLOCKAGE")
        )
        results_summary["tampering_events"] = sum(
            1 for e in events if e["activity"] in ("SUSPICIOUS_TAMPERING", "VANDALISM_TAMPERING", "CROUCHING")
        )
        results_summary["distress_events"] = sum(1 for e in events if e["activity"] in ("HANDS_RAISED", "ERRATIC_BEHAVIOR"))
        results_summary["unattended_object_events"] = sum(
            1 for e in events if e["activity"] in ("UNATTENDED_OBJECT", "ABANDONED_BAG", "BAG_LEFT_BEHIND")
        )
        results_summary["vehicle_intrusion_events"] = sum(1 for e in events if e["activity"] == "VEHICLE_INTRUSION")
        results_summary["hazard_events"] = sum(1 for e in events if e["activity"] in ("FIRE_DETECTED", "SMOKE_DETECTED"))
        results_summary["accident_events"] = sum(
            1 for e in events if e["activity"] in ("ACCIDENT_DETECTED", "VEHICLE_COLLISION", "PEDESTRIAN_STRUCK")
        )

        cat_counts = {}
        for e in events:
            cat = e.get("category") or self.threat_classifier.get_category(e["activity"])
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
        results_summary["category_breakdown"] = cat_counts

        if output_path and Path(output_path).exists():
            results_summary["annotated_video_path"] = str(output_path)
            results_summary["has_annotated_video"] = True

        return results_summary

    @staticmethod
    def _format_timecode(seconds):
        total_centiseconds = round(seconds * 100)
        minutes, centiseconds = divmod(total_centiseconds, 6000)
        seconds, centiseconds = divmod(centiseconds, 100)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"
