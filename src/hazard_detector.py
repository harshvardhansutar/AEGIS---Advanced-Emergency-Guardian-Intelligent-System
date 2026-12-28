import math
from collections import deque
from typing import Dict, List, Any, Optional, Tuple
import cv2
import numpy as np


VEHICLE_CLASSES = {"bicycle", "car", "motorcycle", "bus", "truck"}


class HazardDetector:
    """
    AEGIS Environmental Hazard & Accident Detection Engine.
    Detects:
      1. FIRE_DETECTED: Multi-channel HSV + YCrCb flame segmentation with temporal flicker verification
         (rejects static red/orange shirts, walls, or taillights).
      2. SMOKE_DETECTED: Low-saturation hazy expansion with reduced texture contrast across frames.
      3. ACCIDENT_DETECTED: Vehicle-pedestrian impact, vehicle-vehicle collision with sharp deceleration,
         or crashed rider/cyclist paired with fallen posture.
    """

    def __init__(
        self,
        fire_min_area_ratio: float = 0.0045,
        fire_confirm_frames: int = 3,
        smoke_min_area_ratio: float = 0.045,
        smoke_confirm_frames: int = 8,
    ):
        self.fire_min_area_ratio = fire_min_area_ratio
        self.fire_confirm_frames = fire_confirm_frames
        self.smoke_min_area_ratio = smoke_min_area_ratio
        self.smoke_confirm_frames = smoke_confirm_frames

        self._prev_gray: Optional[np.ndarray] = None
        self._prev_fire_mask: Optional[np.ndarray] = None
        self._fire_streak = 0
        self._smoke_streak = 0

        # Vehicle speed tracking: obj_id -> {"center": (x,y), "speed": float, "peak_speed": float, "history": deque}
        self.vehicle_states: Dict[str, Dict[str, Any]] = {}

    def reset(self):
        self._prev_gray = None
        self._prev_fire_mask = None
        self._fire_streak = 0
        self._smoke_streak = 0
        self.vehicle_states.clear()

    @staticmethod
    def _boxes_overlap(
        b1: Optional[Tuple[float, float, float, float]],
        b2: Optional[Tuple[float, float, float, float]],
        pad: float = 8.0
    ) -> bool:
        if not b1 or not b2 or len(b1) < 4 or len(b2) < 4:
            return False
        x1 = max(b1[0] - pad, b2[0] - pad)
        y1 = max(b1[1] - pad, b2[1] - pad)
        x2 = min(b1[2] + pad, b2[2] + pad)
        y2 = min(b1[3] + pad, b2[3] + pad)
        return (x2 > x1) and (y2 > y1)

    def detect_fire_and_smoke(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """
        Analyze BGR frame for active flickering flames (`FIRE_DETECTED`)
        and expanding hazy smoke plumes (`SMOKE_DETECTED`).
        """
        if frame is None or frame.size == 0:
            return []

        h, w = frame.shape[:2]
        # Downscale for speed and noise smoothing
        proc_w, proc_h = 320, max(180, int(320 * h / max(w, 1)))
        small = cv2.resize(frame, (proc_w, proc_h), interpolation=cv2.INTER_AREA)
        scale_x = w / float(proc_w)
        scale_y = h / float(proc_h)
        total_pixels = float(proc_w * proc_h)

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        # ----------------------------------------------------
        # 1. Fire Segmentation (HSV + YCrCb flame rule)
        # ----------------------------------------------------
        H, S, V = cv2.split(hsv)
        Y, Cr, Cb = cv2.split(ycrcb)

        # Flame pixels: orange-yellow-red hue, high saturation/brightness, and YCrCb redness > blueness
        hue_match = (H <= 26) | (H >= 170)
        hsv_fire = hue_match & (S >= 120) & (V >= 175)
        ycrcb_fire = (Y >= 140) & (Cr >= 145) & (Cr > Cb + 25) & (Y >= Cb + 30)
        fire_mask = (hsv_fire & ycrcb_fire).astype(np.uint8) * 255

        kernel = np.ones((3, 3), np.uint8)
        fire_mask = cv2.morphologyEx(fire_mask, cv2.MORPH_OPEN, kernel)
        fire_mask = cv2.dilate(fire_mask, kernel, iterations=1)

        fire_area_ratio = float(np.count_nonzero(fire_mask)) / total_pixels

        # Temporal flicker verification: flame edges/intensity must change dynamically
        flicker_confirmed = False
        if self._prev_gray is not None and self._prev_fire_mask is not None:
            frame_diff = cv2.absdiff(gray, self._prev_gray)
            mask_xor = cv2.bitwise_xor(fire_mask, self._prev_fire_mask)
            overlap_fire = cv2.bitwise_or(fire_mask, self._prev_fire_mask)
            fire_px = max(1, int(np.count_nonzero(overlap_fire)))
            # Flicker ratio: pixels inside flame region with brightness/shape change
            active_motion = cv2.bitwise_and(frame_diff, overlap_fire)
            motion_px = int(np.count_nonzero(active_motion > 10))
            xor_px = int(np.count_nonzero(mask_xor))
            if (motion_px / fire_px) >= 0.08 or (xor_px / fire_px) >= 0.06:
                flicker_confirmed = True

        alerts: List[Dict[str, Any]] = []

        if self._prev_fire_mask is not None and fire_area_ratio >= self.fire_min_area_ratio and flicker_confirmed:
            self._fire_streak += 1
        else:
            self._fire_streak = max(0, self._fire_streak - 1)

        if self._fire_streak >= self.fire_confirm_frames:
            contours, _ = cv2.findContours(fire_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                fx, fy, fw, fh = cv2.boundingRect(largest)
                orig_box = [
                    int(fx * scale_x),
                    int(fy * scale_y),
                    int((fx + fw) * scale_x),
                    int((fy + fh) * scale_y),
                ]
                conf = min(0.97, 0.78 + min(0.18, fire_area_ratio * 4.0))
                alerts.append({
                    "interaction_type": "FIRE_DETECTED",
                    "object_id": "HAZARD_FIRE",
                    "class_name": "fire",
                    "confidence": round(conf, 2),
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "box": orig_box,
                    "reasons": [
                        f"Active flickering fire signature detected ({fire_area_ratio * 100:.1f}% frame coverage)"
                    ]
                })

        # ----------------------------------------------------
        # 2. Smoke Segmentation (low-sat bright/gray haze plume + upward/expanding motion)
        # ----------------------------------------------------
        smoke_candidates = ((S <= 32) & (V >= 135) & (V <= 225)).astype(np.uint8) * 255
        if self._prev_gray is not None:
            diff_gray = cv2.absdiff(gray, self._prev_gray)
            moving = (diff_gray >= 10).astype(np.uint8) * 255
            lap = np.abs(cv2.Laplacian(gray, cv2.CV_16S))
            smooth_region = (lap <= 12).astype(np.uint8) * 255
            smoke_mask = smoke_candidates & moving & smooth_region
            smoke_area_ratio = float(np.count_nonzero(smoke_mask)) / total_pixels

            largest_contour_ratio = 0.0
            largest = None
            if smoke_area_ratio >= self.smoke_min_area_ratio:
                contours, _ = cv2.findContours(smoke_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    largest = max(contours, key=cv2.contourArea)
                    largest_contour_ratio = float(cv2.contourArea(largest)) / total_pixels

            if smoke_area_ratio >= self.smoke_min_area_ratio and largest_contour_ratio >= 0.025:
                self._smoke_streak += 1
            else:
                self._smoke_streak = max(0, self._smoke_streak - 1)

            if self._smoke_streak >= self.smoke_confirm_frames and largest is not None:
                sx, sy, sw, sh = cv2.boundingRect(largest)
                orig_box = [
                    int(sx * scale_x),
                    int(sy * scale_y),
                    int((sx + sw) * scale_x),
                    int((sy + sh) * scale_y),
                ]
                alerts.append({
                    "interaction_type": "SMOKE_DETECTED",
                    "object_id": "HAZARD_SMOKE",
                    "class_name": "smoke",
                    "confidence": 0.82,
                    "threat_level": "HIGH RISK",
                    "score": 4,
                    "box": orig_box,
                    "reasons": [
                        f"Dynamic smoke/haze plume detected ({smoke_area_ratio * 100:.1f}% frame motion)"
                    ]
                })

        self._prev_gray = gray
        self._prev_fire_mask = fire_mask
        return alerts

    # ========================================================
    # 3. Vehicle & Traffic Accident Detection
    # ========================================================

    def detect_accidents(
        self,
        detected_objects: List[Dict[str, Any]],
        tracked_people: List[Dict[str, Any]],
        dt: float = 0.04
    ) -> List[Dict[str, Any]]:
        """
        Tracks vehicles and evaluates:
          - Vehicle <-> Person collision (overlap + fall or sharp deceleration)
          - Vehicle <-> Vehicle collision (overlap + sharp deceleration from moving speed)
          - Fallen cyclist/motorcyclist next to bike/motorcycle
        """
        vehicles = [
            obj for obj in detected_objects
            if obj.get("class_name", "").lower() in VEHICLE_CLASSES and len(obj.get("box", [])) >= 4
        ]
        if not vehicles:
            return []

        dt = max(0.01, float(dt))
        active_vids = set()

        # Update vehicle kinematics
        for v in vehicles:
            vid = str(v["id"])
            active_vids.add(vid)
            cx, cy = v["center"]
            if vid not in self.vehicle_states:
                self.vehicle_states[vid] = {
                    "center": (cx, cy),
                    "speed": 0.0,
                    "peak_speed": 0.0,
                    "speeds": deque(maxlen=15),
                    "decelerated": False,
                }
                continue

            st = self.vehicle_states[vid]
            prev_x, prev_y = st["center"]
            inst_speed = math.hypot(cx - prev_x, cy - prev_y) / dt
            st["center"] = (cx, cy)
            st["speeds"].append(inst_speed)
            avg_spd = sum(st["speeds"]) / len(st["speeds"])
            st["speed"] = avg_spd
            st["peak_speed"] = max(st["peak_speed"] * 0.96, avg_spd)
            st["decelerated"] = st["peak_speed"] >= 45.0 and avg_spd <= 0.4 * st["peak_speed"]

        # Purge stale vehicles
        for old_id in list(self.vehicle_states.keys()):
            if old_id not in active_vids:
                self.vehicle_states.pop(old_id, None)

        alerts: List[Dict[str, Any]] = []

        # A. Vehicle <-> Person Accident / Rider Crash
        for v in vehicles:
            vid = str(v["id"])
            vbox = v["box"]
            vcls = v["class_name"].lower()
            vst = self.vehicle_states.get(vid, {})

            for p in tracked_people:
                pbox = p.get("box")
                pstatus = p.get("status", "NORMAL")
                p_fallen = pstatus in ("FALL_DETECTED", "LYING_DOWN", "UNCONSCIOUS_FALL")
                overlap = self._boxes_overlap(vbox, pbox, pad=12.0)

                if overlap and (p_fallen or vst.get("decelerated", False)):
                    alerts.append({
                        "interaction_type": "ACCIDENT_DETECTED",
                        "track_ids": [p["track_id"]],
                        "object_id": f"ACC_{vid}_{p['track_id']}",
                        "class_name": vcls,
                        "confidence": 0.90,
                        "threat_level": "HIGH RISK",
                        "score": 5,
                        "box": vbox,
                        "reasons": [
                            f"Traffic accident / impact detected between {vcls} and Track #{p['track_id']} "
                            f"({'person collapsed on ground' if p_fallen else 'sudden impact deceleration'})"
                        ]
                    })
                elif vcls in ("bicycle", "motorcycle") and p_fallen:
                    dist = math.hypot(v["center"][0] - p["center"][0], v["center"][1] - p["center"][1])
                    if dist <= 130.0:
                        alerts.append({
                            "interaction_type": "ACCIDENT_DETECTED",
                            "track_ids": [p["track_id"]],
                            "object_id": f"ACC_{vid}_{p['track_id']}",
                            "class_name": vcls,
                            "confidence": 0.88,
                            "threat_level": "HIGH RISK",
                            "score": 5,
                            "box": vbox,
                            "reasons": [
                                f"Rider crash detected: Track #{p['track_id']} fallen adjacent to {vcls}"
                            ]
                        })

        # B. Vehicle <-> Vehicle Collision
        for i in range(len(vehicles)):
            v1 = vehicles[i]
            st1 = self.vehicle_states.get(str(v1["id"]), {})
            for j in range(i + 1, len(vehicles)):
                v2 = vehicles[j]
                st2 = self.vehicle_states.get(str(v2["id"]), {})
                if self._boxes_overlap(v1["box"], v2["box"], pad=4.0):
                    if st1.get("decelerated") or st2.get("decelerated"):
                        alerts.append({
                            "interaction_type": "ACCIDENT_DETECTED",
                            "track_ids": [],
                            "object_id": f"COLL_{v1['id']}_{v2['id']}",
                            "class_name": f"{v1['class_name']}-{v2['class_name']}",
                            "confidence": 0.87,
                            "threat_level": "HIGH RISK",
                            "score": 5,
                            "box": v1["box"],
                            "reasons": [
                                f"Vehicle collision detected between {v1['class_name']} and {v2['class_name']} "
                                f"(box overlap + abrupt deceleration)"
                            ]
                        })

        return alerts
