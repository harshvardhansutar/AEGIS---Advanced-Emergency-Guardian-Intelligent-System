import unittest
from unittest.mock import MagicMock, patch
import numpy as np

from src.live_tracker import LiveTrackerService, CameraWorker


class TestV2MultiCameraMatrix(unittest.TestCase):

    def setUp(self):
        self.service = LiveTrackerService()

    def test_default_camera_workers_registered(self):
        """Service must initialize default surveillance cameras (CAM_01 to CAM_04)."""
        cams = self.service.list_cameras()
        self.assertGreaterEqual(len(cams), 4)
        cam_ids = [c["camera_id"] for c in cams]
        self.assertIn("CAM_01", cam_ids)
        self.assertIn("CAM_02", cam_ids)
        self.assertIn("CAM_03", cam_ids)
        self.assertIn("CAM_04", cam_ids)

    def test_dynamic_worker_instantiation(self):
        """Requesting an unlisted camera ID must instantiate a new worker dynamically."""
        worker = self.service.get_worker("CAM_VAULT_09")
        self.assertIsNotNone(worker)
        self.assertEqual(worker.camera_id, "CAM_VAULT_09")
        self.assertIn("CAM_VAULT_09", self.service.workers)

    def test_independent_worker_status_and_properties(self):
        """Workers must maintain independent running state and threat levels."""
        w1 = self.service.get_worker("CAM_01")
        w2 = self.service.get_worker("CAM_02")

        w1.is_running = True
        w1.current_tracks_count = 3
        w1.active_threat_level = "HIGH RISK"

        w2.is_running = False
        w2.current_tracks_count = 0
        w2.active_threat_level = "NORMAL"

        status_all = self.service.get_status(camera_id="all")
        self.assertTrue(status_all["any_running"])
        self.assertEqual(status_all["total_active_tracks"], 3)

        s1 = w1.get_status()
        self.assertEqual(s1["active_threat_level"], "HIGH RISK")
        self.assertEqual(s1["current_tracks_count"], 3)

        s2 = w2.get_status()
        self.assertEqual(s2["active_threat_level"], "NORMAL")
        self.assertEqual(s2["current_tracks_count"], 0)

        # Clean up
        w1.is_running = False

    def test_backward_compatibility_delegates_to_cam01(self):
        """Service properties must remain backward compatible with legacy single-camera API."""
        w1 = self.service.get_worker("CAM_01")
        w1.is_running = False
        w1.fps = 24.5

        self.assertFalse(self.service.is_running)
        self.assertEqual(self.service.camera_id, "CAM_01")

        w1.is_running = True
        self.assertTrue(self.service.is_running)

        w1.is_running = False

    def test_stop_all_cameras(self):
        """Calling stop('all') or stop() must gracefully stop all active workers."""
        w1 = self.service.get_worker("CAM_01")
        w2 = self.service.get_worker("CAM_02")
        w1.is_running = True
        w2.is_running = True

        res = self.service.stop(camera_id="all")
        self.assertEqual(res["status"], "ALL_STOPPED")
        self.assertIn("CAM_01", res["stopped"])
        self.assertIn("CAM_02", res["stopped"])
        self.assertFalse(w1.is_running)
        self.assertFalse(w2.is_running)


if __name__ == "__main__":
    unittest.main()
