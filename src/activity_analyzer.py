import math
import time
from collections import defaultdict, deque
from typing import Dict, Any, Optional, Tuple, List
import numpy as np

from src.pose_analyzer import PoseAnalyzer


class ActivityAnalyzer:
    """
    AEGIS Temporal Activity, Posture & Action Analyzer (V2.6).

    Features:
    - Integrates deep Pose/Posture analysis (standing, sitting, crouching, lying down/fall, hands raised).
    - Scale-normalized speed, vertical fall-drop detection, limb strike kinematics (punch/kick),
      tampering/vandalism crouch+hand motion, and erratic pacing reversal detection.
    - Temporal spatial anchor tracking with graceful decay (no abrupt zeroing on minor movements).
    - Retains loitering memory for fast re-trigger within vicinity.
    - Decoupled, scale-aware crowd clustering and crowd panic detection.
    """

    def __init__(
        self,
        movement_threshold=8,
        loitering_time=10,
        retrigger_loitering_time=3.0,
        timer_decay_rate=1.0,
        vicinity_ratio=1.60,
        walking_threshold=32,
        running_threshold=240,
        min_running_frames=4,
        speed_window=8,
        anchor_drift_ratio=0.45,
        anchor_scale_ratio=0.18,
        sitting_aspect_ratio_threshold=2.25,
        crowd_min_people=3,
        crowd_distance=150,
        unconscious_fall_time=5.0
    ):
        self.movement_threshold = movement_threshold
        self.loitering_time = loitering_time
        self.retrigger_loitering_time = retrigger_loitering_time
        self.timer_decay_rate = timer_decay_rate
        self.vicinity_ratio = vicinity_ratio

        self.walking_threshold = walking_threshold
        self.running_threshold = running_threshold
        self.min_running_frames = min_running_frames

        self.speed_window = speed_window
        self.anchor_drift_ratio = anchor_drift_ratio
        self.anchor_scale_ratio = anchor_scale_ratio
        self.sitting_aspect_ratio_threshold = sitting_aspect_ratio_threshold

        # Crowd settings
        self.crowd_min_people = crowd_min_people
        self.crowd_distance = crowd_distance
        self.unconscious_fall_time = unconscious_fall_time

        # Track history
        self.previous_positions = {}
        self.previous_feet = {}
        self.previous_heights = {}
        self.previous_max_heights = {}
        self.previous_times = {}
        self.previous_wrists = {}

        self.anchors = {}
        self.accumulated_stationary_time = defaultdict(float)
        self.continuous_moving_time = defaultdict(float)
        self.was_loitering = defaultdict(bool)

        self.trajectory = defaultdict(
            lambda: deque(maxlen=self.speed_window)
        )
        self.speed_history = self.trajectory
        self.fast_frame_counts = defaultdict(int)

        # Temporal confirmation & action kinematics buffers
        self.geometry_fall_frames = defaultdict(int)
        self.fall_motionless_time = defaultdict(float)
        self.aggressive_frame_counts = defaultdict(int)
        self.crouch_active_wrist_time = defaultdict(float)
        self.velocity_history = defaultdict(lambda: deque(maxlen=24))
        self.reversal_timestamps = defaultdict(lambda: deque(maxlen=12))

        # Pose & Posture Subsystem
        self.pose_analyzer = PoseAnalyzer(
            sitting_aspect_ratio_threshold=self.sitting_aspect_ratio_threshold
        )

    def reset(self):
        self.previous_positions.clear()
        self.previous_feet.clear()
        self.previous_heights.clear()
        self.previous_max_heights.clear()
        self.previous_times.clear()
        self.previous_wrists.clear()
        self.anchors.clear()
        self.accumulated_stationary_time.clear()
        self.continuous_moving_time.clear()
        self.was_loitering.clear()
        self.trajectory.clear()
        self.fast_frame_counts.clear()
        self.geometry_fall_frames.clear()
        self.fall_motionless_time.clear()
        self.aggressive_frame_counts.clear()
        self.crouch_active_wrist_time.clear()
        self.velocity_history.clear()
        self.reversal_timestamps.clear()

    # ==========================================
    # Distance between two points
    # ==========================================

    def calculate_distance(self, position_a, position_b):
        ax, ay = position_a
        bx, by = position_b
        return math.hypot(bx - ax, by - ay)

    # ==========================================
    # Remove old/missing track
    # ==========================================

    def remove_track(self, track_id):
        self.previous_positions.pop(track_id, None)
        self.previous_feet.pop(track_id, None)
        self.previous_heights.pop(track_id, None)
        self.previous_max_heights.pop(track_id, None)
        self.previous_times.pop(track_id, None)
        self.previous_wrists.pop(track_id, None)
        self.anchors.pop(track_id, None)
        self.accumulated_stationary_time.pop(track_id, None)
        self.continuous_moving_time.pop(track_id, None)
        self.was_loitering.pop(track_id, None)
        self.trajectory.pop(track_id, None)
        self.fast_frame_counts.pop(track_id, None)
        self.geometry_fall_frames.pop(track_id, None)
        self.fall_motionless_time.pop(track_id, None)
        self.aggressive_frame_counts.pop(track_id, None)
        self.crouch_active_wrist_time.pop(track_id, None)
        self.velocity_history.pop(track_id, None)
        self.reversal_timestamps.pop(track_id, None)

    def _compute_wrist_speed_ratio(
        self,
        track_id: Any,
        wrists: Dict[str, Optional[Tuple[float, float]]],
        ref_h: float,
        dt_frame: float
    ) -> float:
        """Compute peak wrist translation speed normalized by body height (body-heights/sec)."""
        prev_wrists = self.previous_wrists.get(track_id)
        self.previous_wrists[track_id] = wrists
        if not prev_wrists or dt_frame <= 0.001:
            return 0.0

        max_ratio = 0.0
        for side in ("left", "right"):
            cur = wrists.get(side)
            prv = prev_wrists.get(side)
            if cur is not None and prv is not None:
                dist = math.hypot(cur[0] - prv[0], cur[1] - prv[1])
                # Ignore micro-jitter (< 3% of body height)
                if dist > max(3.0, 0.025 * ref_h):
                    spd_ratio = (dist / dt_frame) / max(ref_h, 35.0)
                    max_ratio = max(max_ratio, spd_ratio)
        return max_ratio

    # ==========================================
    # Analyze individual activity, posture & actions
    # ==========================================

    def analyze(
        self,
        track_id,
        current_position,
        current_time=None,
        box=None,
        keypoints=None
    ):
        if current_time is None:
            current_time = time.time()

        status = "NORMAL"
        activity_confidence = 0.95

        stationary_duration = 0.0
        movement_speed = 0.0
        average_speed = 0.0
        wrist_speed_ratio = 0.0
        is_striking = False
        is_erratic = False
        vx, vy = 0.0, 0.0

        cx, cy = current_position
        box_h = None
        box_w = None
        feet_pos = (float(cx), float(cy))

        if box is not None:
            bx1, by1, bx2, by2 = box
            box_w = max(1.0, float(bx2 - bx1))
            box_h = max(1.0, float(by2 - by1))
            feet_pos = (float(cx), float(by2))

        ref_h = box_h or 100.0
        prev_max_h = self.previous_max_heights.get(track_id, ref_h)
        self.previous_max_heights[track_id] = max(prev_max_h * 0.995, ref_h)

        # Run Pose & Posture Analyzer
        pose_res = self.pose_analyzer.analyze(bbox=box, keypoints=keypoints)
        posture = pose_res["posture"]
        has_kpts = pose_res.get("has_keypoints", False)

        # Anchor initialization for spatial vicinity loitering
        if track_id not in self.anchors:
            self.anchors[track_id] = {
                "pos": (float(cx), float(cy)),
                "feet": feet_pos,
                "height": ref_h,
                "time": current_time
            }

        traj = self.trajectory[track_id]
        prev_t = self.previous_times.get(track_id, current_time)
        dt_frame = max(0.001, min(1.0, current_time - prev_t)) if current_time > prev_t else 0.04

        # Wrist kinematics for strike / tampering detection
        wrist_speed_ratio = self._compute_wrist_speed_ratio(
            track_id, pose_res.get("wrists", {}), ref_h, dt_frame
        )

        # Sudden vertical drop detection (helps confirm falls even with partial occlusion)
        prev_pos = self.previous_positions.get(track_id)
        sudden_drop = False
        if prev_pos is not None and dt_frame > 0.001:
            vy_inst = (cy - prev_pos[1]) / dt_frame
            if vy_inst >= 1.1 * prev_max_h and ref_h < 0.72 * prev_max_h:
                sudden_drop = True

        if pose_res["is_lying_down"]:
            if has_kpts or sudden_drop:
                self.geometry_fall_frames[track_id] = 3
            else:
                self.geometry_fall_frames[track_id] += 1
        else:
            self.geometry_fall_frames[track_id] = max(0, self.geometry_fall_frames[track_id] - 1)

        fall_confirmed = pose_res["is_lying_down"] and (
            has_kpts or sudden_drop or self.geometry_fall_frames[track_id] >= 3
        )

        # Track motionless unconscious time on ground
        if fall_confirmed:
            body_shift = self.calculate_distance(prev_pos, (cx, cy)) if prev_pos is not None else 0.0
            if body_shift <= max(6.0, 0.05 * ref_h) and wrist_speed_ratio < 0.4:
                self.fall_motionless_time[track_id] += dt_frame
            else:
                self.fall_motionless_time[track_id] = max(0.0, self.fall_motionless_time[track_id] - 0.5 * dt_frame)
        else:
            self.fall_motionless_time[track_id] = 0.0

        # Strike / Kick / Aggressive action evaluation (high threshold to prevent walking arm-swing false positives)
        arm_ext = pose_res.get("arm_extension_ratio", 0.0)
        high_kick = pose_res.get("high_kick", False)
        raw_strike = (
            not pose_res["is_crouching"]
            and (
                (wrist_speed_ratio >= 2.6 and arm_ext >= 1.15)
                or high_kick
                or (pose_res.get("single_hand_raised", False) and wrist_speed_ratio >= 2.2)
            )
        )
        if raw_strike and not fall_confirmed:
            self.aggressive_frame_counts[track_id] += 1
        else:
            self.aggressive_frame_counts[track_id] = max(0, self.aggressive_frame_counts[track_id] - 1)
        is_striking = self.aggressive_frame_counts[track_id] >= 2

        # Immediate postural threats evaluate on any frame
        if fall_confirmed:
            if self.fall_motionless_time[track_id] >= self.unconscious_fall_time:
                status = "UNCONSCIOUS_FALL"
                activity_confidence = min(0.98, pose_res.get("confidence", 0.94) + 0.03)
            else:
                status = "FALL_DETECTED"
                activity_confidence = pose_res.get("confidence", 0.94)
        elif pose_res["is_hands_raised"] and has_kpts:
            status = "HANDS_RAISED"
            activity_confidence = pose_res.get("confidence", 0.93)
        elif len(traj) > 0:
            t_ref, pos_ref, feet_ref, h_ref = traj[0]
            dt = max(0.01, current_time - t_ref)

            # 1. Centroid displacement
            d_center = self.calculate_distance(pos_ref, (cx, cy))
            # 2. Ground contact (feet) displacement
            d_feet = self.calculate_distance(feet_ref, feet_pos)
            # 3. Scale/height expansion/shrinkage along depth (Z) axis
            d_height = abs(ref_h - h_ref)

            # Composite motion: lateral translation + ground contact + optical depth expansion
            d_motion = max(d_center, d_feet) + 1.5 * d_height
            deadband = max(self.movement_threshold, ref_h * 0.03)

            if d_motion < deadband:
                movement_speed = 0.0
            else:
                movement_speed = d_motion / dt

            average_speed = movement_speed

            # Smoothed velocity & erratic pacing / direction reversal tracking
            # Only record meaningful translation above deadband so 1-3px YOLO jitter never counts as pacing
            if movement_speed > 0.0:
                vx = (cx - pos_ref[0]) / dt
                vy = (cy - pos_ref[1]) / dt
            else:
                vx, vy = 0.0, 0.0

            vel_hist = self.velocity_history[track_id]
            vel_mag = math.hypot(vx, vy)
            min_pace_speed = max(self.walking_threshold, 0.35 * ref_h)
            if movement_speed > 0.0 and vel_mag > min_pace_speed:
                if len(vel_hist) >= 3:
                    prev_vx, prev_vy = vel_hist[-3]
                    prev_mag = math.hypot(prev_vx, prev_vy)
                    if prev_mag > min_pace_speed:
                        cos_a = (vx * prev_vx + vy * prev_vy) / (vel_mag * prev_mag)
                        if cos_a < -0.35:
                            rev_q = self.reversal_timestamps[track_id]
                            if not rev_q or (current_time - rev_q[-1]) >= 0.35:
                                rev_q.append(current_time)
                vel_hist.append((vx, vy))

            # Prune old reversals (> 4.5s)
            rev_q = self.reversal_timestamps[track_id]
            while rev_q and (current_time - rev_q[0]) > 4.5:
                rev_q.popleft()
            is_erratic = len(rev_q) >= 3

            # ========================================================
            # Spatial Anchor Tracking & Graceful Timer Decay
            # ========================================================
            anchor = self.anchors[track_id]
            anchor_feet_dist = self.calculate_distance(anchor["feet"], feet_pos)
            anchor_pos_dist = self.calculate_distance(anchor["pos"], (cx, cy))
            anchor_dist = max(anchor_feet_dist, anchor_pos_dist)
            anchor_scale_change = abs(ref_h - anchor["height"]) / max(anchor["height"], 1.0)

            vicinity_break_dist = ref_h * self.vicinity_ratio

            speed_ratio = movement_speed / max(ref_h, 35.0)
            is_fast = False
            is_walking = False

            # Scale-normalized running: >= 1.6 body-heights/sec (floor 105 px/s)
            # OR >= running_threshold with meaningful relative speed (>= 1.2)
            if (speed_ratio >= 1.6 and movement_speed >= 105.0) or (
                movement_speed >= self.running_threshold and speed_ratio >= 1.2
            ):
                is_fast = True
            elif speed_ratio >= 0.22 or movement_speed >= self.walking_threshold:
                is_walking = True

            if is_fast:
                self.fast_frame_counts[track_id] += 1
            else:
                self.fast_frame_counts[track_id] = max(0, self.fast_frame_counts[track_id] - 1)

            # ----------------------------------------------------
            # Motion vs Stationary Accumulation Logic
            # ----------------------------------------------------
            if is_fast or is_walking:
                self.continuous_moving_time[track_id] += dt_frame

                if (
                    anchor_dist <= vicinity_break_dist
                    and anchor_scale_change <= self.anchor_scale_ratio
                    and self.continuous_moving_time[track_id] < 3.0
                ):
                    self.accumulated_stationary_time[track_id] = max(
                        0.0,
                        self.accumulated_stationary_time[track_id] - self.timer_decay_rate * dt_frame
                    )
                    anchor["pos"] = (0.92 * anchor["pos"][0] + 0.08 * cx, 0.92 * anchor["pos"][1] + 0.08 * cy)
                    anchor["feet"] = (0.92 * anchor["feet"][0] + 0.08 * feet_pos[0], 0.92 * anchor["feet"][1] + 0.08 * feet_pos[1])
                else:
                    self.accumulated_stationary_time[track_id] = max(
                        0.0,
                        self.accumulated_stationary_time[track_id] - 3.0 * self.timer_decay_rate * dt_frame
                    )
                    if (
                        self.continuous_moving_time[track_id] >= 3.0
                        or anchor_dist > vicinity_break_dist
                        or anchor_scale_change > self.anchor_scale_ratio
                    ):
                        self.accumulated_stationary_time[track_id] = 0.0
                        self.was_loitering[track_id] = False
                        self.anchors[track_id] = {
                            "pos": (float(cx), float(cy)),
                            "feet": feet_pos,
                            "height": ref_h,
                            "time": current_time
                        }
            else:
                self.continuous_moving_time[track_id] = 0.0
                self.accumulated_stationary_time[track_id] += dt_frame

                anchor["pos"] = (0.96 * anchor["pos"][0] + 0.04 * cx, 0.96 * anchor["pos"][1] + 0.04 * cy)
                anchor["feet"] = (0.96 * anchor["feet"][0] + 0.04 * feet_pos[0], 0.96 * anchor["feet"][1] + 0.04 * feet_pos[1])

            stationary_duration = self.accumulated_stationary_time[track_id]

            # Track active wrist movement while crouching (tampering/vandalism signature)
            if pose_res["is_crouching"] and wrist_speed_ratio >= 0.35:
                self.crouch_active_wrist_time[track_id] += dt_frame
            elif not pose_res["is_crouching"]:
                self.crouch_active_wrist_time[track_id] = 0.0

            # ========================================================
            # Activity, Action & Threat Decision Hierarchy
            # ========================================================
            # 1. Postural emergency: Fall / Unconscious Lying down
            if fall_confirmed:
                if self.fall_motionless_time[track_id] >= self.unconscious_fall_time:
                    status = "UNCONSCIOUS_FALL"
                    activity_confidence = min(0.98, pose_res.get("confidence", 0.94) + 0.03)
                else:
                    status = "FALL_DETECTED"
                    activity_confidence = pose_res.get("confidence", 0.94)

            # 2. Hostile / Distress gesture: Hands raised
            elif pose_res["is_hands_raised"]:
                status = "HANDS_RAISED"
                activity_confidence = pose_res.get("confidence", 0.93)

            # 3. Aggressive Strike / Kick posture
            elif is_striking:
                status = "AGGRESSIVE_POSTURE"
                activity_confidence = min(0.96, 0.80 + 0.05 * self.aggressive_frame_counts[track_id])

            # 4. Dynamic fast travel: Running
            elif self.fast_frame_counts[track_id] >= self.min_running_frames:
                status = "RUNNING"
                activity_confidence = min(0.98, 0.75 + 0.05 * self.fast_frame_counts[track_id])

            # 5. Active Crouching with hand manipulation -> Tampering
            elif pose_res["is_crouching"] and self.crouch_active_wrist_time[track_id] >= 1.2:
                status = "SUSPICIOUS_TAMPERING"
                activity_confidence = min(0.96, 0.85 + 0.04 * min(3.0, self.crouch_active_wrist_time[track_id]))

            # 6. Crouching / Squatting (stealth / sneaking)
            elif pose_res["is_crouching"] and stationary_duration >= 2.0:
                status = "CROUCHING"
                activity_confidence = min(0.95, 0.82 + 0.04 * min(3.0, stationary_duration))

            # 7. Erratic pacing / agitated direction reversals
            elif is_erratic:
                status = "ERRATIC_BEHAVIOR"
                activity_confidence = 0.86

            # 8. Seated posture maintained in place
            elif pose_res["is_sitting"] and stationary_duration >= 2.0:
                status = "SITTING"
                if stationary_duration >= self.loitering_time:
                    progress = (stationary_duration - self.loitering_time) / self.loitering_time
                    activity_confidence = min(0.99, 0.85 + 0.10 * min(1.0, progress))
                else:
                    activity_confidence = 0.90

            # 9. Loitering: Upright standing or pacing retained in vicinity
            elif (
                (stationary_duration >= self.loitering_time) or
                (
                    self.was_loitering[track_id]
                    and (stationary_duration >= self.retrigger_loitering_time or stationary_duration >= self.loitering_time)
                    and self.continuous_moving_time[track_id] < 1.0
                )
            ) and not pose_res["is_sitting"]:
                status = "LOITERING"
                self.was_loitering[track_id] = True
                progress = (stationary_duration - self.retrigger_loitering_time) / self.loitering_time
                activity_confidence = min(0.99, 0.75 + 0.20 * min(1.0, max(0.0, progress)))

            # 10. Walking: active translation across space
            elif is_walking:
                status = "WALKING"
                activity_confidence = 0.90

            else:
                status = "NORMAL"
                activity_confidence = 0.95

        # Update trajectory buffer
        traj.append((current_time, (float(cx), float(cy)), feet_pos, ref_h))

        # Save previous frame states
        self.previous_positions[track_id] = current_position
        self.previous_feet[track_id] = feet_pos
        self.previous_heights[track_id] = ref_h
        self.previous_times[track_id] = current_time

        return {
            "track_id": track_id,
            "status": status,
            "posture": posture,
            "confidence": round(activity_confidence, 2),
            "stationary_duration": round(stationary_duration, 1),
            "movement_speed": round(movement_speed, 1),
            "average_speed": round(average_speed, 1),
            "has_keypoints": has_kpts,
            # Enriched biomechanical telemetry for relational / contextual engines
            "box_height": round(ref_h, 1),
            "velocity": (round(vx, 1), round(vy, 1)),
            "wrist_speed_ratio": round(wrist_speed_ratio, 2),
            "arm_extension_ratio": pose_res.get("arm_extension_ratio", 0.0),
            "extended_wrist": pose_res.get("extended_wrist"),
            "is_striking": is_striking,
            "high_kick": high_kick,
            "is_erratic": is_erratic,
            "is_hands_raised": pose_res.get("is_hands_raised", False),
        }

    # ==========================================
    # Crowd & Crowd Panic Detection
    # ==========================================

    def detect_crowd(self, current_positions, boxes: Optional[Dict[Any, Tuple[float, float, float, float]]] = None):
        """Detect dense crowd clustering using adaptive scale-aware distance."""
        return self.analyze_crowd(current_positions, boxes=boxes)["crowd_detected"]

    def analyze_crowd(
        self,
        current_positions: Dict[Any, Tuple[float, float]],
        statuses: Optional[Dict[Any, str]] = None,
        boxes: Optional[Dict[Any, Tuple[float, float, float, float]]] = None,
    ) -> Dict[str, Any]:
        """
        Evaluate crowd clustering and distinguish peaceful gathering (CROWD)
        from stampede/scatter (CROWD_PANIC when >=3 clustered people run simultaneously).
        """
        if len(current_positions) < self.crowd_min_people:
            return {"crowd_detected": False, "crowd_panic": False, "crowd_size": 0}

        # Scale crowd distance adaptively if people are large/close in frame
        heights: List[float] = []
        if boxes:
            for b in boxes.values():
                heights.append(max(1.0, float(b[3] - b[1])))
        else:
            for tid in current_positions:
                if tid in self.previous_heights:
                    heights.append(self.previous_heights[tid])

        effective_dist = float(self.crowd_distance)
        if heights:
            heights_sorted = sorted(heights)
            median_h = heights_sorted[len(heights_sorted) // 2]
            effective_dist = max(effective_dist, 1.15 * median_h)

        crowd_people = set()
        track_ids = list(current_positions.keys())

        for i in range(len(track_ids)):
            for j in range(i + 1, len(track_ids)):
                track_a = track_ids[i]
                track_b = track_ids[j]
                distance = self.calculate_distance(current_positions[track_a], current_positions[track_b])
                if distance <= effective_dist:
                    crowd_people.add(track_a)
                    crowd_people.add(track_b)

        crowd_detected = len(crowd_people) >= self.crowd_min_people
        crowd_panic = False
        if crowd_detected and statuses:
            running_in_crowd = sum(
                1 for tid in crowd_people
                if statuses.get(tid) in ("RUNNING", "ESCAPE_ATTEMPT", "AGGRESSIVE_POSTURE")
            )
            if running_in_crowd >= self.crowd_min_people:
                crowd_panic = True

        return {
            "crowd_detected": crowd_detected,
            "crowd_panic": crowd_panic,
            "crowd_size": len(crowd_people),
            "crowd_track_ids": sorted(crowd_people, key=lambda x: str(x))
        }
