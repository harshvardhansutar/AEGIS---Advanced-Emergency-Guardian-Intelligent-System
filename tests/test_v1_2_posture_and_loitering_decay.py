import unittest
import numpy as np
from src.activity_analyzer import ActivityAnalyzer
from src.pose_analyzer import PoseAnalyzer
from src.threat_classifier import ThreatClassifier


class TestV1_2PostureAndLoiteringDecay(unittest.TestCase):

    def setUp(self):
        self.analyzer = ActivityAnalyzer(loitering_time=10, retrigger_loitering_time=3.0)
        self.classifier = ThreatClassifier()

    def test_loitering_small_shift_does_not_reset_suddenly(self):
        """
        User Requirement:
        Person stands stationary for 14s (flagged LOITERING), then takes a small shift to his left (e.g. 20px)
        over 1.5s.
        The stationary timer must NOT suddenly drop to 0!
        Because the shift is small, the person must REMAIN LOITERING without flickering to NORMAL.
        """
        # 1. Stand stationary at (300, 300) for 14s (350 frames at 25 fps)
        for f in range(350):
            t = f * 0.04
            res = self.analyzer.analyze(
                track_id=101,
                current_position=(300.0, 300.0),
                current_time=t,
                box=(275, 220, 325, 380) # height=160
            )

        self.assertEqual(res["status"], "LOITERING")
        self.assertGreaterEqual(res["stationary_duration"], 13.5)

        # 2. Shift slightly to the left: move from x=300 to x=280 over 1.5s (38 frames)
        shift_res = None
        for f in range(350, 388):
            t = f * 0.04
            prog = (f - 350) / 38.0
            cx = 300.0 - prog * 20.0 # 20px shift to left
            shift_res = self.analyzer.analyze(
                track_id=101,
                current_position=(cx, 300.0),
                current_time=t,
                box=(cx - 25, 220, cx + 25, 380)
            )

        # Timer must NOT be 0! It should have decayed slightly by ~1.5s (from ~14s to ~12.5s)
        self.assertGreaterEqual(shift_res["stationary_duration"], 10.0, "Timer must not reset to 0 on small shift!")
        self.assertEqual(shift_res["status"], "LOITERING", "Person shifting slightly in place must remain LOITERING!")

    def test_loitering_move_and_re_stop_fast_retrigger(self):
        """
        User Requirement:
        Person was loitering (14s), moves a small distance for 5 seconds so timer decays to ~7s.
        When he stops stationary again at the new spot, he must be flagged as LOITERING again quickly
        (e.g. within 3s or as soon as timer reaches 10s) without having to wait a whole new 10 seconds!
        """
        # 1. Stand stationary for 14s -> LOITERING
        for f in range(350):
            t = f * 0.04
            self.analyzer.analyze(
                track_id=102,
                current_position=(400.0, 300.0),
                current_time=t,
                box=(375, 220, 425, 380)
            )

        # 2. Walk a short distance in vicinity over 5s (125 frames)
        for f in range(350, 475):
            t = f * 0.04
            prog = (f - 350) / 125.0
            cx = 400.0 + prog * 60.0 # moved 60px away
            self.analyzer.analyze(
                track_id=102,
                current_position=(cx, 300.0),
                current_time=t,
                box=(cx - 25, 220, cx + 25, 380)
            )

        # 3. Stop at the new position (460, 300) and stand stationary for 3 seconds (75 frames)
        re_stop_res = None
        for f in range(475, 550):
            t = f * 0.04
            re_stop_res = self.analyzer.analyze(
                track_id=102,
                current_position=(460.0, 300.0),
                current_time=t,
                box=(435, 220, 485, 380)
            )

        # Must be LOITERING again after just 3s of stopping, NOT waiting 10 full seconds!
        self.assertEqual(re_stop_res["status"], "LOITERING", "Previously loitering person must re-trigger LOITERING quickly upon stopping!")

    def test_fall_detected_threat(self):
        """
        Pose analysis: A person lying horizontal on the ground must trigger FALL_DETECTED
        and be classified as HIGH RISK.
        """
        pose = PoseAnalyzer()
        # Mock horizontal keypoints (lying on ground)
        kpts = np.zeros((17, 3))
        # Shoulders horizontal at y=400
        kpts[5] = [200, 400, 0.9]
        kpts[6] = [220, 400, 0.9]
        # Hips horizontal at y=405, x=320 (dx=110, dy=5)
        kpts[11] = [310, 405, 0.9]
        kpts[12] = [330, 405, 0.9]
        # Knees and ankles horizontal
        kpts[13] = [390, 410, 0.9]
        kpts[14] = [410, 410, 0.9]
        kpts[15] = [460, 412, 0.9]
        kpts[16] = [480, 412, 0.9]

        res = pose.analyze(bbox=(180, 380, 500, 430), keypoints=kpts)
        self.assertEqual(res["posture"], "LYING_DOWN")
        self.assertTrue(res["is_lying_down"])

        act_res = self.analyzer.analyze(
            track_id=103,
            current_position=(340, 405),
            current_time=1.0,
            box=(180, 380, 500, 430),
            keypoints=kpts
        )
        self.assertEqual(act_res["status"], "FALL_DETECTED")
        threat = self.classifier.classify(act_res["status"])
        self.assertEqual(threat["threat_level"], "HIGH RISK")

    def test_hands_raised_distress(self):
        """
        Pose analysis: Wrists above head/shoulders must trigger HANDS_RAISED and SUSPICIOUS.
        """
        pose = PoseAnalyzer()
        kpts = np.zeros((17, 3))
        # Shoulders at y=250
        kpts[5] = [280, 250, 0.9]
        kpts[6] = [320, 250, 0.9]
        # Hips at y=330
        kpts[11] = [285, 330, 0.9]
        kpts[12] = [315, 330, 0.9]
        # Wrists raised high at y=190 (above shoulders and nose)
        kpts[9] = [270, 190, 0.9]
        kpts[10] = [330, 190, 0.9]

        res = pose.analyze(bbox=(260, 180, 340, 420), keypoints=kpts)
        self.assertEqual(res["posture"], "HANDS_RAISED")
        self.assertTrue(res["is_hands_raised"])

        act_res = self.analyzer.analyze(
            track_id=104,
            current_position=(300, 300),
            current_time=1.0,
            box=(260, 180, 340, 420),
            keypoints=kpts
        )
        self.assertEqual(act_res["status"], "HANDS_RAISED")
        threat = self.classifier.classify(act_res["status"])
        self.assertEqual(threat["threat_level"], "SUSPICIOUS")


if __name__ == "__main__":
    unittest.main()
