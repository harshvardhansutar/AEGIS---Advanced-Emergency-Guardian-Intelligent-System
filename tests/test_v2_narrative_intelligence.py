import unittest
from src.event_chain_manager import EventChainManager, NarrativeType


class TestV2NarrativeIntelligence(unittest.TestCase):

    def setUp(self):
        self.chain_mgr = EventChainManager(window_seconds=60.0)

    def test_unauthorized_access_and_escape(self):
        """Intrusion followed by high-speed evasion must synthesize UNAUTHORIZED_ACCESS_AND_ESCAPE."""
        # Stage 1: Target enters restricted vault
        self.chain_mgr.record_stage(
            track_id=1,
            activity="INTRUSION",
            threat_level="HIGH RISK",
            timestamp=4.0,
            duration=4.0,
            zone="Restricted Vault",
            score=5,
            reasons=["Dwelled in vault > 2s"]
        )

        # Stage 2: Target rapidly sprints out
        narrative = self.chain_mgr.record_stage(
            track_id=1,
            activity="ESCAPE_ATTEMPT",
            threat_level="HIGH RISK",
            timestamp=8.0,
            duration=4.0,
            zone="Exit Corridor",
            score=5,
            reasons=["High speed sprint away from perimeter"]
        )

        self.assertIsNotNone(narrative, "Narrative was not synthesized")
        self.assertEqual(narrative["narrative_type"], NarrativeType.UNAUTHORIZED_ACCESS_AND_ESCAPE)
        self.assertEqual(narrative["severity"], "HIGH RISK")
        self.assertEqual(narrative["primary_track_id"], 1)
        self.assertEqual(narrative["stages_count"], 2)
        self.assertGreaterEqual(narrative["confidence"], 0.90)
        self.assertIn("Restricted Vault", narrative["executive_summary"])
        self.assertEqual(len(narrative["timeline"]), 2)

    def test_covert_casing_and_tampering(self):
        """Prolonged loitering followed by crouching must synthesize COVERT_CASING_AND_TAMPERING."""
        # Stage 1: Prolonged loitering in secure zone
        self.chain_mgr.record_stage(
            track_id=2,
            activity="RESTRICTED_LOITERING",
            threat_level="HIGH RISK",
            timestamp=12.0,
            duration=10.0,
            zone="ATM Lobby",
            score=4
        )

        # Stage 2: Drops down to crouch/tamper
        narrative = self.chain_mgr.record_stage(
            track_id=2,
            activity="SUSPICIOUS_TAMPERING",
            threat_level="HIGH RISK",
            timestamp=16.0,
            duration=4.0,
            zone="ATM Lobby",
            score=4
        )

        self.assertIsNotNone(narrative)
        self.assertEqual(narrative["narrative_type"], NarrativeType.COVERT_CASING_AND_TAMPERING)
        self.assertEqual(narrative["primary_track_id"], 2)
        self.assertIn("tamper", narrative["executive_summary"].lower())

    def test_pursuit_escalated_into_fight(self):
        """Chase followed by physical contact must synthesize PURSUIT_AND_VIOLENT_ALTERCATION."""
        # Stage 1: Chasing detected
        self.chain_mgr.record_stage(
            track_id=3,
            activity="CHASE_DETECTED",
            threat_level="HIGH RISK",
            timestamp=5.0,
            duration=2.5,
            zone="Perimeter Park",
            score=5,
            related_tracks=[4]
        )

        # Stage 2: Escalates into violent brawl
        narrative = self.chain_mgr.record_stage(
            track_id=3,
            activity="FIGHT_DETECTION",
            threat_level="HIGH RISK",
            timestamp=8.0,
            duration=3.0,
            zone="Perimeter Park",
            score=5,
            related_tracks=[4]
        )

        self.assertIsNotNone(narrative)
        self.assertEqual(narrative["narrative_type"], NarrativeType.PURSUIT_AND_VIOLENT_ALTERCATION)
        self.assertEqual(narrative["severity"], "HIGH RISK")
        self.assertIn(3, narrative["related_track_ids"])
        self.assertIn(4, narrative["related_track_ids"])

    def test_medical_distress_collapse(self):
        """Distress posturing followed by falling must synthesize MEDICAL_DISTRESS_COLLAPSE."""
        # Stage 1: Distress gestures
        self.chain_mgr.record_stage(
            track_id=5,
            activity="HANDS_RAISED",
            threat_level="SUSPICIOUS",
            timestamp=6.0,
            duration=3.0,
            zone="Main Hallway",
            score=3
        )

        # Stage 2: Sudden collapse
        narrative = self.chain_mgr.record_stage(
            track_id=5,
            activity="FALL_DETECTED",
            threat_level="HIGH RISK",
            timestamp=10.0,
            duration=4.0,
            zone="Main Hallway",
            score=5
        )

        self.assertIsNotNone(narrative)
        self.assertEqual(narrative["narrative_type"], NarrativeType.MEDICAL_DISTRESS_COLLAPSE)
        self.assertIn("collapse", narrative["executive_summary"].lower())

    def test_single_stage_no_narrative(self):
        """Single normal walking or standing event must not trigger any narrative."""
        narrative = self.chain_mgr.record_stage(
            track_id=9,
            activity="WALKING",
            threat_level="NORMAL",
            timestamp=5.0,
            duration=5.0,
            zone="Public Sidewalk",
            score=0
        )
        self.assertIsNone(narrative)


if __name__ == "__main__":
    unittest.main()
