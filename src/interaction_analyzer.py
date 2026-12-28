import math
import time
from typing import Dict, List, Tuple, Optional, Any
from collections import deque


class InteractionType:
    CHASE = "CHASE_DETECTED"
    FIGHT = "FIGHT_DETECTION"
    UNATTENDED_OBJECT = "UNATTENDED_OBJECT"
    ABANDONED_BAG = "ABANDONED_BAG"
    BAG_LEFT_BEHIND = "BAG_LEFT_BEHIND"
    ASSAULT_STRIKE = "ASSAULT_STRIKE"
    ROBBERY_THREAT = "ROBBERY_THREAT"
    PICKPOCKETING = "PICKPOCKETING"
    BAG_SNATCHING = "BAG_SNATCHING"
    THEFT_ATTEMPT = "THEFT_ATTEMPT"
    ARMED_THREAT = "ARMED_THREAT"
    WEAPON_DETECTED = "WEAPON_DETECTED"
    VEHICLE_INTRUSION = "VEHICLE_INTRUSION"
    ACCIDENT_DETECTED = "ACCIDENT_DETECTED"
    FIRE_DETECTED = "FIRE_DETECTED"
    SMOKE_DETECTED = "SMOKE_DETECTED"


WEAPON_CLASSES = {
    "knife", "scissors", "baseball bat", "gun", "pistol", "rifle",
    "handgun", "firearm", "weapon", "blade", "machete", "weapon_gun", "weapon_knife"
}
LUGGAGE_CLASSES = {"backpack", "handbag", "suitcase", "bag", "luggage", "duffel", "package", "box"}
VEHICLE_CLASSES = {"car", "motorcycle", "bicycle", "bus", "truck"}


