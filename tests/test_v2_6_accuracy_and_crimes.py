import tempfile
import unittest
from pathlib import Path
import numpy as np

from src.pose_analyzer import PoseAnalyzer
from src.activity_analyzer import ActivityAnalyzer
from src.threat_classifier import ThreatClassifier
from src.interaction_analyzer import InteractionAnalyzer, InteractionType
from src.contextual_threat_engine import ContextualThreatEngine
from src.event_chain_manager import EventChainManager, NarrativeType
from src.zone_manager import ZoneManager, SpatialZone, ZoneType
from src.object_detector import SecurityObjectDetector
from src.hazard_detector import HazardDetector


class TestV2_6AccuracyAndCrimes(unittest.TestCase):

    def setUp(self):
        self.pose = PoseAnalyzer()
        self.activity = ActivityAnalyzer(loitering_time=10, retrigger_loitering_time=3.0)
        self.classifier = ThreatClassifier()
        self.interaction = InteractionAnalyzer()
        self.threat_engine = ContextualThreatEngine()
        self.chain_mgr = EventChainManager(window_seconds=60.0)

    def test_occluded_joint_does_not_corrupt_standing_posture(self):
        """If one shoulder/hip is occluded at (0,0,0), visible side must keep STANDING accurate."""
        kpts = np.zeros((17, 3))
        # Left shoulder occluded (0, 0, 0), Right shoulder visible at (310, 150)
        kpts[6] = [310, 150, 0.9]
        # Left hip occluded (0, 0, 0), Right hip visible at (310, 260)
        kpts[12] = [310, 260, 0.9]
        # Right knee & ankle upright
        kpts[14] = [310, 340, 0.9]
        kpts[16] = [310, 420, 0.9]

        res = self.pose.analyze(bbox=(280, 120, 340, 430), keypoints=kpts)
        self.assertEqual(res["posture"], "STANDING")
        self.assertTrue(res["is_standing"])
        self.assertFalse(res["is_lying_down"])

    def test_knee_angle_crouching_and_high_kick_detection(self):
        """Acute knee bend detects CROUCHING; raised ankle near hip detects high_kick."""
        # Crouching keypoints: torso upright, knees bent sharply
        kpts_crouch = np.zeros((17, 3))
        kpts_crouch[5] = [285, 220, 0.9]
        kpts_crouch[6] = [315, 220, 0.9]
        kpts_crouch[11] = [285, 290, 0.9]
        kpts_crouch[12] = [315, 290, 0.9]
        kpts_crouch[13] = [335, 310, 0.9]
        kpts_crouch[14] = [345, 310, 0.9]
        kpts_crouch[15] = [290, 355, 0.9]
        kpts_crouch[16] = [310, 355, 0.9]

        crouch_res = self.pose.analyze(bbox=(260, 200, 360, 365), keypoints=kpts_crouch)
        self.assertEqual(crouch_res["posture"], "CROUCHING")
        self.assertTrue(crouch_res["is_crouching"])

        # High kick keypoints: upright torso, right ankle raised to hip level
        kpts_kick = np.zeros((17, 3))
        kpts_kick[5] = [285, 140, 0.9]
        kpts_kick[6] = [315, 140, 0.9]
        kpts_kick[11] = [290, 230, 0.9]
        kpts_kick[12] = [315, 230, 0.9]
        kpts_kick[13] = [290, 320, 0.9]
        kpts_kick[15] = [290, 410, 0.9]
        kpts_kick[14] = [360, 225, 0.9]
        kpts_kick[16] = [415, 220, 0.9]  # Ankle raised above hip y=230

        kick_res = self.pose.analyze(bbox=(260, 120, 425, 420), keypoints=kpts_kick)
        self.assertTrue(kick_res["high_kick"])

    def test_geometry_only_fall_glitch_requires_confirmation(self):
        """A single-frame aspect-ratio glitch without keypoints must NOT trigger FALL_DETECTED."""
        # Normal standing frames first
        for f in range(5):
            self.activity.analyze(1, (300, 300), current_time=f * 0.04, box=(275, 220, 325, 380))

        # 1 noisy frame with wide box (no keypoints, no vertical drop)
        res = self.activity.analyze(1, (300, 300), current_time=0.20, box=(220, 270, 380, 330))
        self.assertNotEqual(res["status"], "FALL_DETECTED")

    def test_distant_person_running_detected_by_scale_ratio(self):
        """A small/distant person (70px tall) sprinting at 140 px/s (2.0 heights/s) must trigger RUNNING."""
        last = None
        for f in range(15):
            t = f * 0.04
            cx = 100.0 + f * 5.6  # 5.6 px/frame * 25 fps = 140 px/s -> 2.0 body-heights/s
            last = self.activity.analyze(
                track_id=12,
                current_position=(cx, 200.0),
                current_time=t,
                box=(cx - 14, 165.0, cx + 14, 235.0)  # height = 70px
            )
        self.assertEqual(last["status"], "RUNNING")

    def test_aggressive_strike_and_tampering_and_erratic_actions(self):
        """ActivityAnalyzer must classify AGGRESSIVE_POSTURE, SUSPICIOUS_TAMPERING, and ERRATIC_BEHAVIOR."""
        # 1. Aggressive strike: rapid outward wrist extension across 3 frames
        strike_res = None
        for f in range(4):
            kpts = np.zeros((17, 3))
            kpts[5] = [285, 160, 0.9]
            kpts[6] = [315, 160, 0.9]
            kpts[11] = [285, 250, 0.9]
            kpts[12] = [315, 250, 0.9]
            kpts[8] = [350 + f * 20, 165, 0.9]
            kpts[10] = [330 + f * 45, 165, 0.9]  # Rapid punch extension
            strike_res = self.activity.analyze(
                track_id=20,
                current_position=(300.0, 260.0),
                current_time=f * 0.04,
                box=(270, 140, 470, 400),
                keypoints=kpts
            )
        self.assertEqual(strike_res["status"], "AGGRESSIVE_POSTURE")
        self.assertTrue(strike_res["is_striking"])

        # 2. Suspicious tampering: crouching + active wrist manipulation for >= 1.5s
        tamper_res = None
        for f in range(45):
            kpts = np.zeros((17, 3))
            kpts[5] = [285, 220, 0.9]
            kpts[6] = [315, 220, 0.9]
            kpts[11] = [285, 290, 0.9]
            kpts[12] = [315, 290, 0.9]
            kpts[13] = [335, 310, 0.9]
            kpts[14] = [345, 310, 0.9]
            kpts[15] = [290, 355, 0.9]
            kpts[16] = [310, 355, 0.9]
            # Repetitive wrist motion while crouched
            kpts[10] = [330 + (22 if f % 2 == 0 else -22), 305, 0.9]
            tamper_res = self.activity.analyze(
                track_id=21,
                current_position=(300.0, 285.0),
                current_time=f * 0.04,
                box=(260, 200, 360, 365),
                keypoints=kpts
            )
        self.assertEqual(tamper_res["status"], "SUSPICIOUS_TAMPERING")

        # 3. Erratic pacing: repeated sharp direction reversals above deadband
        erratic_res = None
        cx = 300.0
        for f in range(70):
            t = f * 0.04
            # Reverse direction every 12 frames (0.48s) moving at ~150 px/s
            direction = 1.0 if ((f // 12) % 2 == 0) else -1.0
            cx += direction * 6.0
            erratic_res = self.activity.analyze(
                track_id=22,
                current_position=(cx, 250.0),
                current_time=t,
                box=(cx - 25, 170, cx + 25, 330)
            )
        self.assertEqual(erratic_res["status"], "ERRATIC_BEHAVIOR")

    def test_crowd_panic_classification(self):
        """3+ clustered people running simultaneously must trigger CROWD_PANIC."""
        positions = {1: (100, 200), 2: (140, 210), 3: (170, 190)}
        statuses = {1: "RUNNING", 2: "RUNNING", 3: "RUNNING"}
        info = self.activity.analyze_crowd(positions, statuses=statuses)
        self.assertTrue(info["crowd_detected"])
        self.assertTrue(info["crowd_panic"])

        cls = self.classifier.classify("CROWD_PANIC")
        self.assertEqual(cls["threat_level"], "HIGH RISK")
        self.assertEqual(cls["score"], 5)

    def test_expanded_threat_classifier_crimes(self):
        """All newly added crime/action classes must map to proper scores, levels, and categories."""
        expected_high = [
            "FALL_DETECTED", "WEAPON_DETECTED", "ARMED_THREAT", "FIGHT_DETECTION",
            "ASSAULT_STRIKE", "ROBBERY_THREAT", "PICKPOCKETING", "BAG_SNATCHING",
            "VEHICLE_INTRUSION", "SUSPICIOUS_TAMPERING", "CROWD_PANIC", "PERIMETER_BREACH"
        ]
        for act in expected_high:
            res = self.classifier.classify(act)
            self.assertEqual(res["threat_level"], "HIGH RISK", f"{act} should be HIGH RISK")
            self.assertGreaterEqual(res["score"], 4)

        for act in ["HANDS_RAISED", "AGGRESSIVE_POSTURE", "ERRATIC_BEHAVIOR", "CROUCHING", "RUNNING"]:
            res = self.classifier.classify(act)
            self.assertEqual(res["threat_level"], "SUSPICIOUS", f"{act} should be SUSPICIOUS")

    def test_relational_crimes_assault_robbery_pickpocket_snatch_weapon(self):
        """InteractionAnalyzer detects ASSAULT_STRIKE, ROBBERY_THREAT, PICKPOCKETING, BAG_SNATCHING, ARMED_THREAT."""
        # A. Assault strike (unilateral strike near victim)
        dt = 0.1
        assault = None
        for i in range(5):
            people = [
                {
                    "track_id": 1, "center": (200.0, 200.0), "speed": 10.0,
                    "box": (170, 100, 230, 300), "is_striking": True,
                    "extended_wrist": (255.0, 160.0), "wrist_speed_ratio": 2.5
                },
                {
                    "track_id": 2, "center": (260.0, 200.0), "speed": 5.0,
                    "box": (235, 100, 285, 300), "is_striking": False
                }
            ]
            rep = self.interaction.analyze_interactions(people, dt=dt, timestamp=i * dt)
            for inter in rep["interactions"]:
                if inter["interaction_type"] == InteractionType.ASSAULT_STRIKE:
                    assault = inter
        self.assertIsNotNone(assault)
        self.assertEqual(assault["attacker_id"], 1)

        # B. Robbery hold-up (victim hands raised + aggressor extending arm close by)
        self.interaction.reset()
        robbery = None
        for i in range(6):
            people = [
                {
                    "track_id": 10, "center": (200.0, 200.0), "speed": 0.0,
                    "box": (170, 100, 230, 300), "is_hands_raised": True, "status": "HANDS_RAISED"
                },
                {
                    "track_id": 11, "center": (290.0, 200.0), "speed": 20.0,
                    "box": (260, 100, 320, 300), "arm_extension_ratio": 1.2
                }
            ]
            rep = self.interaction.analyze_interactions(people, dt=dt, timestamp=i * dt)
            for inter in rep["interactions"]:
                if inter["interaction_type"] == InteractionType.ROBBERY_THREAT:
                    robbery = inter
        self.assertIsNotNone(robbery)
        self.assertEqual(robbery["victim_id"], 10)
        self.assertEqual(robbery["aggressor_id"], 11)

        # C. Pickpocketing (stealth wrist reach into stationary victim's torso)
        self.interaction.reset()
        pick = None
        for i in range(7):
            people = [
                {
                    "track_id": 20, "center": (200.0, 200.0), "speed": 10.0,
                    "box": (175, 100, 225, 300), "is_striking": False,
                    "arm_extension_ratio": 1.0, "extended_wrist": (245.0, 210.0)
                },
                {
                    "track_id": 21, "center": (250.0, 200.0), "speed": 0.0,
                    "box": (230, 100, 280, 300)
                }
            ]
            rep = self.interaction.analyze_interactions(people, dt=dt, timestamp=i * dt)
            for inter in rep["interactions"]:
                if inter["interaction_type"] == InteractionType.PICKPOCKETING:
                    pick = inter
        self.assertIsNotNone(pick)
        self.assertEqual(pick["suspect_id"], 20)

        # D. Bag snatching + Weapon association
        self.interaction.reset()
        bag = {"id": "bag_9", "class_name": "handbag", "center": (150.0, 200.0), "box": [135, 185, 165, 215]}
        # Owner 30 next to bag
        self.interaction.evaluate_unattended_objects([bag], {30: (155.0, 200.0)}, dt=0.2, people_speeds={30: 5.0})
        # Snatcher 31 grabs bag at high speed while owner 30 is separated
        snatch_alerts = self.interaction.evaluate_unattended_objects(
            [bag], {30: (350.0, 200.0), 31: (160.0, 200.0)}, dt=0.2, people_speeds={30: 10.0, 31: 150.0}
        )
        self.assertTrue(any(a["interaction_type"] == InteractionType.BAG_SNATCHING for a in snatch_alerts))

        weapon = {"id": "wp_1", "class_name": "knife", "confidence": 0.78, "center": (210.0, 180.0), "box": [200, 170, 225, 195]}
        w_alerts = self.interaction.evaluate_weapons(
            [weapon],
            [{"track_id": 40, "center": (200.0, 200.0), "box": (175, 100, 225, 300)}]
        )
        self.assertEqual(len(w_alerts), 1)
        self.assertEqual(w_alerts[0]["interaction_type"], InteractionType.ARMED_THREAT)

    def test_contextual_engine_preserves_critical_crimes_in_zones(self):
        """Zone intrusion must NOT overwrite critical interaction labels like ARMED_THREAT."""
        act = {"status": "WALKING", "posture": "STANDING", "movement_speed": 40.0, "stationary_duration": 0.0}
        spatial = {
            "zone_type": ZoneType.RESTRICTED,
            "primary_zone": "Vault",
            "is_intrusion": True,
            "dwell_time": 3.0,
            "tripwire_crossed": None,
            "reasons": ["Entered Vault"]
        }
        inter = {
            "interaction_type": InteractionType.ARMED_THREAT,
            "score": 5,
            "reasons": ["Knife in possession"]
        }
        res = self.threat_engine.evaluate(act, spatial_data=spatial, interaction_data=inter)
        self.assertEqual(res["activity"], InteractionType.ARMED_THREAT)
        self.assertEqual(res["threat_level"], "HIGH RISK")
        self.assertEqual(res["score"], 5)

    def test_vehicle_intrusion_and_new_narratives(self):
        """Vehicles entering RESTRICTED/DANGER zones trigger VEHICLE_INTRUSION; EventChain synthesizes new narratives."""
        tmp = Path(tempfile.mktemp(suffix=".json"))
        try:
            zm = ZoneManager(data_file=tmp)
            zm.add_zone(SpatialZone("z_ped", "Pedestrian Plaza", ZoneType.RESTRICTED, [(0, 0), (500, 0), (500, 500), (0, 500)]))
            veh = [{"id": "obj_1", "class_name": "car", "confidence": 0.85, "center": (200.0, 200.0), "box": [100, 120, 300, 280]}]
            v_alerts = SecurityObjectDetector.evaluate_vehicle_intrusions(veh, zm)
            self.assertEqual(len(v_alerts), 1)
            self.assertEqual(v_alerts[0]["interaction_type"], "VEHICLE_INTRUSION")
        finally:
            tmp.unlink(missing_ok=True)

    def test_passerby_does_not_reset_abandoned_bag_and_custom_hazards(self):
        """Passerby walking near a stationary bag must NOT reset unattended timer; custom YOLO fire/gun labels map cleanly."""
        self.interaction.reset()
        bag = {"id": "bag_p1", "class_name": "backpack", "center": (100.0, 100.0), "box": [85, 85, 115, 115]}
        # Owner 1 sets bag down
        self.interaction.evaluate_unattended_objects([bag], {1: (110.0, 100.0)}, dt=0.5)

        # Owner 1 walks far away, while passerby 99 walks right past the bag (within 50px)
        early_seen = False
        abandoned_seen = False
        for _ in range(10):  # 5.0s total
            alerts = self.interaction.evaluate_unattended_objects(
                [bag], {1: (450.0, 400.0), 99: (120.0, 110.0)}, dt=0.5
            )
            for a in alerts:
                if a["interaction_type"] == InteractionType.BAG_LEFT_BEHIND:
                    early_seen = True
                if a["interaction_type"] == InteractionType.UNATTENDED_OBJECT:
                    abandoned_seen = True

        self.assertTrue(early_seen, "2s early BAG_LEFT_BEHIND warning did not fire")
        self.assertTrue(abandoned_seen, "Passerby walking past falsely reset abandoned bag timer!")

        # Custom model label normalization & custom fire/smoke extraction
        self.assertEqual(SecurityObjectDetector._normalize_label("pistol"), "gun")
        self.assertEqual(SecurityObjectDetector._normalize_label("luggage"), "backpack")
        haz = SecurityObjectDetector.evaluate_custom_hazards([
            {"id": "c1", "class_name": "fire", "confidence": 0.88, "box": [10, 10, 80, 80]}
        ])
        self.assertEqual(len(haz), 1)
        self.assertEqual(haz[0]["interaction_type"], "FIRE_DETECTED")

    def test_video_job_manager_recovers_stuck_jobs_on_startup(self):
        """Interrupted PROCESSING/QUEUED jobs must recover to FAILED when VideoJobManager loads state."""
        import json
        from src.video_job_manager import VideoJobManager
        tmp = Path(tempfile.mktemp(suffix=".json"))
        try:
            tmp.write_text(json.dumps({
                "jobs": {"j1": {"job_id": "j1", "status": "PROCESSING"}},
                "uploads": {}
            }), encoding="utf-8")
            mgr = VideoJobManager(data_file=str(tmp))
            self.assertEqual(mgr.jobs["j1"]["status"], "FAILED")
        finally:
            tmp.unlink(missing_ok=True)

        # Narrative: Theft & Flight
        self.chain_mgr.record_stage(50, "PICKPOCKETING", "HIGH RISK", timestamp=4.0, duration=2.0, zone="Lobby", score=5)
        nar = self.chain_mgr.record_stage(50, "RUNNING", "SUSPICIOUS", timestamp=7.0, duration=3.0, zone="Exit", score=2)
        self.assertIsNotNone(nar)
        self.assertEqual(nar["narrative_type"], NarrativeType.THEFT_AND_FLIGHT)

    def test_close_walking_or_standing_does_not_false_trigger_fight(self):
        """Two people walking or standing close together must NOT trigger FIGHT_DETECTION."""
        dt = 0.04
        for f in range(50):
            t = f * dt
            # Two people walking smoothly 45px apart with small detection jitter
            jitter = (f % 3 - 1) * 1.5
            p1_x = 100.0 + f * 3.0 + jitter
            p2_x = 145.0 + f * 3.0 - jitter
            people = [
                {
                    "track_id": 1, "center": (p1_x, 200.0), "speed": 75.0 + jitter * 8,
                    "box": (p1_x - 25, 110, p1_x + 25, 290), "is_striking": False,
                    "wrist_speed_ratio": 0.6, "arm_extension_ratio": 0.7
                },
                {
                    "track_id": 2, "center": (p2_x, 200.0), "speed": 75.0 - jitter * 8,
                    "box": (p2_x - 25, 110, p2_x + 25, 290), "is_striking": False,
                    "wrist_speed_ratio": 0.6, "arm_extension_ratio": 0.7
                },
            ]
            rep = self.interaction.analyze_interactions(people, dt=dt, timestamp=t)
            fights = [i for i in rep["interactions"] if i["interaction_type"] in (InteractionType.FIGHT, InteractionType.ASSAULT_STRIKE)]
            self.assertEqual(len(fights), 0, "Close walking people were falsely flagged as fighting!")

    def test_unconscious_fall_after_motionless_duration(self):
        """Lying motionless on the ground for >= 5s must escalate FALL_DETECTED -> UNCONSCIOUS_FALL."""
        kpts = np.zeros((17, 3))
        kpts[5] = [200, 400, 0.9]
        kpts[6] = [220, 400, 0.9]
        kpts[11] = [310, 405, 0.9]
        kpts[12] = [330, 405, 0.9]

        first = self.activity.analyze(77, (340.0, 405.0), current_time=0.0, box=(180, 380, 500, 430), keypoints=kpts)
        self.assertEqual(first["status"], "FALL_DETECTED")

        last = None
        for f in range(1, 140):  # 5.6 seconds motionless
            last = self.activity.analyze(77, (340.0, 405.0), current_time=f * 0.04, box=(180, 380, 500, 430), keypoints=kpts)
        self.assertEqual(last["status"], "UNCONSCIOUS_FALL")

    def test_fire_and_accident_and_bag_grace_and_theft_attempt(self):
        """HazardDetector detects flickering fire (not static red) & vehicle accidents; bags survive brief occlusion."""
        hd = HazardDetector()
        # 1. Static orange/red box for 5 frames must NOT trigger FIRE_DETECTED
        static_frame = np.zeros((240, 320, 3), dtype=np.uint8)
        static_frame[80:170, 110:210] = (0, 140, 255)  # Bright orange BGR
        for _ in range(5):
            res_static = hd.detect_fire_and_smoke(static_frame)
        self.assertFalse(any(a["interaction_type"] == "FIRE_DETECTED" for a in res_static))

        # 2. Flickering bright flame across 4 frames MUST trigger FIRE_DETECTED
        hd.reset()
        fire_alerts = []
        for f in range(5):
            frm = np.zeros((240, 320, 3), dtype=np.uint8)
            shift = (f % 2) * 18
            frm[70 + shift:175, 100 + shift:215 - shift] = (20, 175, 255)
            frm[95:160, 125:190] = (60, 235, 255)
            fire_alerts = hd.detect_fire_and_smoke(frm)
        self.assertTrue(any(a["interaction_type"] == "FIRE_DETECTED" for a in fire_alerts))

        # 3. Vehicle + fallen pedestrian overlap triggers ACCIDENT_DETECTED
        acc = hd.detect_accidents(
            detected_objects=[{"id": "veh_1", "class_name": "car", "center": (250.0, 250.0), "box": [180, 200, 340, 310]}],
            tracked_people=[{"track_id": 9, "center": (260.0, 280.0), "box": (210, 250, 320, 305), "status": "FALL_DETECTED"}],
            dt=0.04
        )
        self.assertTrue(any(a["interaction_type"] == "ACCIDENT_DETECTED" for a in acc))

        # 4. Bag timer survives 1s missing frame grace period & crouching non-owner triggers THEFT_ATTEMPT
        self.interaction.reset()
        bag = {"id": "bag_g1", "class_name": "backpack", "center": (100.0, 100.0), "box": [85, 85, 115, 115]}
        self.interaction.evaluate_unattended_objects([bag], {1: (110.0, 100.0)}, dt=0.5)
        # Missing for 0.5s (< 2.5s grace)
        self.interaction.evaluate_unattended_objects([], {1: (400.0, 400.0)}, dt=0.5)
        self.assertIn("bag_g1", self.interaction.tracked_objects)
        # Non-owner track #2 crouches/tampers right next to bag for >= 1.0s -> THEFT_ATTEMPT
        theft_alerts = []
        for _ in range(3):
            theft_alerts = self.interaction.evaluate_unattended_objects(
                [bag], {1: (400.0, 400.0), 2: (110.0, 100.0)}, dt=0.5,
                people_statuses={1: "WALKING", 2: "SUSPICIOUS_TAMPERING"}
            )
        self.assertTrue(any(a["interaction_type"] == InteractionType.THEFT_ATTEMPT for a in theft_alerts))

    def test_zone_manager_hot_reloads_on_evaluate_target(self):
        """ZoneManager.evaluate_target must hot-reload zones written to disk by another instance."""
        tmp = Path(tempfile.mktemp(suffix=".json"))
        try:
            writer_mgr = ZoneManager(data_file=tmp)
            reader_mgr = ZoneManager(data_file=tmp)
            writer_mgr.add_zone(SpatialZone("z_hot", "Vault", ZoneType.DANGER, [(0, 0), (300, 0), (300, 300), (0, 300)]))
            eval_res = reader_mgr.evaluate_target(track_id=5, feet_position=(150.0, 150.0), dt=0.1)
            self.assertTrue(eval_res["is_intrusion"])
            self.assertEqual(eval_res["primary_zone"], "Vault")
        finally:
            tmp.unlink(missing_ok=True)

    def test_passerby_does_not_reset_abandoned_bag_and_custom_hazards(self):
        """Passerby walking near a stationary bag must NOT reset unattended timer; custom YOLO fire/gun labels map cleanly."""
        self.interaction.reset()
        bag = {"id": "bag_p1", "class_name": "backpack", "center": (100.0, 100.0), "box": [85, 85, 115, 115]}
        # Owner 1 sets bag down
        self.interaction.evaluate_unattended_objects([bag], {1: (110.0, 100.0)}, dt=0.5)

        # Owner 1 walks far away, while passerby 99 walks right past the bag (within 50px)
        early_seen = False
        abandoned_seen = False
        for _ in range(10):  # 5.0s total
            alerts = self.interaction.evaluate_unattended_objects(
                [bag], {1: (450.0, 400.0), 99: (120.0, 110.0)}, dt=0.5
            )
            for a in alerts:
                if a["interaction_type"] == InteractionType.BAG_LEFT_BEHIND:
                    early_seen = True
                if a["interaction_type"] == InteractionType.UNATTENDED_OBJECT:
                    abandoned_seen = True

        self.assertTrue(early_seen, "2s early BAG_LEFT_BEHIND warning did not fire")
        self.assertTrue(abandoned_seen, "Passerby walking past falsely reset abandoned bag timer!")

        # Custom model label normalization & custom fire/smoke extraction
        self.assertEqual(SecurityObjectDetector._normalize_label("pistol"), "gun")
        self.assertEqual(SecurityObjectDetector._normalize_label("luggage"), "backpack")
        haz = SecurityObjectDetector.evaluate_custom_hazards([
            {"id": "c1", "class_name": "fire", "confidence": 0.88, "box": [10, 10, 80, 80]}
        ])
        self.assertEqual(len(haz), 1)
        self.assertEqual(haz[0]["interaction_type"], "FIRE_DETECTED")

    def test_video_job_manager_recovers_stuck_jobs_on_startup(self):
        """Interrupted PROCESSING/QUEUED jobs must recover to FAILED when VideoJobManager loads state."""
        import json
        from src.video_job_manager import VideoJobManager
        tmp = Path(tempfile.mktemp(suffix=".json"))
        try:
            tmp.write_text(json.dumps({
                "jobs": {"j1": {"job_id": "j1", "status": "PROCESSING"}},
                "uploads": {}
            }), encoding="utf-8")
            mgr = VideoJobManager(data_file=str(tmp))
            self.assertEqual(mgr.jobs["j1"]["status"], "FAILED")
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
