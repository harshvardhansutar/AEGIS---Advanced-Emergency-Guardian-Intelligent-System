import math
from typing import Dict, Any, Optional, Tuple
import numpy as np


class PoseAnalyzer:
    """
    AEGIS Pose & Posture Detection Engine.
    Analyzes 17 COCO body keypoints from YOLO-Pose to classify human postures and action cues:
    - STANDING
    - SITTING
    - CROUCHING
    - LYING_DOWN / FALL_DETECTED
    - HANDS_RAISED
    - Biomechanical cues: arm extension (striking/reaching/aiming), high kicks, wrist/ankle anchors.

    Uses confidence-filtered keypoint midpoints so occluded (0,0) joints never corrupt geometry,
    and provides geometric bounding-box fallback when keypoints are unavailable.
    """

    # COCO Keypoint Index Mapping
    NOSE = 0
    LEFT_EYE = 1
    RIGHT_EYE = 2
    LEFT_EAR = 3
    RIGHT_EAR = 4
    LEFT_SHOULDER = 5
    RIGHT_SHOULDER = 6
    LEFT_ELBOW = 7
    RIGHT_ELBOW = 8
    LEFT_WRIST = 9
    RIGHT_WRIST = 10
    LEFT_HIP = 11
    RIGHT_HIP = 12
    LEFT_KNEE = 13
    RIGHT_KNEE = 14
    LEFT_ANKLE = 15
    RIGHT_ANKLE = 16

    def __init__(
        self,
        min_keypoint_conf: float = 0.35,
        sitting_aspect_ratio_threshold: float = 2.25
    ):
        self.min_keypoint_conf = min_keypoint_conf
        self.sitting_aspect_ratio_threshold = sitting_aspect_ratio_threshold

    @staticmethod
    def _calculate_angle(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> float:
        """Calculate angle at vertex B formed by line segments BA and BC (degrees 0-180)."""
        ba = (a[0] - b[0], a[1] - b[1])
        bc = (c[0] - b[0], c[1] - b[1])
        dot = ba[0] * bc[0] + ba[1] * bc[1]
        mag_ba = math.hypot(ba[0], ba[1])
        mag_bc = math.hypot(bc[0], bc[1])
        if mag_ba * mag_bc == 0:
            return 180.0
        cos_angle = max(-1.0, min(1.0, dot / (mag_ba * mag_bc)))
        return math.degrees(math.acos(cos_angle))

    def _valid_pt(self, kpts: np.ndarray, idx: int, min_conf: Optional[float] = None) -> Optional[Tuple[float, float]]:
        """Return (x, y) if keypoint confidence meets threshold and coordinates are non-zero."""
        thr = self.min_keypoint_conf if min_conf is None else min_conf
        x, y, conf = float(kpts[idx][0]), float(kpts[idx][1]), float(kpts[idx][2])
        if conf >= thr and (x > 0.5 or y > 0.5):
            return (x, y)
        return None

    def _safe_midpoint(
        self,
        kpts: np.ndarray,
        idx1: int,
        idx2: int,
        min_conf: Optional[float] = None
    ) -> Optional[Tuple[float, float]]:
        """Compute midpoint using only valid keypoints; falls back to the single visible side."""
        p1 = self._valid_pt(kpts, idx1, min_conf)
        p2 = self._valid_pt(kpts, idx2, min_conf)
        if p1 is not None and p2 is not None:
            return ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
        return p1 if p1 is not None else p2

    def analyze(
        self,
        bbox: Optional[Tuple[float, float, float, float]] = None,
        keypoints: Optional[np.ndarray] = None
    ) -> Dict[str, Any]:
        """
        Analyze posture and action cues from keypoints and/or bounding box.
        keypoints: shape (17, 3) with [x, y, conf]
        bbox: (x1, y1, x2, y2)
        """
        bw = 50.0
        bh = 130.0
        ar = 2.6
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            bw = max(1.0, float(x2 - x1))
            bh = max(1.0, float(y2 - y1))
            ar = bh / bw

        has_kpts = False
        if keypoints is not None and isinstance(keypoints, (np.ndarray, list)):
            keypoints = np.array(keypoints)
            if keypoints.ndim == 2 and keypoints.shape[0] >= 17:
                has_kpts = True

        if not has_kpts:
            return self._fallback_geometry(ar, bh, bw)

        return self._analyze_keypoints(keypoints, ar, bh, bw)

    def _build_result(
        self,
        posture: str,
        confidence: float,
        has_keypoints: bool,
        ar: float,
        arm_extension_ratio: float = 0.0,
        high_kick: bool = False,
        single_hand_raised: bool = False,
        wrists: Optional[Dict[str, Optional[Tuple[float, float]]]] = None,
        ankles: Optional[Dict[str, Optional[Tuple[float, float]]]] = None,
        extended_wrist: Optional[Tuple[float, float]] = None,
        torso_length: float = 0.0,
        shoulder_mid: Optional[Tuple[float, float]] = None,
        hip_mid: Optional[Tuple[float, float]] = None,
    ) -> Dict[str, Any]:
        return {
            "posture": posture,
            "is_lying_down": posture == "LYING_DOWN",
            "is_crouching": posture == "CROUCHING",
            "is_hands_raised": posture == "HANDS_RAISED",
            "is_sitting": posture == "SITTING",
            "is_standing": posture in ("STANDING", "HANDS_RAISED"),
            "confidence": round(confidence, 2),
            "has_keypoints": has_keypoints,
            "aspect_ratio": round(ar, 2),
            # Biomechanical action primitives
            "arm_extension_ratio": round(arm_extension_ratio, 2),
            "high_kick": high_kick,
            "single_hand_raised": single_hand_raised,
            "wrists": wrists or {"left": None, "right": None},
            "ankles": ankles or {"left": None, "right": None},
            "extended_wrist": extended_wrist,
            "torso_length": round(torso_length, 1),
            "shoulder_mid": shoulder_mid,
            "hip_mid": hip_mid,
        }

    def _fallback_geometry(self, ar: float, bh: float, bw: float) -> Dict[str, Any]:
        """Geometry fallback when keypoints are occluded or model is pure detector."""
        if ar < 0.75:
            posture = "LYING_DOWN"
        elif ar < 1.15:
            posture = "CROUCHING"
        elif ar < self.sitting_aspect_ratio_threshold:
            posture = "SITTING"
        else:
            posture = "STANDING"

        return self._build_result(
            posture=posture,
            confidence=0.80,
            has_keypoints=False,
            ar=ar,
            torso_length=bh * 0.35
        )

    def _analyze_keypoints(self, kpts: np.ndarray, ar: float, bh: float, bw: float) -> Dict[str, Any]:
        """Evaluate full skeletal posture and action kinematics using confidence-filtered joints."""
        shoulder_mid = self._safe_midpoint(kpts, self.LEFT_SHOULDER, self.RIGHT_SHOULDER)
        hip_mid = self._safe_midpoint(kpts, self.LEFT_HIP, self.RIGHT_HIP)
        knee_mid = self._safe_midpoint(kpts, self.LEFT_KNEE, self.RIGHT_KNEE)
        ankle_mid = self._safe_midpoint(kpts, self.LEFT_ANKLE, self.RIGHT_ANKLE)
        nose_pt = self._valid_pt(kpts, self.NOSE)

        l_wrist = self._valid_pt(kpts, self.LEFT_WRIST)
        r_wrist = self._valid_pt(kpts, self.RIGHT_WRIST)
        l_shoulder = self._valid_pt(kpts, self.LEFT_SHOULDER)
        r_shoulder = self._valid_pt(kpts, self.RIGHT_SHOULDER)
        l_elbow = self._valid_pt(kpts, self.LEFT_ELBOW)
        r_elbow = self._valid_pt(kpts, self.RIGHT_ELBOW)
        l_hip = self._valid_pt(kpts, self.LEFT_HIP)
        r_hip = self._valid_pt(kpts, self.RIGHT_HIP)
        l_knee = self._valid_pt(kpts, self.LEFT_KNEE)
        r_knee = self._valid_pt(kpts, self.RIGHT_KNEE)
        l_ankle = self._valid_pt(kpts, self.LEFT_ANKLE)
        r_ankle = self._valid_pt(kpts, self.RIGHT_ANKLE)

        # If essential core joints are undetectable, fallback to geometry
        if shoulder_mid is None and hip_mid is None:
            return self._fallback_geometry(ar, bh, bw)

        # Compute torso geometry safely
        if shoulder_mid is not None and hip_mid is not None:
            torso_dx = abs(hip_mid[0] - shoulder_mid[0])
            torso_dy = abs(hip_mid[1] - shoulder_mid[1])
            torso_len = max(12.0, math.hypot(torso_dx, torso_dy))
        else:
            torso_dx = 0.0
            torso_dy = bh * 0.35
            torso_len = max(12.0, bh * 0.35)

        wrists = {"left": l_wrist, "right": r_wrist}
        ankles = {"left": l_ankle, "right": r_ankle}

        # Compute biomechanical arm extension (for strike / reach / aiming detection)
        arm_extension_ratio = 0.0
        extended_wrist = None
        for sh, el, wr in [(l_shoulder, l_elbow, l_wrist), (r_shoulder, r_elbow, r_wrist)]:
            if sh is not None and wr is not None:
                reach = math.hypot(wr[0] - sh[0], wr[1] - sh[1])
                ext_ratio = reach / max(torso_len, 15.0)
                # Verify arm is relatively straight if elbow is visible
                if el is not None:
                    el_angle = self._calculate_angle(sh, el, wr)
                    if el_angle < 110.0:
                        ext_ratio *= 0.65
                if ext_ratio > arm_extension_ratio:
                    arm_extension_ratio = ext_ratio
                    extended_wrist = wr

        # Compute high kick cue (ankle raised close to or above hip height while upright)
        high_kick = False
        if hip_mid is not None and torso_dy >= 0.8 * torso_dx:
            for ank in (l_ankle, r_ankle):
                if ank is not None and ank[1] < hip_mid[1] + 0.15 * torso_len:
                    high_kick = True
                    break

        # ----------------------------------------------------
        # 1. LYING DOWN / FALL DETECTION
        # ----------------------------------------------------
        is_horizontal_torso = (
            shoulder_mid is not None
            and hip_mid is not None
            and torso_dx > 1.15 * torso_dy
            and ar < 1.25
        )
        is_flat_collapse = (
            ar < 0.85
            and (shoulder_mid is None or hip_mid is None or torso_dy < 0.45 * torso_dx)
        )
        is_head_floor_collapse = (
            nose_pt is not None
            and hip_mid is not None
            and ar < 1.10
            and abs(nose_pt[1] - hip_mid[1]) < 0.25 * bh
        )

        if is_horizontal_torso or is_flat_collapse or is_head_floor_collapse:
            return self._build_result(
                posture="LYING_DOWN",
                confidence=0.94,
                has_keypoints=True,
                ar=ar,
                arm_extension_ratio=arm_extension_ratio,
                high_kick=False,
                wrists=wrists,
                ankles=ankles,
                extended_wrist=extended_wrist,
                torso_length=torso_len,
                shoulder_mid=shoulder_mid,
                hip_mid=hip_mid,
            )

        # ----------------------------------------------------
        # 2. HANDS RAISED (SURRENDER / DISTRESS)
        # ----------------------------------------------------
        single_hand_raised = False
        if shoulder_mid is not None:
            raise_margin = max(10.0, 0.08 * bh)
            l_up = l_wrist is not None and l_wrist[1] < shoulder_mid[1] - raise_margin
            r_up = r_wrist is not None and r_wrist[1] < shoulder_mid[1] - raise_margin

            if l_up and r_up:
                return self._build_result(
                    posture="HANDS_RAISED",
                    confidence=0.93,
                    has_keypoints=True,
                    ar=ar,
                    arm_extension_ratio=arm_extension_ratio,
                    high_kick=high_kick,
                    single_hand_raised=False,
                    wrists=wrists,
                    ankles=ankles,
                    extended_wrist=extended_wrist,
                    torso_length=torso_len,
                    shoulder_mid=shoulder_mid,
                    hip_mid=hip_mid,
                )
            elif l_up or r_up:
                # Single hand raised above head/nose indicates aggressive strike prep / pointing / waving
                head_ref_y = nose_pt[1] if nose_pt is not None else (shoulder_mid[1] - 0.12 * bh)
                if (l_up and l_wrist[1] < head_ref_y) or (r_up and r_wrist[1] < head_ref_y):
                    single_hand_raised = True

        # ----------------------------------------------------
        # 3. CROUCHING / SQUATTING
        # ----------------------------------------------------
        # Check compressed hip-ankle span OR acute knee flexion angle (< 115 deg)
        knee_angles = []
        for h, k, a in [(l_hip, l_knee, l_ankle), (r_hip, r_knee, r_ankle)]:
            if h is not None and k is not None and a is not None:
                knee_angles.append(self._calculate_angle(h, k, a))
        min_knee_angle = min(knee_angles) if knee_angles else 180.0

        is_crouch = False
        if hip_mid is not None and ankle_mid is not None:
            hip_ankle_span = abs(ankle_mid[1] - hip_mid[1])
            if (hip_ankle_span < 0.45 * bh and ar < 1.65) or (min_knee_angle < 112.0 and ar < 1.75):
                is_crouch = True
        elif hip_mid is not None and knee_mid is not None and ar < 1.45:
            # Ankles occluded while crouching
            if abs(knee_mid[1] - hip_mid[1]) < 0.25 * bh:
                is_crouch = True

        if is_crouch:
            return self._build_result(
                posture="CROUCHING",
                confidence=0.90,
                has_keypoints=True,
                ar=ar,
                arm_extension_ratio=arm_extension_ratio,
                high_kick=high_kick,
                single_hand_raised=single_hand_raised,
                wrists=wrists,
                ankles=ankles,
                extended_wrist=extended_wrist,
                torso_length=torso_len,
                shoulder_mid=shoulder_mid,
                hip_mid=hip_mid,
            )

        # ----------------------------------------------------
        # 4. SITTING vs STANDING
        # ----------------------------------------------------
        is_seated = False
        if hip_mid is not None and knee_mid is not None:
            thigh_dy = abs(knee_mid[1] - hip_mid[1])
            thigh_dx = abs(knee_mid[0] - hip_mid[0])
            if thigh_dy < 0.45 * max(torso_dy, 15.0) or (thigh_dx > 1.2 * thigh_dy and ar < 2.30):
                is_seated = True
            elif ar < self.sitting_aspect_ratio_threshold:
                is_seated = True
        else:
            is_seated = (ar < self.sitting_aspect_ratio_threshold)

        if is_seated:
            return self._build_result(
                posture="SITTING",
                confidence=0.93,
                has_keypoints=True,
                ar=ar,
                arm_extension_ratio=arm_extension_ratio,
                high_kick=high_kick,
                single_hand_raised=single_hand_raised,
                wrists=wrists,
                ankles=ankles,
                extended_wrist=extended_wrist,
                torso_length=torso_len,
                shoulder_mid=shoulder_mid,
                hip_mid=hip_mid,
            )

        # ----------------------------------------------------
        # 5. STANDING (UPRIGHT)
        # ----------------------------------------------------
        return self._build_result(
            posture="STANDING",
            confidence=0.95,
            has_keypoints=True,
            ar=ar,
            arm_extension_ratio=arm_extension_ratio,
            high_kick=high_kick,
            single_hand_raised=single_hand_raised,
            wrists=wrists,
            ankles=ankles,
            extended_wrist=extended_wrist,
            torso_length=torso_len,
            shoulder_mid=shoulder_mid,
            hip_mid=hip_mid,
        )