class InteractionAnalyzer:
    """
    AEGIS Relational & Crime Interaction Intelligence Engine (V2.6).
    Evaluates multi-entity relationships across space, pose kinematics, and time:
      1. Person <-> Person: Pursuit / Chasing (`CHASE_DETECTED`)
      2. Person <-> Person: Physical Altercation / Fighting (`FIGHT_DETECTION`)
      3. Person <-> Person: Direct Strike / Kick Assault (`ASSAULT_STRIKE`)
      4. Person <-> Person: Hold-up / Surrender Threat (`ROBBERY_THREAT`)
      5. Person <-> Person: Stealth Reach / Pickpocketing (`PICKPOCKETING`)
      6. Person <-> Object: Unattended Luggage (`UNATTENDED_OBJECT`) & Snatching (`BAG_SNATCHING`)
      7. Person <-> Weapon: Armed Threat / Weapon Brandishing (`ARMED_THREAT`, `WEAPON_DETECTED`)
    """

    def __init__(
        self,
        # Chasing parameters
        chase_min_speed: float = 60.0,
        chase_min_duration: float = 1.0,
        chase_max_initial_dist: float = 350.0,
        chase_min_angle_cos: float = 0.4,
        # Fight parameters
        fight_proximity_dist: float = 85.0,
        fight_min_kinetic_variance: float = 25.0,
        fight_min_duration: float = 1.2,
        # Unattended Object parameters
        luggage_association_dist: float = 130.0,
        luggage_abandon_dist: float = 220.0,
        unattended_time_threshold: float = 5.0
    ):
        self.chase_min_speed = chase_min_speed
        self.chase_min_duration = chase_min_duration
        self.chase_max_initial_dist = chase_max_initial_dist
        self.chase_min_angle_cos = chase_min_angle_cos

        self.fight_proximity_dist = fight_proximity_dist
        self.fight_min_kinetic_variance = fight_min_kinetic_variance
        self.fight_min_duration = fight_min_duration

        self.luggage_association_dist = luggage_association_dist
        self.luggage_abandon_dist = luggage_abandon_dist
        self.unattended_time_threshold = unattended_time_threshold

        # Historical state buffers
        self.person_trajectories: Dict[int, deque] = {}

        # Pair interactions: (min_id, max_id) -> state dict
        self.pair_chase_state: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self.pair_fight_state: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self.pair_pickpocket_state: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self.pair_robbery_state: Dict[Tuple[int, int], Dict[str, Any]] = {}

        # Object tracking & ownership
        self.tracked_objects: Dict[str, Dict[str, Any]] = {}

    def reset(self):
        """Resets all relational tracking buffers."""
        self.person_trajectories.clear()
        self.pair_chase_state.clear()
        self.pair_fight_state.clear()
        self.pair_pickpocket_state.clear()
        self.pair_robbery_state.clear()
        self.tracked_objects.clear()

    # ========================================================
    # Geometry Helpers
    # ========================================================

    @staticmethod
    def _box_height(box: Optional[Tuple[float, float, float, float]]) -> float:
        if not box or len(box) < 4:
            return 100.0
        return max(30.0, float(box[3] - box[1]))

    @staticmethod
    def _boxes_overlap(
        b1: Optional[Tuple[float, float, float, float]],
        b2: Optional[Tuple[float, float, float, float]],
        pad: float = 10.0
    ) -> bool:
        if not b1 or not b2 or len(b1) < 4 or len(b2) < 4:
            return False
        x1 = max(b1[0] - pad, b2[0] - pad)
        y1 = max(b1[1] - pad, b2[1] - pad)
        x2 = min(b1[2] + pad, b2[2] + pad)
        y2 = min(b1[3] + pad, b2[3] + pad)
        return (x2 > x1) and (y2 > y1)

    @staticmethod
    def _point_in_box(
        pt: Optional[Tuple[float, float]],
        box: Optional[Tuple[float, float, float, float]],
        pad: float = 12.0,
        torso_only: bool = False
    ) -> bool:
        if pt is None or not box or len(box) < 4:
            return False
        x1, y1, x2, y2 = box
        if torso_only:
            h = max(1.0, y2 - y1)
            y1 = y1 + 0.22 * h
            y2 = y1 + 0.65 * h
        return (x1 - pad <= pt[0] <= x2 + pad) and (y1 - pad <= pt[1] <= y2 + pad)

    # ========================================================
    # 1. Trajectory & Velocity Management
    # ========================================================

    def update_person(
        self,
        track_id: int,
        center: Tuple[float, float],
        speed: float,
        timestamp: float
    ):
        """Updates positional trajectory and computes smoothed velocity vector (~0.12s window)."""
        if track_id not in self.person_trajectories:
            self.person_trajectories[track_id] = deque(maxlen=30)

        traj = self.person_trajectories[track_id]
        vx, vy = 0.0, 0.0
        if len(traj) > 0:
            # Smooth over up to ~0.12s (or 1 step if dt >= 0.08s) to absorb single-frame YOLO jitter
            ref_idx = -1
            for k in range(len(traj) - 1, -1, -1):
                ref_idx = k
                if (timestamp - traj[k][0]) >= 0.095:
                    break
            ref_t, ref_pos, _, _ = traj[ref_idx]
            dt = max(0.001, timestamp - ref_t)
            dx = center[0] - ref_pos[0]
            dy = center[1] - ref_pos[1]
            # Absorb micro-jitter (< 3.5px)
            if math.hypot(dx, dy) >= 3.5:
                vx = dx / dt
                vy = dy / dt

        traj.append((timestamp, center, speed, (vx, vy)))

    # ========================================================
    # 2. Person <-> Person: Chase Detection
    # ========================================================

    def _evaluate_chase_pair(
        self,
        id1: int,
        pos1: Tuple[float, float],
        spd1: float,
        v1: Tuple[float, float],
        id2: int,
        pos2: Tuple[float, float],
        spd2: float,
        v2: Tuple[float, float],
        dt: float,
        avg_h: float = 100.0
    ) -> Optional[Dict[str, Any]]:
        pair_key = (min(id1, id2), max(id1, id2))

        effective_min_speed = min(self.chase_min_speed, max(35.0, 0.5 * avg_h))
        effective_max_dist = max(self.chase_max_initial_dist, 2.8 * avg_h)

        if spd1 < effective_min_speed or spd2 < effective_min_speed:
            self.pair_chase_state.pop(pair_key, None)
            return None

        dx = pos2[0] - pos1[0]
        dy = pos2[1] - pos1[1]
        dist = math.hypot(dx, dy)

        if dist > effective_max_dist or dist < 20.0:
            self.pair_chase_state.pop(pair_key, None)
            return None

        mag_v1 = math.hypot(v1[0], v1[1])
        mag_v2 = math.hypot(v2[0], v2[1])
        if mag_v1 < 10.0 or mag_v2 < 10.0:
            self.pair_chase_state.pop(pair_key, None)
            return None

        dot_v = v1[0] * v2[0] + v1[1] * v2[1]
        cos_theta = dot_v / (mag_v1 * mag_v2)
        if cos_theta < self.chase_min_angle_cos:
            self.pair_chase_state.pop(pair_key, None)
            return None

        proj_1to2 = (dx * v1[0] + dy * v1[1]) / mag_v1
        proj_2to1 = (-dx * v2[0] + -dy * v2[1]) / mag_v2

        chaser_id = None
        pursued_id = None
        min_proj = max(20.0, 0.25 * avg_h)
        if proj_1to2 > min_proj:
            chaser_id = id1
            pursued_id = id2
        elif proj_2to1 > min_proj:
            chaser_id = id2
            pursued_id = id1
        else:
            self.pair_chase_state.pop(pair_key, None)
            return None

        if pair_key not in self.pair_chase_state:
            self.pair_chase_state[pair_key] = {
                "duration": 0.0,
                "chaser": chaser_id,
                "pursued": pursued_id,
                "last_dist": dist,
                "closing_frames": 0
            }

        state = self.pair_chase_state[pair_key]
        state["duration"] += dt
        if dist <= state["last_dist"] + 15.0:
            state["closing_frames"] += 1
        state["last_dist"] = dist

        if state["duration"] >= self.chase_min_duration:
            return {
                "interaction_type": InteractionType.CHASE,
                "track_ids": [chaser_id, pursued_id],
                "chaser_id": chaser_id,
                "pursued_id": pursued_id,
                "threat_level": "HIGH RISK",
                "score": 5,
                "duration": round(state["duration"], 1),
                "distance": round(dist, 1),
                "reasons": [
                    f"Rapid pursuit: Track #{chaser_id} chasing Track #{pursued_id} "
                    f"at {max(spd1, spd2):.0f} px/s (dist: {dist:.0f}px, {state['duration']:.1f}s)"
                ]
            }

        return None

    # ========================================================
    # 3. Person <-> Person: Fight & Assault Detection
    # ========================================================

    def _evaluate_fight_pair(
        self,
        p1: Dict[str, Any],
        v1: Tuple[float, float],
        p2: Dict[str, Any],
        v2: Tuple[float, float],
        dt: float
    ) -> Optional[Dict[str, Any]]:
        """
        Determines if two individuals are engaged in a physical altercation or direct assault.
        Combines scale-aware proximity / box overlap with center kinetic variance AND
        skeletal limb strike/kick kinematics so standing-in-place brawls are detected too.
        """
        id1, id2 = p1["track_id"], p2["track_id"]
        pos1, pos2 = p1["center"], p2["center"]
        spd1, spd2 = p1.get("speed", 0.0), p2.get("speed", 0.0)
        b1, b2 = p1.get("box"), p2.get("box")
        avg_h = 0.5 * (self._box_height(b1) + self._box_height(b2))

        pair_key = (min(id1, id2), max(id1, id2))
        dist = math.hypot(pos2[0] - pos1[0], pos2[1] - pos1[1])

        effective_prox = max(self.fight_proximity_dist, 0.85 * avg_h)
        overlapping = self._boxes_overlap(b1, b2, pad=8.0)

        if dist > effective_prox and not overlapping:
            self.pair_fight_state.pop(pair_key, None)
            return None

        rel_speed = math.hypot(v1[0] - v2[0], v1[1] - v2[1])

        if pair_key not in self.pair_fight_state:
            self.pair_fight_state[pair_key] = {
                "duration": 0.0,
                "strike_duration": 0.0,
                "speeds": deque(maxlen=20),
                "prev_rel_v": None,
                "reversals": 0,
                "dist": dist
            }

        state = self.pair_fight_state[pair_key]
        state["duration"] += dt
        rel_vx = v1[0] - v2[0]
        rel_vy = v1[1] - v2[1]
        state["speeds"].append(rel_speed)

        # If both people are walking smoothly in the same direction, decay reversals
        mag1 = math.hypot(v1[0], v1[1])
        mag2 = math.hypot(v2[0], v2[1])
        parallel_co_walk = False
        if mag1 >= 25.0 and mag2 >= 25.0:
            cos_pair = (v1[0] * v2[0] + v1[1] * v2[1]) / (mag1 * mag2)
            if cos_pair > 0.70 and rel_speed < 0.45 * max(mag1, mag2):
                parallel_co_walk = True

        # Count sharp reversals in relative velocity (push/pull altercation vs smooth passing)
        prev_rv = state["prev_rel_v"]
        if prev_rv is not None and rel_speed >= 30.0 and not parallel_co_walk:
            prev_mag = math.hypot(prev_rv[0], prev_rv[1])
            if prev_mag >= 30.0:
                cos_r = (rel_vx * prev_rv[0] + rel_vy * prev_rv[1]) / (rel_speed * prev_mag)
                if cos_r < -0.25:
                    state["reversals"] += 1
        state["prev_rel_v"] = (rel_vx, rel_vy)

        p1_strike = bool(
            p1.get("is_striking")
            or p1.get("high_kick")
            or (p1.get("wrist_speed_ratio", 0.0) >= 2.6 and p1.get("arm_extension_ratio", 0.0) >= 1.15)
        )
        p2_strike = bool(
            p2.get("is_striking")
            or p2.get("high_kick")
            or (p2.get("wrist_speed_ratio", 0.0) >= 2.6 and p2.get("arm_extension_ratio", 0.0) >= 1.15)
        )

        if p1_strike or p2_strike:
            state["strike_duration"] += dt
        else:
            state["strike_duration"] = max(0.0, state["strike_duration"] - 0.5 * dt)

        # Mutual fight via erratic opposing kinetic reversals OR mutual skeletal strikes
        speeds = list(state["speeds"])
        kinetic_activity = 0.0
        mean_rel_spd = 0.0
        if len(speeds) >= 6:
            mean_rel_spd = sum(speeds) / len(speeds)
            variance = sum((s - mean_rel_spd) ** 2 for s in speeds) / len(speeds)
            kinetic_activity = math.sqrt(variance)

        if (
            (
                kinetic_activity >= self.fight_min_kinetic_variance
                and mean_rel_spd >= 25.0
                and state["reversals"] >= 2
                and state["duration"] >= self.fight_min_duration
            )
            or (p1_strike and p2_strike and state["strike_duration"] >= 0.35)
        ):
            return {
                "interaction_type": InteractionType.FIGHT,
                "track_ids": [id1, id2],
                "threat_level": "HIGH RISK",
                "score": 5,
                "duration": round(state["duration"], 1),
                "reasons": [
                    f"Physical altercation detected between Track #{id1} and Track #{id2} "
                    f"(close contact {dist:.0f}px, reversals={state['reversals']}, kinetic={kinetic_activity:.1f}, {state['duration']:.1f}s)"
                ]
            }

        # Unilateral strike / kick assault toward another person
        if (p1_strike or p2_strike) and state["strike_duration"] >= 0.25:
            attacker_id = id1 if p1_strike else id2
            victim_id = id2 if p1_strike else id1
            attacker_wrist = (p1 if p1_strike else p2).get("extended_wrist")
            victim_box = b2 if p1_strike else b1
            if dist <= max(90.0, 0.85 * avg_h) or self._point_in_box(attacker_wrist, victim_box, pad=18.0):
                return {
                    "interaction_type": InteractionType.ASSAULT_STRIKE,
                    "track_ids": [attacker_id, victim_id],
                    "attacker_id": attacker_id,
                    "victim_id": victim_id,
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "duration": round(state["strike_duration"], 1),
                    "reasons": [
                        f"Physical strike/kick assault by Track #{attacker_id} against Track #{victim_id} "
                        f"(proximity {dist:.0f}px)"
                    ]
                }

        return None

    # ========================================================
    # 4. Person <-> Person: Robbery Hold-Up & Pickpocketing
    # ========================================================

    def _evaluate_robbery_and_theft_pair(
        self,
        p1: Dict[str, Any],
        p2: Dict[str, Any],
        dt: float
    ) -> Optional[Dict[str, Any]]:
        id1, id2 = p1["track_id"], p2["track_id"]
        pos1, pos2 = p1["center"], p2["center"]
        b1, b2 = p1.get("box"), p2.get("box")
        avg_h = 0.5 * (self._box_height(b1) + self._box_height(b2))
        pair_key = (min(id1, id2), max(id1, id2))
        dist = math.hypot(pos2[0] - pos1[0], pos2[1] - pos1[1])

        # A. Hold-up / Robbery Threat: One victim with HANDS_RAISED while aggressor is close with extended arm
        p1_surrender = bool(p1.get("is_hands_raised") or p1.get("status") == "HANDS_RAISED")
        p2_surrender = bool(p2.get("is_hands_raised") or p2.get("status") == "HANDS_RAISED")
        p1_threatening = bool(p1.get("arm_extension_ratio", 0.0) >= 1.0 or p1.get("is_striking"))
        p2_threatening = bool(p2.get("arm_extension_ratio", 0.0) >= 1.0 or p2.get("is_striking"))

        robbery_prox = max(150.0, 1.35 * avg_h)
        if dist <= robbery_prox and ((p1_surrender and p2_threatening) or (p2_surrender and p1_threatening)):
            st = self.pair_robbery_state.setdefault(pair_key, {"duration": 0.0})
            st["duration"] += dt
            if st["duration"] >= 0.4:
                victim = id1 if p1_surrender else id2
                aggressor = id2 if p1_surrender else id1
                return {
                    "interaction_type": InteractionType.ROBBERY_THREAT,
                    "track_ids": [aggressor, victim],
                    "aggressor_id": aggressor,
                    "victim_id": victim,
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "duration": round(st["duration"], 1),
                    "reasons": [
                        f"Coercive hold-up signature: Track #{victim} hands raised while Track #{aggressor} "
                        f"extends arm in close range ({dist:.0f}px)"
                    ]
                }
        else:
            self.pair_robbery_state.pop(pair_key, None)

        # B. Pickpocketing / Stealth Reach:
        # Person reaches wrist into stationary/slow victim's torso/hip box at tight range without striking
        pickpocket_prox = max(90.0, 0.75 * avg_h)
        if dist <= pickpocket_prox and b1 is not None and b2 is not None:
            reach_1_into_2 = (
                not p1.get("is_striking", False)
                and p1.get("arm_extension_ratio", 0.0) >= 0.85
                and p2.get("speed", 0.0) < max(45.0, 0.4 * avg_h)
                and self._point_in_box(p1.get("extended_wrist"), b2, pad=10.0, torso_only=True)
            )
            reach_2_into_1 = (
                not p2.get("is_striking", False)
                and p2.get("arm_extension_ratio", 0.0) >= 0.85
                and p1.get("speed", 0.0) < max(45.0, 0.4 * avg_h)
                and self._point_in_box(p2.get("extended_wrist"), b1, pad=10.0, torso_only=True)
            )
            if reach_1_into_2 or reach_2_into_1:
                st = self.pair_pickpocket_state.setdefault(pair_key, {"duration": 0.0})
                st["duration"] += dt
                if st["duration"] >= 0.5:
                    suspect = id1 if reach_1_into_2 else id2
                    target = id2 if reach_1_into_2 else id1
                    return {
                        "interaction_type": InteractionType.PICKPOCKETING,
                        "track_ids": [suspect, target],
                        "suspect_id": suspect,
                        "victim_id": target,
                        "threat_level": "HIGH RISK",
                        "score": 5,
                        "duration": round(st["duration"], 1),
                        "reasons": [
                            f"Suspicious stealth reach / pickpocketing: Track #{suspect} reaching into "
                            f"Track #{target}'s personal zone ({st['duration']:.1f}s)"
                        ]
                    }
                return None

        self.pair_pickpocket_state.pop(pair_key, None)
        return None

    # ========================================================
    # 5. Person <-> Object: Unattended Luggage & Bag Snatching
    # ========================================================

    def evaluate_unattended_objects(
        self,
        detected_objects: List[Dict[str, Any]],
        people_positions: Dict[int, Tuple[float, float]],
        dt: float,
        people_speeds: Optional[Dict[int, float]] = None,
        people_statuses: Optional[Dict[int, str]] = None,
        avg_person_height: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Tracks stationary luggage/bags with missing-frame grace period, detects abandoned property
        (`UNATTENDED_OBJECT`), rapid snatching (`BAG_SNATCHING`), and tampering theft (`THEFT_ATTEMPT`).
        """
        alerts = []
        current_obj_ids = set()
        people_speeds = people_speeds or {}
        people_statuses = people_statuses or {}
        effective_abandon_dist = (
            min(self.luggage_abandon_dist, max(130.0, 1.35 * avg_person_height))
            if avg_person_height
            else self.luggage_abandon_dist
        )

        for obj in detected_objects:
            obj_id = str(obj.get("id", f"bag_{int(obj['center'][0])}_{int(obj['center'][1])}"))
            cls_name = obj.get("class_name", "backpack").lower()
            if cls_name not in LUGGAGE_CLASSES:
                continue

            current_obj_ids.add(obj_id)
            c_pos = obj["center"]

            if obj_id not in self.tracked_objects:
                nearest_person = None
                min_p_dist = float("inf")
                for pid, p_pos in people_positions.items():
                    d = math.hypot(p_pos[0] - c_pos[0], p_pos[1] - c_pos[1])
                    if d < min_p_dist:
                        min_p_dist = d
                        nearest_person = pid

                owner_id = nearest_person if min_p_dist <= self.luggage_association_dist else None

                self.tracked_objects[obj_id] = {
                    "id": obj_id,
                    "class_name": cls_name,
                    "center": c_pos,
                    "box": obj.get("box", []),
                    "last_owner_id": owner_id,
                    "stationary_time": 0.0,
                    "unattended_time": 0.0,
                    "tamper_time": 0.0,
                    "missing_time": 0.0,
                    "is_unattended": False
                }

            item = self.tracked_objects[obj_id]
            prev_owner = item["last_owner_id"]
            prev_center = item["center"]
            bag_moved = math.hypot(c_pos[0] - prev_center[0], c_pos[1] - prev_center[1]) > 28.0
            item["center"] = c_pos
            item["box"] = obj.get("box", item.get("box", []))
            item["stationary_time"] += dt
            item["missing_time"] = 0.0

            # Find closest person currently
            min_dist = float("inf")
            closest_pid = None
            for pid, p_pos in people_positions.items():
                d = math.hypot(p_pos[0] - c_pos[0], p_pos[1] - c_pos[1])
                if d < min_dist:
                    min_dist = d
                    closest_pid = pid

            # Check distance specifically to the original owner (if still visible)
            owner_dist = float("inf")
            if prev_owner is not None and prev_owner in people_positions:
                op = people_positions[prev_owner]
                owner_dist = math.hypot(op[0] - c_pos[0], op[1] - c_pos[1])

            # Check for bag snatching (sudden rapid grab by a different fast-moving person)
            if (
                prev_owner is not None
                and closest_pid is not None
                and closest_pid != prev_owner
                and min_dist <= self.luggage_association_dist
                and people_speeds.get(closest_pid, 0.0) >= 85.0
                and owner_dist > self.luggage_association_dist
            ):
                alerts.append({
                    "interaction_type": InteractionType.BAG_SNATCHING,
                    "track_ids": [closest_pid, prev_owner],
                    "suspect_id": closest_pid,
                    "victim_id": prev_owner,
                    "object_id": obj_id,
                    "class_name": cls_name,
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "box": item.get("box", []),
                    "reasons": [
                        f"Suspected bag snatching: Track #{closest_pid} rapidly took {cls_name} "
                        f"originally associated with Track #{prev_owner}"
                    ]
                })

            # Check for stealth tampering / theft attempt on someone else's or abandoned bag
            if (
                closest_pid is not None
                and closest_pid != prev_owner
                and min_dist <= self.luggage_association_dist
                and people_statuses.get(closest_pid) in ("SUSPICIOUS_TAMPERING", "CROUCHING")
            ):
                item["tamper_time"] += dt
                if item["tamper_time"] >= 1.0:
                    alerts.append({
                        "interaction_type": InteractionType.THEFT_ATTEMPT,
                        "track_ids": [closest_pid],
                        "suspect_id": closest_pid,
                        "object_id": obj_id,
                        "class_name": cls_name,
                        "threat_level": "HIGH RISK",
                        "score": 5,
                        "box": item.get("box", []),
                        "reasons": [
                            f"Suspected theft/tampering: Track #{closest_pid} crouching & manipulating "
                            f"{cls_name} ({item['tamper_time']:.1f}s)"
                        ]
                    })
                    continue
            else:
                item["tamper_time"] = 0.0

            # Only reset unattended timer when:
            # 1. Original owner returns within association radius (not crouching/tampering)
            # 2. Bag has no prior owner yet and someone normal is holding/standing right next to it
            # 3. Bag physically moved (> 28px) while someone is carrying it
            owner_returned = (
                prev_owner is not None
                and owner_dist <= self.luggage_association_dist
                and people_statuses.get(prev_owner) not in ("SUSPICIOUS_TAMPERING", "CROUCHING")
            )
            initial_claim = (
                prev_owner is None
                and closest_pid is not None
                and min_dist <= self.luggage_association_dist
                and people_statuses.get(closest_pid) not in ("SUSPICIOUS_TAMPERING", "CROUCHING")
            )
            carried_away = (
                bag_moved
                and closest_pid is not None
                and min_dist <= self.luggage_association_dist
                and people_statuses.get(closest_pid) not in ("SUSPICIOUS_TAMPERING", "CROUCHING")
            )

            if owner_returned or initial_claim or carried_away:
                item["last_owner_id"] = prev_owner if owner_returned else closest_pid
                item["unattended_time"] = 0.0
                item["is_unattended"] = False
            elif owner_dist > effective_abandon_dist and (min_dist > self.luggage_association_dist or prev_owner is not None):
                # Stationary bag with owner departed (passersby walking past do NOT reset the timer!)
                item["unattended_time"] += dt
                early_warn_thr = min(2.0, self.unattended_time_threshold * 0.45)
                if item["unattended_time"] >= self.unattended_time_threshold:
                    item["is_unattended"] = True
                    owner_label = f"Track #{item['last_owner_id']}" if item["last_owner_id"] else "Unknown Individual"
                    alerts.append({
                        "interaction_type": InteractionType.UNATTENDED_OBJECT,
                        "object_id": obj_id,
                        "class_name": cls_name,
                        "last_owner_id": item["last_owner_id"],
                        "unattended_duration": round(item["unattended_time"], 1),
                        "nearest_person_dist": round(min_dist, 1) if min_dist != float("inf") else None,
                        "threat_level": "HIGH RISK",
                        "score": 5,
                        "box": item.get("box", []),
                        "reasons": [
                            f"Abandoned {cls_name} left unattended by {owner_label} "
                            f"(stationary for {item['unattended_time']:.1f}s, owner separated by {owner_dist if owner_dist != float('inf') else min_dist:.0f}px)"
                        ]
                    })
                elif item["unattended_time"] >= early_warn_thr:
                    owner_label = f"Track #{item['last_owner_id']}" if item["last_owner_id"] else "Unknown Individual"
                    alerts.append({
                        "interaction_type": InteractionType.BAG_LEFT_BEHIND,
                        "object_id": obj_id,
                        "class_name": cls_name,
                        "last_owner_id": item["last_owner_id"],
                        "unattended_duration": round(item["unattended_time"], 1),
                        "nearest_person_dist": round(min_dist, 1) if min_dist != float("inf") else None,
                        "threat_level": "SUSPICIOUS",
                        "score": 3,
                        "box": item.get("box", []),
                        "reasons": [
                            f"Unattended {cls_name} left behind by {owner_label} ({item['unattended_time']:.1f}s)"
                        ]
                    })

        # Apply grace period before deleting temporarily occluded objects
        for oid in list(self.tracked_objects.keys()):
            if oid not in current_obj_ids:
                self.tracked_objects[oid]["missing_time"] += dt
                if self.tracked_objects[oid]["missing_time"] >= 2.5:
                    self.tracked_objects.pop(oid, None)

        return alerts

    # ========================================================
    # 6. Person <-> Weapon / Dangerous Object Detection
    # ========================================================

    def evaluate_weapons(
        self,
        detected_objects: List[Dict[str, Any]],
        tracked_people: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Associates detected weapons (knife, baseball bat, scissors) with nearest person."""
        weapon_alerts = []
        for obj in detected_objects:
            cls_name = obj.get("class_name", "").lower()
            if cls_name not in WEAPON_CLASSES:
                continue

            c_pos = obj["center"]
            obj_box = obj.get("box")
            nearest_tid = None
            min_dist = float("inf")
            nearest_h = 100.0

            for p in tracked_people:
                p_box = p.get("box")
                p_h = self._box_height(p_box)
                d = math.hypot(p["center"][0] - c_pos[0], p["center"][1] - c_pos[1])
                if self._boxes_overlap(obj_box, p_box, pad=15.0):
                    d = min(d, 0.25 * p_h)
                if d < min_dist:
                    min_dist = d
                    nearest_tid = p["track_id"]
                    nearest_h = p_h

            if nearest_tid is not None and min_dist <= max(95.0, 0.9 * nearest_h):
                weapon_alerts.append({
                    "interaction_type": InteractionType.ARMED_THREAT,
                    "track_ids": [nearest_tid],
                    "object_id": str(obj.get("id", cls_name)),
                    "class_name": cls_name,
                    "confidence": float(obj.get("confidence", 0.7)),
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "box": obj_box or [],
                    "reasons": [
                        f"Dangerous weapon/object ({cls_name}) detected in possession/reach of Track #{nearest_tid}"
                    ]
                })
            else:
                weapon_alerts.append({
                    "interaction_type": InteractionType.WEAPON_DETECTED,
                    "track_ids": [],
                    "object_id": str(obj.get("id", cls_name)),
                    "class_name": cls_name,
                    "confidence": float(obj.get("confidence", 0.7)),
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "box": obj_box or [],
                    "reasons": [
                        f"Unattended dangerous object ({cls_name}) detected in surveillance view"
                    ]
                })

        return weapon_alerts

    # ========================================================
    # 7. Master Composite Interaction Analysis
    # ========================================================

    def analyze_interactions(
        self,
        tracked_people: List[Dict[str, Any]],
        detected_objects: Optional[List[Dict[str, Any]]] = None,
        dt: float = 0.04,
        timestamp: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Runs comprehensive relational checks across all active entities.
        """
        cur_time = timestamp if timestamp is not None else time.time()
        active_interactions = []

        people_positions: Dict[int, Tuple[float, float]] = {}
        people_speeds: Dict[int, float] = {}
        people_statuses: Dict[int, str] = {}
        heights: List[float] = []
        for p in tracked_people:
            tid = p["track_id"]
            pos = p["center"]
            spd = p.get("speed", 0.0)
            self.update_person(tid, pos, spd, cur_time)
            people_positions[tid] = pos
            people_speeds[tid] = spd
            people_statuses[tid] = p.get("status", "NORMAL")
            if p.get("box"):
                heights.append(self._box_height(p.get("box")))
        avg_person_h = (sum(heights) / len(heights)) if heights else None

        # Evaluate all Person-Person Pairs
        n = len(tracked_people)
        for i in range(n):
            p1 = tracked_people[i]
            id1 = p1["track_id"]
            traj1 = self.person_trajectories.get(id1)
            v1 = traj1[-1][3] if traj1 and len(traj1) > 0 else (0.0, 0.0)

            for j in range(i + 1, n):
                p2 = tracked_people[j]
                id2 = p2["track_id"]
                traj2 = self.person_trajectories.get(id2)
                v2 = traj2[-1][3] if traj2 and len(traj2) > 0 else (0.0, 0.0)
                avg_h = 0.5 * (self._box_height(p1.get("box")) + self._box_height(p2.get("box")))

                # 1. Fight / Physical Assault
                fight = self._evaluate_fight_pair(p1, v1, p2, v2, dt)
                if fight:
                    active_interactions.append(fight)

                # 2. Chase / Pursuit
                chase = self._evaluate_chase_pair(
                    id1, p1["center"], p1.get("speed", 0.0), v1,
                    id2, p2["center"], p2.get("speed", 0.0), v2,
                    dt, avg_h=avg_h
                )
                if chase:
                    active_interactions.append(chase)

                # 3. Robbery / Pickpocketing
                crime = self._evaluate_robbery_and_theft_pair(p1, p2, dt)
                if crime:
                    active_interactions.append(crime)

        # Evaluate Person-Object (Luggage & Weapons)
        obj_alerts = []
        weapon_alerts = []
        if detected_objects:
            obj_alerts = self.evaluate_unattended_objects(
                detected_objects,
                people_positions,
                dt,
                people_speeds=people_speeds,
                people_statuses=people_statuses,
                avg_person_height=avg_person_h
            )
            active_interactions.extend(obj_alerts)

            weapon_alerts = self.evaluate_weapons(detected_objects, tracked_people)
            active_interactions.extend(weapon_alerts)

        return {
            "has_interactions": len(active_interactions) > 0,
            "interactions": active_interactions,
            "chase_events": [i for i in active_interactions if i["interaction_type"] == InteractionType.CHASE],
            "fight_events": [i for i in active_interactions if i["interaction_type"] in (InteractionType.FIGHT, InteractionType.ASSAULT_STRIKE)],
            "crime_events": [i for i in active_interactions if i["interaction_type"] in (InteractionType.ROBBERY_THREAT, InteractionType.PICKPOCKETING, InteractionType.BAG_SNATCHING, InteractionType.THEFT_ATTEMPT)],
            "weapon_events": weapon_alerts,
            "unattended_objects": obj_alerts
        }
