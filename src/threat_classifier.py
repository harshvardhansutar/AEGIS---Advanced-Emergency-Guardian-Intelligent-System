from typing import Dict, Any


class ThreatClassifier:
    """
    AEGIS Threat & Crime Classification Matrix.
    Maps individual activities, postures, relational interactions, weapon/object alerts,
    environmental hazards (fire/smoke), accidents, and spatial violations onto calibrated
    threat scores (0-5), threat levels, and crime categories.
    """

    def __init__(self):
        self.activity_scores: Dict[str, int] = {
            # Benign / Baseline (Score 0-1)
            "NORMAL": 0,
            "STANDING": 0,
            "WALKING": 0,
            "SITTING": 0,
            "PROLONGED_SITTING": 1,

            # Suspicious / Elevated Motion & Posture (Score 2-3)
            "RUNNING": 2,
            "CROUCHING": 2,
            "HANDS_RAISED": 3,
            "RAPID_TRANSIT": 3,
            "ERRATIC_BEHAVIOR": 3,
            "AGGRESSIVE_POSTURE": 3,
            "CONCEALED_CROUCHING": 3,
            "BAG_LEFT_BEHIND": 3,

            # High Risk — Violations, Perimeter, Smoke, & Crowd (Score 4)
            "LOITERING": 4,
            "CROWD": 4,
            "TRIPWIRE_BREACH": 4,
            "INTRUSION": 4,
            "TRESPASSING": 4,
            "SUSPICIOUS_TAMPERING": 4,
            "VANDALISM_TAMPERING": 4,
            "PORTAL_BLOCKAGE": 4,
            "SMOKE_DETECTED": 4,

            # Critical High Risk — Violent Crimes, Weapons, Theft, Accidents, Fire, Medical (Score 5)
            "FALL_DETECTED": 5,
            "LYING_DOWN": 5,
            "UNCONSCIOUS_FALL": 5,
            "FIRE_DETECTED": 5,
            "ACCIDENT_DETECTED": 5,
            "VEHICLE_COLLISION": 5,
            "PEDESTRIAN_STRUCK": 5,
            "PERIMETER_BREACH": 5,
            "ESCAPE_ATTEMPT": 5,
            "RESTRICTED_LOITERING": 5,
            "CHASE_DETECTED": 5,
            "FIGHT_DETECTION": 5,
            "ASSAULT_STRIKE": 5,
            "PHYSICAL_ASSAULT": 5,
            "ROBBERY_THREAT": 5,
            "WEAPON_DETECTED": 5,
            "ARMED_THREAT": 5,
            "PICKPOCKETING": 5,
            "THEFT_ATTEMPT": 5,
            "BAG_SNATCHING": 5,
            "UNATTENDED_OBJECT": 5,
            "ABANDONED_BAG": 5,
            "VEHICLE_INTRUSION": 5,
            "CROWD_PANIC": 5,
        }

        self.activity_categories: Dict[str, str] = {
            "NORMAL": "NORMAL",
            "STANDING": "NORMAL",
            "WALKING": "NORMAL",
            "SITTING": "NORMAL",
            "PROLONGED_SITTING": "SURVEILLANCE",
            "RUNNING": "MOTION",
            "CROUCHING": "POSTURE",
            "HANDS_RAISED": "DISTRESS",
            "RAPID_TRANSIT": "MOTION",
            "ERRATIC_BEHAVIOR": "BEHAVIORAL",
            "AGGRESSIVE_POSTURE": "VIOLENCE",
            "CONCEALED_CROUCHING": "STEALTH",
            "LOITERING": "TRESPASS",
            "CROWD": "CROWD",
            "CROWD_PANIC": "CROWD",
            "TRIPWIRE_BREACH": "PERIMETER",
            "INTRUSION": "TRESPASS",
            "TRESPASSING": "TRESPASS",
            "SUSPICIOUS_TAMPERING": "VANDALISM",
            "VANDALISM_TAMPERING": "VANDALISM",
            "PORTAL_BLOCKAGE": "OBSTRUCTION",
            "FALL_DETECTED": "MEDICAL",
            "LYING_DOWN": "MEDICAL",
            "UNCONSCIOUS_FALL": "MEDICAL",
            "FIRE_DETECTED": "HAZARD",
            "SMOKE_DETECTED": "HAZARD",
            "ACCIDENT_DETECTED": "ACCIDENT",
            "VEHICLE_COLLISION": "ACCIDENT",
            "PEDESTRIAN_STRUCK": "ACCIDENT",
            "PERIMETER_BREACH": "PERIMETER",
            "ESCAPE_ATTEMPT": "EVASION",
            "RESTRICTED_LOITERING": "TRESPASS",
            "CHASE_DETECTED": "VIOLENCE",
            "FIGHT_DETECTION": "VIOLENCE",
            "ASSAULT_STRIKE": "VIOLENCE",
            "PHYSICAL_ASSAULT": "VIOLENCE",
            "ROBBERY_THREAT": "ROBBERY",
            "WEAPON_DETECTED": "WEAPON",
            "ARMED_THREAT": "WEAPON",
            "PICKPOCKETING": "THEFT",
            "THEFT_ATTEMPT": "THEFT",
            "BAG_SNATCHING": "THEFT",
            "UNATTENDED_OBJECT": "SUSPICIOUS_OBJECT",
            "ABANDONED_BAG": "SUSPICIOUS_OBJECT",
            "BAG_LEFT_BEHIND": "SUSPICIOUS_OBJECT",
            "VEHICLE_INTRUSION": "PERIMETER",
        }

    def get_score(self, activity: str) -> int:
        return self.activity_scores.get(activity, 0)

    def get_category(self, activity: str) -> str:
        return self.activity_categories.get(activity, "UNKNOWN")

    def classify(
        self,
        activity: str,
        crowd_detected: bool = False
    ) -> Dict[str, Any]:
        score = self.activity_scores.get(activity, 0)

        # Crowd belongs to a separate aggregate event stream. The optional
        # argument remains for backwards compatibility, but must never turn
        # an individual's activity into a crowd incident.

        if score >= 4:
            threat_level = "HIGH RISK"
        elif score >= 2:
            threat_level = "SUSPICIOUS"
        else:
            threat_level = "NORMAL"

        return {
            "activity": activity,
            "category": self.get_category(activity),
            "score": score,
            "threat_level": threat_level
        }
