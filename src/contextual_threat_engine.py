from typing import Dict, Any, List, Optional
from src.threat_classifier import ThreatClassifier
from src.zone_manager import ZoneType


CRITICAL_INTERACTION_ACTIVITIES = {
    "ARMED_THREAT",
    "WEAPON_DETECTED",
    "ROBBERY_THREAT",
    "FIGHT_DETECTION",
    "ASSAULT_STRIKE",
    "BAG_SNATCHING",
    "PICKPOCKETING",
    "THEFT_ATTEMPT",
    "CHASE_DETECTED",
    "UNATTENDED_OBJECT",
    "ABANDONED_BAG",
    "VEHICLE_INTRUSION",
    "ACCIDENT_DETECTED",
    "FIRE_DETECTED",
    "SMOKE_DETECTED",
}


class ContextualThreatEngine:
    """
    AEGIS Situation Intelligence Contextual Threat Engine (V2.6).
    Evaluates threat by combining:
    Activity + Posture + Biomechanical Actions + Zone Rules + Spatial Dwell + Multi-Entity Crimes.
    """

    def __init__(self):
        self.base_classifier = ThreatClassifier()

    def evaluate(
        self,
        activity_data: Dict[str, Any],
        spatial_data: Optional[Dict[str, Any]] = None,
        crowd_detected: bool = False,
        interaction_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Combines activity perception with spatial zone context and multi-entity interactions.
        Returns final threat_level, threat_score, situational_activity, category, and structured reasons.
        """
        raw_status = activity_data.get("status", "NORMAL")
        posture = activity_data.get("posture", "STANDING")
        stationary_dur = activity_data.get("stationary_duration", 0.0)
        speed = activity_data.get("movement_speed", 0.0)

        # Baseline threat from ThreatClassifier
        base_threat = self.base_classifier.classify(raw_status, crowd_detected)
        final_score = base_threat["score"]
        situational_activity = raw_status
        reasons: List[str] = []

        # Incorporate relational / crime interaction alerts
        has_critical_interaction = False
        if interaction_data is not None:
            itype = interaction_data.get("interaction_type")
            if itype:
                situational_activity = itype
                final_score = max(final_score, interaction_data.get("score", 5))
                reasons.extend(interaction_data.get("reasons", []))
                has_critical_interaction = itype in CRITICAL_INTERACTION_ACTIVITIES

        if spatial_data is None:
            if final_score >= 4:
                threat_level = "HIGH RISK"
            elif final_score >= 2:
                threat_level = "SUSPICIOUS"
            else:
                threat_level = "NORMAL"

            return {
                "activity": situational_activity,
                "category": self.base_classifier.get_category(situational_activity),
                "score": final_score,
                "threat_level": threat_level,
                "reasons": reasons if reasons else [f"Target performing {raw_status} in unzoned area"],
                "zone_type": ZoneType.PUBLIC,
                "primary_zone": "PUBLIC AREA",
                "interaction": interaction_data
            }

        zone_type = spatial_data.get("zone_type", ZoneType.PUBLIC)
        primary_zone = spatial_data.get("primary_zone", "PUBLIC AREA")
        is_intrusion = spatial_data.get("is_intrusion", False)
        dwell_time = spatial_data.get("dwell_time", 0.0)
        tripwire = spatial_data.get("tripwire_crossed")

        # Inherit spatial reasons
        reasons.extend(spatial_data.get("reasons", []))

        # ========================================================
        # Contextual Threat Rules Matrix
        # ========================================================
        # Preserve critical multi-entity / weapon crime labels while adding zone context
        if has_critical_interaction:
            if zone_type in (ZoneType.DANGER, ZoneType.RESTRICTED) and is_intrusion:
                final_score = 5
                reasons.append(f"Incident occurred inside {zone_type} zone '{primary_zone}'")
            elif tripwire is not None:
                final_score = 5
                reasons.append(f"Combined with tripwire crossing: {tripwire.get('name')}")

        # 1. Postural Emergencies (Always Critical / High Risk anywhere)
        elif raw_status in ["FALL_DETECTED", "LYING_DOWN", "UNCONSCIOUS_FALL"]:
            situational_activity = "UNCONSCIOUS_FALL" if raw_status == "UNCONSCIOUS_FALL" else "FALL_DETECTED"
            final_score = 5
            reasons.append(
                f"Unresponsive motionless person collapsed on ground in {primary_zone}"
                if raw_status == "UNCONSCIOUS_FALL"
                else f"Person collapsed on ground in {primary_zone}"
            )

        # 2. Virtual Tripwire Breach
        elif tripwire is not None:
            situational_activity = "TRIPWIRE_BREACH"
            final_score = max(final_score, 4)
            reasons.append(f"Virtual tripwire perimeter crossed: {tripwire.get('name')}")

        # 3. Danger Zone Immediate Breach
        elif zone_type == ZoneType.DANGER and is_intrusion:
            situational_activity = "PERIMETER_BREACH"
            final_score = 5
            reasons.append(f"Target penetrated high-security DANGER zone '{primary_zone}'")

        # 4. Restricted Zone Intrusion Rules
        elif zone_type == ZoneType.RESTRICTED and is_intrusion:
            if raw_status == "RUNNING":
                situational_activity = "ESCAPE_ATTEMPT"
                final_score = 5
                reasons.append(f"Target sprinting ({speed:.0f} px/s) inside RESTRICTED zone '{primary_zone}'")
            elif raw_status == "LOITERING":
                situational_activity = "RESTRICTED_LOITERING"
                final_score = 5
                reasons.append(f"Target loitering inside RESTRICTED zone '{primary_zone}' for {dwell_time:.1f}s")
            elif raw_status in ("CROUCHING", "SUSPICIOUS_TAMPERING"):
                situational_activity = "SUSPICIOUS_TAMPERING"
                final_score = 5 if raw_status == "SUSPICIOUS_TAMPERING" else 4
                reasons.append(f"Target crouching/tampering inside RESTRICTED zone '{primary_zone}'")
            elif raw_status in ("AGGRESSIVE_POSTURE", "ERRATIC_BEHAVIOR"):
                situational_activity = raw_status
                final_score = 5
                reasons.append(f"{raw_status} inside RESTRICTED zone '{primary_zone}'")
            else:
                situational_activity = "INTRUSION"
                final_score = max(final_score, 4)
                reasons.append(f"Unauthorized presence in RESTRICTED zone '{primary_zone}' ({dwell_time:.1f}s)")

        # 5. Entry / Exit Zone Rules
        elif zone_type == ZoneType.ENTRY_EXIT:
            if raw_status == "LOITERING":
                situational_activity = "PORTAL_BLOCKAGE"
                final_score = 4
                reasons.append(f"Target obstructing entrance/exit portal for {stationary_dur:.1f}s")
            elif raw_status == "RUNNING":
                situational_activity = "RAPID_TRANSIT"
                final_score = max(final_score, 3)
                reasons.append(f"Fast transit through entry/exit zone ({speed:.0f} px/s)")
            elif raw_status in ("SUSPICIOUS_TAMPERING", "AGGRESSIVE_POSTURE"):
                final_score = max(final_score, 4)
                reasons.append(f"{raw_status} at entry/exit portal '{primary_zone}'")

        # 6. Public Zone Contextual Scaling
        elif zone_type == ZoneType.PUBLIC:
            if raw_status == "RUNNING" and speed < 120.0:
                # Moderate jogging in public zone is de-escalated to LOW
                final_score = 1
                reasons.append(f"Normal public jogging in {primary_zone}")
            elif raw_status == "HANDS_RAISED":
                final_score = max(final_score, 3)
                reasons.append(f"Distress / Hands raised gesture detected in {primary_zone}")
            elif raw_status == "AGGRESSIVE_POSTURE":
                final_score = max(final_score, 3)
                reasons.append(f"Aggressive striking/kicking posture detected in {primary_zone}")
            elif raw_status == "ERRATIC_BEHAVIOR":
                final_score = max(final_score, 3)
                reasons.append(f"Erratic agitation / direction reversals in {primary_zone}")
            elif raw_status == "SUSPICIOUS_TAMPERING":
                final_score = max(final_score, 4)
                reasons.append(f"Suspicious crouching & hand tampering detected in {primary_zone}")
            elif raw_status == "LOITERING":
                final_score = max(final_score, 4)
                reasons.append(f"Prolonged stationary loitering ({stationary_dur:.1f}s) in {primary_zone}")

        # Map final score to threat level
        if final_score >= 4:
            threat_level = "HIGH RISK"
        elif final_score >= 2:
            threat_level = "SUSPICIOUS"
        else:
            threat_level = "NORMAL"

        if not reasons:
            reasons.append(f"{situational_activity} activity in {primary_zone}")

        return {
            "activity": situational_activity,
            "category": self.base_classifier.get_category(situational_activity),
            "raw_status": raw_status,
            "posture": posture,
            "score": final_score,
            "threat_level": threat_level,
            "zone_type": zone_type,
            "primary_zone": primary_zone,
            "dwell_time": dwell_time,
            "is_intrusion": is_intrusion,
            "reasons": reasons,
            "interaction": interaction_data
        }
