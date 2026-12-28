import unittest
from src.activity_analyzer import ActivityAnalyzer


class TestActivityAnalyzer(unittest.TestCase):

    def setUp(self):
        self.analyzer = ActivityAnalyzer()

    def test_jitter_stays_normal(self):
        """Detection bounding box jitter of 3-7 pixels should not produce speed or false running."""
        for i in range(20):
            t = i * 0.033
            pos = (300 + (i % 2) * 5, 200 + ((i + 1) % 2) * 4)
            result = self.analyzer.analyze(
                track_id=1,
                current_position=pos,
                current_time=t,
                box=(250, 100, 350, 400)
            )
        self.assertEqual(result["status"], "NORMAL")
        self.assertEqual(result["movement_speed"], 0.0)

    def test_single_posture_shift_does_not_trigger_running(self):
        """A quick body or chair posture shift on 1 frame should not trigger RUNNING."""
        self.analyzer.analyze(1, (300, 200), current_time=0.0, box=(250, 100, 350, 400))
        # 1-frame shift of 18 px
        self.analyzer.analyze(1, (318, 202), current_time=0.033, box=(250, 100, 350, 400))
        result = self.analyzer.analyze(1, (319, 202), current_time=0.066, box=(250, 100, 350, 400))
        self.assertNotEqual(result["status"], "RUNNING")

    def test_normal_walking_classified_as_walking(self):
        """Steady walking pace should be classified as WALKING, not RUNNING."""
        for i in range(12):
            t = i * 0.033
            # ~8 px per frame at 30 fps = ~240 px/s on a 250px tall person => ratio ~0.95 (walking)
            pos = (200 + i * 8, 200)
            result = self.analyzer.analyze(
                track_id=2,
                current_position=pos,
                current_time=t,
                box=(200 + i * 8 - 25, 100, 200 + i * 8 + 25, 350)
            )
        self.assertEqual(result["status"], "WALKING")

    def test_sustained_fast_sprint_triggers_running(self):
        """Sustained rapid sprint across 6+ frames should trigger RUNNING."""
        for i in range(8):
            t = i * 0.033
            # 30 px per frame = 900 px/s on a 200px tall box => ratio ~4.5
            pos = (100 + i * 30, 200)
            result = self.analyzer.analyze(
                track_id=3,
                current_position=pos,
                current_time=t,
                box=(100 + i * 30 - 20, 100, 100 + i * 30 + 20, 300)
            )
        self.assertEqual(result["status"], "RUNNING")


if __name__ == "__main__":
    unittest.main()
