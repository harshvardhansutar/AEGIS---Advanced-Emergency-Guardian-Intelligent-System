import unittest
from pathlib import Path
import tempfile
from src.zone_manager import ZoneManager, SpatialZone, VirtualTripwire, ZoneType
from src.contextual_threat_engine import ContextualThreatEngine


class TestV2SpatialIntelligence(unittest.TestCase):

    def setUp(self):
        self.temp_file = Path(tempfile.mktemp(suffix=".json"))
        self.zone_mgr = ZoneManager(data_file=self.temp_file)
        self.threat_engine = ContextualThreatEngine()

    def tearDown(self):
        if self.temp_file.exists():
            self.temp_file.unlink(missing_ok=True)

    def test_point_in_polygon_ray_casting(self):
        """Test Point-in-Polygon containment for rectangular and non-convex polygons."""
        # Box from (100, 100) to (300, 300)
        zone = SpatialZone(
            zone_id="z1",
            name="Test Zone",
            zone_type=ZoneType.RESTRICTED,
            polygon=[(100, 100), (300, 100), (300, 300), (100, 300)]
        )

        self.assertTrue(zone.contains_point((200, 200)))
        self.assertTrue(zone.contains_point((150, 150)))
        self.assertFalse(zone.contains_point((50, 50)))
        self.assertFalse(zone.contains_point((350, 200)))

    def test_zone_dwell_and_intrusion_trigger(self):
        """Target entering restricted zone must trigger intrusion only after dwell threshold."""
        zone = SpatialZone(
            zone_id="sec_vault",
            name="Bank Vault",
            zone_type=ZoneType.RESTRICTED,
            polygon=[(100, 100), (300, 100), (300, 300), (100, 300)],
            dwell_threshold=2.0
        )
        self.zone_mgr.add_zone(zone)

        # 1. Target enters at t=0s, dt=0.5s -> Dwell=0.5s, should NOT be intrusion yet
        eval_1 = self.zone_mgr.evaluate_target(track_id=1, feet_position=(200, 200), dt=0.5)
        self.assertFalse(eval_1["is_intrusion"])
        self.assertEqual(eval_1["zone_type"], ZoneType.RESTRICTED)

        # 2. Target remains inside for another 1.0s (total dwell = 1.5s < 2.0s)
        eval_2 = self.zone_mgr.evaluate_target(track_id=1, feet_position=(200, 200), dt=1.0)
        self.assertFalse(eval_2["is_intrusion"])

        # 3. Target remains inside for another 1.0s (total dwell = 2.5s >= 2.0s) -> INTRUSION!
        eval_3 = self.zone_mgr.evaluate_target(track_id=1, feet_position=(200, 200), dt=1.0)
        self.assertTrue(eval_3["is_intrusion"])
        self.assertEqual(eval_3["intrusion_zone"]["zone_id"], "sec_vault")
        self.assertGreater(len(eval_3["reasons"]), 0)

    def test_virtual_tripwire_crossing(self):
        """Virtual tripwire crossing must detect crossing trajectory and enforce direction."""
        # Tripwire from (200, 100) to (200, 300) (vertical line at x=200)
        wire = VirtualTripwire(
            tripwire_id="wire_fence",
            name="Perimeter Fence",
            start_point=(200, 100),
            end_point=(200, 300),
            direction="FORWARD"  # x moving from left to right (x < 200 to x > 200)
        )
        self.zone_mgr.add_tripwire(wire)

        # 1. Target at x=150 (left of fence)
        self.zone_mgr.evaluate_target(track_id=2, feet_position=(150, 200), dt=0.1)

        # 2. Target moves to x=250 (crosses fence left-to-right)
        eval_cross = self.zone_mgr.evaluate_target(track_id=2, feet_position=(250, 200), dt=0.1)
        self.assertTrue(eval_cross["is_intrusion"])
        self.assertIsNotNone(eval_cross["tripwire_crossed"])
        self.assertEqual(eval_cross["tripwire_crossed"]["tripwire_id"], "wire_fence")

    def test_contextual_threat_escalation(self):
        """Contextual Threat Engine must elevate threat level based on spatial zone context."""
        # Scenario A: Running in PUBLIC zone -> Normal / Low jogging
        act_run = {
            "status": "RUNNING",
            "posture": "STANDING",
            "movement_speed": 100.0,
            "stationary_duration": 0.0
        }
        spatial_pub = {
            "zone_type": ZoneType.PUBLIC,
            "primary_zone": "Public Park",
            "is_intrusion": False,
            "dwell_time": 0.0,
            "tripwire_crossed": None,
            "reasons": []
        }
        threat_pub = self.threat_engine.evaluate(act_run, spatial_pub)
        self.assertEqual(threat_pub["threat_level"], "NORMAL")
        self.assertEqual(threat_pub["score"], 1)

        # Scenario B: Running in RESTRICTED zone with intrusion active -> ESCAPE ATTEMPT (HIGH RISK)
        spatial_rest = {
            "zone_type": ZoneType.RESTRICTED,
            "primary_zone": "Secure Vault",
            "is_intrusion": True,
            "dwell_time": 4.5,
            "tripwire_crossed": None,
            "reasons": ["Target breached vault"]
        }
        threat_rest = self.threat_engine.evaluate(act_run, spatial_rest)
        self.assertEqual(threat_rest["threat_level"], "HIGH RISK")
        self.assertEqual(threat_rest["activity"], "ESCAPE_ATTEMPT")
        self.assertEqual(threat_rest["score"], 5)
        self.assertTrue(any("RESTRICTED" in r for r in threat_rest["reasons"]))

        # Scenario C: Target in DANGER zone -> Immediate PERIMETER BREACH
        act_walk = {
            "status": "WALKING",
            "posture": "STANDING",
            "movement_speed": 40.0,
            "stationary_duration": 0.0
        }
        spatial_danger = {
            "zone_type": ZoneType.DANGER,
            "primary_zone": "High Voltage Rail",
            "is_intrusion": True,
            "dwell_time": 0.2,
            "tripwire_crossed": None,
            "reasons": ["Breached rail"]
        }
        threat_danger = self.threat_engine.evaluate(act_walk, spatial_danger)
        self.assertEqual(threat_danger["threat_level"], "HIGH RISK")
        self.assertEqual(threat_danger["activity"], "PERIMETER_BREACH")
        self.assertEqual(threat_danger["score"], 5)


if __name__ == "__main__":
    unittest.main()
