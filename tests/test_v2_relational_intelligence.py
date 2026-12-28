import unittest
from src.interaction_analyzer import InteractionAnalyzer, InteractionType
from src.contextual_threat_engine import ContextualThreatEngine
from src.zone_manager import ZoneType


class TestV2RelationalIntelligence(unittest.TestCase):

    def setUp(self):
        self.analyzer = InteractionAnalyzer(
            chase_min_speed=50.0,
            chase_min_duration=1.0,
            chase_max_initial_dist=300.0,
            fight_proximity_dist=75.0,
            fight_min_kinetic_variance=15.0,
            fight_min_duration=1.0,
            luggage_association_dist=100.0,
            luggage_abandon_dist=200.0,
            unattended_time_threshold=4.0
        )
        self.threat_engine = ContextualThreatEngine()

    def test_chase_detection_pursuit(self):
        """Target A running followed by Target B running behind along same trajectory triggers CHASE."""
        dt = 0.1
        t = 0.0

        p1_x, p1_y = 200.0, 100.0  # Pursued target (in front)
        p2_x, p2_y = 100.0, 100.0  # Chaser (behind)
        spd1 = 80.0
        spd2 = 95.0

        chase_event = None
        # Simulate 15 frames (1.5 seconds) of pursuit moving eastward (+X)
        for _ in range(15):
            t += dt
            p1_x += spd1 * dt
            p2_x += spd2 * dt

            people = [
                {"track_id": 1, "center": (p1_x, p1_y), "speed": spd1},
                {"track_id": 2, "center": (p2_x, p2_y), "speed": spd2}
            ]
            report = self.analyzer.analyze_interactions(people, dt=dt, timestamp=t)
            if report["has_interactions"]:
                for inter in report["interactions"]:
                    if inter["interaction_type"] == InteractionType.CHASE:
                        chase_event = inter
                        break

        self.assertIsNotNone(chase_event, "Chasing pursuit was not detected")
        self.assertEqual(chase_event["threat_level"], "HIGH RISK")
        self.assertEqual(chase_event["score"], 5)
        self.assertEqual(chase_event["chaser_id"], 2)
        self.assertEqual(chase_event["pursued_id"], 1)

        # Verify ContextualThreatEngine elevates threat when interaction is present
        act_run = {"status": "RUNNING", "posture": "STANDING", "movement_speed": spd2}
        threat = self.threat_engine.evaluate(act_run, interaction_data=chase_event)
        self.assertEqual(threat["activity"], "CHASE_DETECTED")
        self.assertEqual(threat["threat_level"], "HIGH RISK")
        self.assertEqual(threat["score"], 5)

    def test_parallel_jogging_not_chasing(self):
        """Two individuals jogging side-by-side along parallel paths must NOT trigger CHASE."""
        dt = 0.1
        t = 0.0

        # Jogging side-by-side: separated along Y (vertical), moving together along X (horizontal)
        p1_x, p1_y = 100.0, 100.0
        p2_x, p2_y = 100.0, 170.0  # 70px side-by-side
        spd = 80.0

        chase_detected = False
        for _ in range(20):
            t += dt
            p1_x += spd * dt
            p2_x += spd * dt

            people = [
                {"track_id": 10, "center": (p1_x, p1_y), "speed": spd},
                {"track_id": 11, "center": (p2_x, p2_y), "speed": spd}
            ]
            report = self.analyzer.analyze_interactions(people, dt=dt, timestamp=t)
            if any(i["interaction_type"] == InteractionType.CHASE for i in report["interactions"]):
                chase_detected = True
                break

        self.assertFalse(chase_detected, "Side-by-side jogging was falsely classified as chasing")

    def test_fight_detection_erratic_contact(self):
        """Two individuals locked in close proximity with erratic kinetic motion must trigger FIGHT."""
        dt = 0.1
        t = 0.0

        fight_event = None
        # Simulate 15 frames of close contact with alternating erratic speeds
        for i in range(15):
            t += dt
            # Erratic alternating motion
            jitter1 = 35.0 if i % 2 == 0 else -30.0
            jitter2 = -28.0 if i % 2 == 0 else 32.0

            p1 = (150.0 + jitter1 * 0.1, 200.0)
            p2 = (185.0 + jitter2 * 0.1, 200.0)  # ~35px apart, well within fight_proximity_dist=75px

            spd1 = abs(jitter1)
            spd2 = abs(jitter2)

            people = [
                {"track_id": 5, "center": p1, "speed": spd1},
                {"track_id": 6, "center": p2, "speed": spd2}
            ]
            report = self.analyzer.analyze_interactions(people, dt=dt, timestamp=t)
            for inter in report["interactions"]:
                if inter["interaction_type"] == InteractionType.FIGHT:
                    fight_event = inter
                    break

        self.assertIsNotNone(fight_event, "Physical altercation was not detected")
        self.assertEqual(fight_event["threat_level"], "HIGH RISK")
        self.assertEqual(fight_event["score"], 5)
        self.assertIn(5, fight_event["track_ids"])
        self.assertIn(6, fight_event["track_ids"])

    def test_unattended_luggage_abandonment(self):
        """Stationary bag left behind after owner departs must trigger UNATTENDED_OBJECT after threshold."""
        dt = 0.5
        bag = {"id": "bag_01", "class_name": "backpack", "center": (100.0, 100.0), "box": [80, 80, 120, 120]}

        # Step 1: Owner (Track #7) standing next to bag at t=0
        people_near = {7: (115.0, 105.0)}
        alerts_1 = self.analyzer.evaluate_unattended_objects([bag], people_near, dt=dt)
        self.assertEqual(len(alerts_1), 0, "Bag next to owner must not trigger alert")
        self.assertEqual(self.analyzer.tracked_objects["bag_01"]["last_owner_id"], 7)

        # Step 2: Owner walks far away to (400, 400) (> 200px)
        people_far = {7: (400.0, 400.0)}

        unattended_alert = None
        # Accumulate 10 seconds of unaccompanied time (threshold is 4.0s)
        for _ in range(10):
            alerts = self.analyzer.evaluate_unattended_objects([bag], people_far, dt=dt)
            if alerts:
                unattended_alert = alerts[0]

        self.assertIsNotNone(unattended_alert, "Unattended bag was not triggered after owner departed")
        self.assertEqual(unattended_alert["interaction_type"], InteractionType.UNATTENDED_OBJECT)
        self.assertEqual(unattended_alert["class_name"], "backpack")
        self.assertEqual(unattended_alert["last_owner_id"], 7)
        self.assertEqual(unattended_alert["threat_level"], "HIGH RISK")
        self.assertEqual(unattended_alert["score"], 5)

    def test_bag_with_owner_not_unattended(self):
        """Stationary bag whose owner remains close must NOT trigger UNATTENDED_OBJECT."""
        dt = 0.5
        bag = {"id": "bag_02", "class_name": "suitcase", "center": (200.0, 200.0), "box": [180, 180, 220, 220]}
        owner_pos = {9: (210.0, 205.0)}  # 11px away

        triggered = False
        for _ in range(15):  # 7.5 seconds
            alerts = self.analyzer.evaluate_unattended_objects([bag], owner_pos, dt=dt)
            if alerts:
                triggered = True
                break

        self.assertFalse(triggered, "Bag attended by owner was falsely flagged as unattended")


if __name__ == "__main__":
    unittest.main()
