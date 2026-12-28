import unittest
import tempfile
import shutil
import json
from pathlib import Path
import numpy as np

from src.evidence_packager import EvidencePackager, FrameRingBuffer


class TestV2EvidencePackager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.evidence_path = Path(self.temp_dir)
        self.packager = EvidencePackager(
            evidence_dir=self.evidence_path,
            pre_event_buffer_seconds=2.0,
            fps=10.0
        )

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_frame_ring_buffer_capacity_and_eviction(self):
        """Ring buffer must maintain max capacity and discard oldest frames first."""
        buf = FrameRingBuffer(capacity=5)
        for i in range(10):
            dummy_frame = np.zeros((50, 50, 3), dtype=np.uint8)
            dummy_frame[0, 0] = i  # Mark with sequence number
            buf.push(dummy_frame, timestamp=float(i))

        snapshot = buf.snapshot()
        self.assertEqual(len(snapshot), 5)
        # Oldest should be index 5, newest index 9
        self.assertEqual(snapshot[0][0], 5.0)
        self.assertEqual(snapshot[-1][0], 9.0)
        self.assertEqual(snapshot[0][1][0, 0, 0], 5)

        buf.clear()
        self.assertEqual(len(buf.snapshot()), 0)

    def test_compile_video_clip(self):
        """Must compile buffered frames into a valid MP4 video clip."""
        # Push 15 synthetic frames (1.5 seconds at 10 fps)
        for i in range(15):
            frame = np.full((120, 160, 3), fill_value=i * 10, dtype=np.uint8)
            self.packager.push_live_frame(frame, timestamp=float(i))

        clip_meta = self.packager.compile_video_clip("ALT_TEST_CLIP_01")
        self.assertIsNotNone(clip_meta)
        self.assertEqual(clip_meta["frames_count"], 15)
        self.assertEqual(clip_meta["duration_seconds"], 1.5)
        self.assertEqual(clip_meta["resolution"], "160x120")
        self.assertTrue(Path(clip_meta["clip_path"]).exists())
        self.assertGreater(Path(clip_meta["clip_path"]).stat().st_size, 0)

    def test_generate_html_dossier(self):
        """HTML dossier must render complete incident data, XAI reasons, and narrative stepper."""
        mock_incident = {
            "alert_id": "ALT_20261007_001",
            "timestamp": "2026-10-07 14:30:00",
            "camera_id": "CAM_02",
            "threat_level": "HIGH RISK",
            "activity": "UNAUTHORIZED_ACCESS_AND_ESCAPE",
            "zone": "Perimeter Vault",
            "confidence": 0.94,
            "score": 5,
            "status": "CRITICAL",
            "reasons": [
                "Zone: Perimeter Vault (dwelling > 3.0s)",
                "Tripwire: PERIMETER_FENCE breached",
                "Evasion sprint detected"
            ],
            "narrative": {
                "title": "Perimeter Breach & Evasion",
                "confidence": 0.92,
                "executive_summary": "Target entered Perimeter Vault then fled at high velocity.",
                "timeline": [
                    {"activity": "INTRUSION", "start_time": 0.0, "end_time": 3.0, "zone": "Perimeter Vault", "duration": 3.0},
                    {"activity": "ESCAPE_ATTEMPT", "start_time": 3.0, "end_time": 5.0, "zone": "Exit Lane", "duration": 2.0}
                ]
            }
        }

        html = self.packager.generate_html_dossier(mock_incident)
        self.assertIn("ALT_20261007_001", html)
        self.assertIn("Perimeter Vault", html)
        self.assertIn("HIGH RISK", html)
        self.assertIn("Tripwire: PERIMETER_FENCE breached", html)
        self.assertIn("Perimeter Breach & Evasion", html)
        self.assertIn("AEGIS V2 FORENSIC INCIDENT DOSSIER", html)

    def test_export_dossier_manifest_and_files(self):
        """Export must save both .html and .json files to the dossiers directory."""
        mock_incident = {
            "alert_id": "ALT_20261007_002",
            "timestamp": "2026-10-07 15:00:00",
            "camera_id": "CAM_01",
            "threat_level": "SUSPICIOUS",
            "activity": "COVERT_CASING_AND_TAMPERING",
            "zone": "Server Room",
            "confidence": 0.88,
            "score": 3,
            "status": "PENDING",
            "reasons": ["Prolonged loitering in secure zone"]
        }

        manifest = self.packager.export_dossier(mock_incident)
        self.assertEqual(manifest["incident_id"], "ALT_20261007_002")
        self.assertTrue(Path(manifest["dossier_html_path"]).exists())

        # Verify JSON file on disk
        json_path = self.packager.dossiers_dir / "ALT_20261007_002.json"
        self.assertTrue(json_path.exists())
        with open(json_path, "r", encoding="utf-8") as f:
            disk_data = json.load(f)
        self.assertEqual(disk_data["incident_id"], "ALT_20261007_002")
        self.assertEqual(disk_data["incident"]["threat_level"], "SUSPICIOUS")


if __name__ == "__main__":
    unittest.main()
