import unittest
from src.activity_analyzer import ActivityAnalyzer


class TestActivityAnalyzerV1_1(unittest.TestCase):

    def setUp(self):
        self.analyzer = ActivityAnalyzer()

    def test_scenario_1_walking_toward_camera(self):
        """1. Person walking straight toward the camera over 12 seconds:
        Center moves very little laterally, but box height and feet expand steadily.
        Must be classified as WALKING and must NEVER trigger LOITERING."""
        loitering_count = 0
        walking_count = 0
        final_status = "NORMAL"

        for f in range(300):  # 12 seconds at 25 FPS
            t = f * 0.04
            prog = f / 300.0
            h = 70.0 + prog * 150.0   # Height expands from 70px to 220px
            w = h * 0.4
            y2 = 200.0 + prog * 250.0 # Feet move down perspective plane
            y1 = y2 - h
            cx = 320.0
            cy = (y1 + y2) / 2.0

            result = self.analyzer.analyze(
                track_id=1,
                current_position=(cx, cy),
                current_time=t,
                box=(cx - w / 2, y1, cx + w / 2, y2)
            )

            if result["status"] == "LOITERING":
                loitering_count += 1
            if result["status"] == "WALKING":
                walking_count += 1
            final_status = result["status"]

        self.assertEqual(loitering_count, 0, "Person walking toward camera should never be flagged as LOITERING!")
        self.assertGreater(walking_count, 100, "Person walking toward camera should be classified as WALKING!")

    def test_scenario_2_walking_sideways(self):
        """2. Person walking sideways across the scene over 8 seconds:
        Centroid moves horizontally. Must be classified as WALKING without false loitering."""
        walking_count = 0
        loitering_count = 0

        for f in range(200):  # 8 seconds at 25 FPS
            t = f * 0.04
            prog = f / 200.0
            cx = 100.0 + prog * 400.0
            cy = 250.0
            h, w = 150.0, 60.0

            result = self.analyzer.analyze(
                track_id=2,
                current_position=(cx, cy),
                current_time=t,
                box=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            )

            if result["status"] == "WALKING":
                walking_count += 1
            if result["status"] == "LOITERING":
                loitering_count += 1

        self.assertEqual(loitering_count, 0)
        self.assertGreater(walking_count, 150)

    def test_scenario_3_running_toward_camera(self):
        """3. Person running toward the camera over 3 seconds:
        Scale expands rapidly. Must trigger RUNNING."""
        running_count = 0

        for f in range(75):  # 3 seconds at 25 FPS
            t = f * 0.04
            prog = f / 75.0
            h = 60.0 + prog * 240.0   # Rapid height expansion
            w = h * 0.4
            y2 = 180.0 + prog * 320.0 # Rapid ground translation
            y1 = y2 - h
            cx = 320.0
            cy = (y1 + y2) / 2.0

            result = self.analyzer.analyze(
                track_id=3,
                current_position=(cx, cy),
                current_time=t,
                box=(cx - w / 2, y1, cx + w / 2, y2)
            )

            if result["status"] == "RUNNING":
                running_count += 1

        self.assertGreater(running_count, 40, "Rapid approach toward camera must be classified as RUNNING!")

    def test_scenario_4_standing_still_loitering(self):
        """4. Person standing completely still for 14 seconds:
        Must be classified as LOITERING once duration exceeds 10s."""
        final_result = None

        for f in range(350):  # 14 seconds at 25 FPS
            t = f * 0.04
            final_result = self.analyzer.analyze(
                track_id=4,
                current_position=(320.0, 240.0),
                current_time=t,
                box=(290, 160, 350, 320)
            )

        self.assertEqual(final_result["status"], "LOITERING")
        self.assertGreaterEqual(final_result["stationary_duration"], 10.0)
        self.assertGreaterEqual(final_result["confidence"], 0.70)

    def test_scenario_5_standing_with_minor_jitter_loitering(self):
        """5. Person standing with tiny movements / detection jitter for 14 seconds:
        Must absorb jitter in deadband/anchor and still trigger LOITERING."""
        final_result = None

        for f in range(350):  # 14 seconds
            t = f * 0.04
            cx = 320.0 + (f % 3) - 1
            cy = 240.0 + ((f + 1) % 3) - 1
            final_result = self.analyzer.analyze(
                track_id=5,
                current_position=(cx, cy),
                current_time=t,
                box=(cx - 30, cy - 80, cx + 30, cy + 80)
            )

        self.assertEqual(final_result["status"], "LOITERING")
        self.assertGreaterEqual(final_result["stationary_duration"], 10.0)

    def test_scenario_6_walk_then_stop(self):
        """6. Person walks for 4s, then stops and stands still for 12s:
        Must be WALKING while moving, then become LOITERING 10s after stopping."""
        walk_phase_status = None
        final_result = None

        for f in range(400):  # 16 seconds total
            t = f * 0.04
            if f < 100:  # 0 to 4s: walking
                prog = f / 100.0
                cx = 100.0 + prog * 200.0
                cy = 240.0
                res = self.analyzer.analyze(
                    track_id=6,
                    current_position=(cx, cy),
                    current_time=t,
                    box=(cx - 30, cy - 80, cx + 30, cy + 80)
                )
                if f == 50:
                    walk_phase_status = res["status"]
            else:  # 4s to 16s: stopped at position (300, 240)
                final_result = self.analyzer.analyze(
                    track_id=6,
                    current_position=(300.0, 240.0),
                    current_time=t,
                    box=(270, 160, 330, 320)
                )

        self.assertEqual(walk_phase_status, "WALKING")
        self.assertEqual(final_result["status"], "LOITERING")
        self.assertGreaterEqual(final_result["stationary_duration"], 10.0)

    def test_scenario_7_sitting_normally_not_loitering(self):
        """7. Person sitting on a bench for 15 seconds (aspect ratio ~1.3):
        Must be classified as SITTING and must NOT trigger LOITERING, threat level NORMAL."""
        from src.threat_classifier import ThreatClassifier
        classifier = ThreatClassifier()
        final_result = None

        # Sitting person: height=120, width=90 (aspect ratio = 1.33 < 1.85)
        for f in range(375):  # 15 seconds at 25 FPS
            t = f * 0.04
            final_result = self.analyzer.analyze(
                track_id=7,
                current_position=(200.0, 300.0),
                current_time=t,
                box=(155, 240, 245, 360)  # w=90, h=120 -> aspect_ratio=1.33
            )

        self.assertEqual(final_result["status"], "SITTING")
        self.assertGreaterEqual(final_result["stationary_duration"], 10.0)

        threat = classifier.classify(final_result["status"])
        self.assertEqual(threat["threat_level"], "NORMAL", "Sitting on bench must have NORMAL threat level!")
        self.assertEqual(threat["score"], 0)


if __name__ == "__main__":
    unittest.main()
