from collections import deque
from typing import Dict, List, Optional, Tuple, Any
import time


class NarrativeType:
    UNAUTHORIZED_ACCESS_AND_ESCAPE = "UNAUTHORIZED_ACCESS_AND_ESCAPE"
    COVERT_CASING_AND_TAMPERING = "COVERT_CASING_AND_TAMPERING"
    PURSUIT_AND_VIOLENT_ALTERCATION = "PURSUIT_AND_VIOLENT_ALTERCATION"
    MEDICAL_DISTRESS_COLLAPSE = "MEDICAL_DISTRESS_COLLAPSE"
    SUSPICIOUS_PACKAGE_ABANDONMENT = "SUSPICIOUS_PACKAGE_ABANDONMENT"
    PERIMETER_INFILTRATION = "PERIMETER_INFILTRATION"
    PERSISTENT_INTRUSION = "PERSISTENT_INTRUSION"
    ARMED_ROBBERY_INCIDENT = "ARMED_ROBBERY_INCIDENT"
    THEFT_AND_FLIGHT = "THEFT_AND_FLIGHT"
    VIOLENT_ASSAULT_ESCALATION = "VIOLENT_ASSAULT_ESCALATION"


class EventChainManager:
    """
    AEGIS Temporal Event Chains & Narrative Sequencer (V2).
    Tracks multi-stage state transitions over time to reconstruct cohesive
    security incident narratives from isolated activity and spatial detections.
    """

    def __init__(self, window_seconds: float = 60.0):
        self.window_seconds = window_seconds

        # track_id -> deque of stage dicts:
        # { activity, threat_level, zone, start_time, end_time, duration, score, reasons }
        self.track_histories: Dict[int, deque] = {}

        # active_narratives: narrative_id -> narrative dict
        self.active_narratives: Dict[str, Dict[str, Any]] = {}

        # track_id -> latest narrative dict
        self.track_active_narrative: Dict[int, Dict[str, Any]] = {}

    def reset(self):
        """Resets all narrative states."""
        self.track_histories.clear()
        self.active_narratives.clear()
        self.track_active_narrative.clear()

    # ========================================================
    # 1. Event Ingestion & History Buffer
    # ========================================================

    def record_stage(
        self,
        track_id: int,
        activity: str,
        threat_level: str,
        timestamp: float,
        duration: float = 1.0,
        zone: str = "PUBLIC AREA",
        score: int = 0,
        reasons: Optional[List[str]] = None,
        related_tracks: Optional[List[int]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Records a completed or ongoing temporal stage for a track and evaluates
        whether a multi-stage security narrative pattern has been synthesized.
        """
        if track_id not in self.track_histories:
            self.track_histories[track_id] = deque(maxlen=25)

        history = self.track_histories[track_id]
        start_t = timestamp - duration

        # Deduplicate or extend if identical activity in same zone immediately precedes
        if len(history) > 0 and history[-1]["activity"] == activity and history[-1]["zone"] == zone:
            last = history[-1]
            last["end_time"] = timestamp
            last["duration"] = timestamp - last["start_time"]
            last["score"] = max(last["score"], score)
            if reasons:
                last["reasons"] = list(set(last["reasons"] + reasons))
        else:
            history.append({
                "activity": activity,
                "threat_level": threat_level,
                "zone": zone,
                "start_time": start_t,
                "end_time": timestamp,
                "duration": duration,
                "score": score,
                "reasons": reasons or [],
                "related_tracks": related_tracks or []
            })

        # Prune stages older than window_seconds
        cutoff = timestamp - self.window_seconds
        while len(history) > 0 and history[0]["end_time"] < cutoff:
            history.popleft()

        # Evaluate narrative patterns across the history
        narrative = self._evaluate_narrative_patterns(track_id, timestamp)
        if narrative:
            nid = narrative["narrative_id"]
            self.active_narratives[nid] = narrative
            self.track_active_narrative[track_id] = narrative
            for r_tid in narrative.get("related_track_ids", []):
                self.track_active_narrative[r_tid] = narrative

        return narrative

    # ========================================================
    # 2. Pattern Recognition State Machine
    # ========================================================

    def _evaluate_narrative_patterns(
        self,
        track_id: int,
        current_time: float
    ) -> Optional[Dict[str, Any]]:
        history = list(self.track_histories.get(track_id, []))
        if len(history) < 2:
            return None

        activities = [h["activity"] for h in history]
        zones = [h["zone"] for h in history]
        total_duration = history[-1]["end_time"] - history[0]["start_time"]

        # ----------------------------------------------------
        # Pattern 1: UNAUTHORIZED_ACCESS_AND_ESCAPE
        # Intrusion/Restricted Loitering -> Escape Sprint/Breach
        # ----------------------------------------------------
        entry_idx = -1
        for i, act in enumerate(activities):
            if act in ["INTRUSION", "RESTRICTED_LOITERING", "SUSPICIOUS_TAMPERING"]:
                entry_idx = i
                break

        if entry_idx >= 0:
            for j in range(entry_idx + 1, len(activities)):
                act_later = activities[j]
                if act_later in ["ESCAPE_ATTEMPT", "RUNNING", "TRIPWIRE_BREACH", "PERIMETER_BREACH"]:
                    first_stage = history[entry_idx]
                    escape_stage = history[j]
                    return self._build_narrative(
                        narrative_type=NarrativeType.UNAUTHORIZED_ACCESS_AND_ESCAPE,
                        title=f"Unauthorized Intrusion & Rapid Evasion Sequence",
                        primary_track_id=track_id,
                        confidence=0.92,
                        stages=history[entry_idx:j + 1],
                        summary=(
                            f"Track #{track_id} committed an unauthorized intrusion into {first_stage['zone']} "
                            f"({first_stage['duration']:.1f}s) and subsequently initiated rapid evasion "
                            f"({escape_stage['activity']}) towards {escape_stage['zone']}."
                        ),
                        reasons=[
                            f"Multi-stage progressive threat sequence detected ({total_duration:.1f}s elapsed)",
                            f"Initial unauthorized entry into '{first_stage['zone']}' followed by high-speed flight",
                            f"Target matched evasion signature: {first_stage['activity']} -> {escape_stage['activity']}"
                        ]
                    )

        # ----------------------------------------------------
        # Pattern 2: COVERT_CASING_AND_TAMPERING
        # Loitering/Sitting -> Crouching/Tampering
        # ----------------------------------------------------
        casing_idx = -1
        for i, act in enumerate(activities):
            if act in ["LOITERING", "PROLONGED_SITTING", "RESTRICTED_LOITERING"]:
                casing_idx = i
                break

        if casing_idx >= 0:
            for j in range(casing_idx + 1, len(activities)):
                act_later = activities[j]
                if act_later in ["CROUCHING", "SUSPICIOUS_TAMPERING"]:
                    casing_stage = history[casing_idx]
                    tamper_stage = history[j]
                    return self._build_narrative(
                        narrative_type=NarrativeType.COVERT_CASING_AND_TAMPERING,
                        title=f"Covert Casing & Suspicious Tampering Sequence",
                        primary_track_id=track_id,
                        confidence=0.88,
                        stages=history[casing_idx:j + 1],
                        summary=(
                            f"Track #{track_id} engaged in prolonged reconnaissance loitering "
                            f"({casing_stage['duration']:.1f}s) before dropping to crouch/tamper in {tamper_stage['zone']}."
                        ),
                        reasons=[
                            f"Surveillance casing signature identified across {total_duration:.1f}s",
                            f"Lingering presence in '{casing_stage['zone']}' preceded physical tampering posture"
                        ]
                    )

        # ----------------------------------------------------
        # Pattern 3: PURSUIT_AND_VIOLENT_ALTERCATION
        # Chase <-> Fight
        # ----------------------------------------------------
        has_chase = any(act == "CHASE_DETECTED" for act in activities)
        has_fight = any(act == "FIGHT_DETECTION" for act in activities)
        if has_chase and has_fight:
            related_ids = set([track_id])
            for h in history:
                related_ids.update(h.get("related_tracks", []))

            return self._build_narrative(
                narrative_type=NarrativeType.PURSUIT_AND_VIOLENT_ALTERCATION,
                title="Hostile Pursuit Escalated into Physical Altercation",
                primary_track_id=track_id,
                related_tracks=list(related_ids),
                confidence=0.96,
                stages=history,
                summary=(
                    f"Violent conflict sequence: High-speed pursuit directly escalated "
                    f"into close-quarters physical altercation involving Track #{track_id}."
                ),
                reasons=[
                    "Critical multi-individual confrontation detected",
                    "Target pair progressed from directional pursuit to erratic physical combat"
                ]
            )

        # ----------------------------------------------------
        # Pattern 4: MEDICAL_DISTRESS_COLLAPSE
        # Distress posture (Hands Raised / Crouching) -> Fall / Lying Down
        # ----------------------------------------------------
        distress_idx = -1
        for i, act in enumerate(activities):
            if act in ["HANDS_RAISED", "CROUCHING", "LOITERING"]:
                distress_idx = i
                break

        if distress_idx >= 0:
            for j in range(distress_idx + 1, len(activities)):
                act_later = activities[j]
                if act_later in ["FALL_DETECTED", "LYING_DOWN"]:
                    distress_stage = history[distress_idx]
                    fall_stage = history[j]
                    return self._build_narrative(
                        narrative_type=NarrativeType.MEDICAL_DISTRESS_COLLAPSE,
                        title="Acute Distress & Unresponsive Fall Sequence",
                        primary_track_id=track_id,
                        confidence=0.94,
                        stages=history[distress_idx:j + 1],
                        summary=(
                            f"Medical emergency: Track #{track_id} exhibited acute distress signs "
                            f"({distress_stage['activity']}) immediately followed by sudden ground collapse in {fall_stage['zone']}."
                        ),
                        reasons=[
                            "Critical health & safety alert",
                            f"Distress posturing preceded immediate fall in '{fall_stage['zone']}'"
                        ]
                    )

        # ----------------------------------------------------
        # Pattern 5: SUSPICIOUS_PACKAGE_ABANDONMENT
        # Dropped / Unattended Bag -> Target fleeing
        # ----------------------------------------------------
        has_bag = any(act == "UNATTENDED_OBJECT" for act in activities)
        has_flight = any(act in ["RUNNING", "ESCAPE_ATTEMPT", "TRIPWIRE_BREACH"] for act in activities)
        if has_bag and has_flight:
            return self._build_narrative(
                narrative_type=NarrativeType.SUSPICIOUS_PACKAGE_ABANDONMENT,
                title="Suspicious Baggage Abandonment & Target Departure",
                primary_track_id=track_id,
                confidence=0.95,
                stages=history,
                summary=(
                    f"High-threat baggage incident: Track #{track_id} abandoned an unattended item "
                    f"and rapidly exited the surveillance perimeter."
                ),
                reasons=[
                    "Explosive / Contraband protocol trigger",
                    "Target deliberately separated from luggage followed by rapid scene departure"
                ]
            )

        # ----------------------------------------------------
        # Pattern 6: PERIMETER_INFILTRATION
        # Tripwire Breach -> Interior Restricted Intrusion
        # ----------------------------------------------------
        trip_idx = -1
        for i, act in enumerate(activities):
            if act in ["TRIPWIRE_BREACH", "PERIMETER_BREACH"]:
                trip_idx = i
                break

        if trip_idx >= 0:
            for j in range(trip_idx + 1, len(activities)):
                act_later = activities[j]
                if act_later in ["INTRUSION", "RESTRICTED_LOITERING", "SUSPICIOUS_TAMPERING"]:
                    trip_stage = history[trip_idx]
                    inner_stage = history[j]
                    return self._build_narrative(
                        narrative_type=NarrativeType.PERIMETER_INFILTRATION,
                        title="Perimeter Breach & Deep Zone Infiltration",
                        primary_track_id=track_id,
                        confidence=0.93,
                        stages=history[trip_idx:j + 1],
                        summary=(
                            f"Perimeter breach: Track #{track_id} penetrated perimeter boundary "
                            f"and proceeded deep into restricted sector '{inner_stage['zone']}'."
                        ),
                        reasons=[
                            "Infiltration sequence confirmed",
                            f"Tripwire crossing directly followed by active intrusion in '{inner_stage['zone']}'"
                        ]
                    )

        # ----------------------------------------------------
        # Pattern 7: ARMED_ROBBERY_INCIDENT
        # Weapon / Robbery Threat <-> Hands Raised / Escape
        # ----------------------------------------------------
        has_armed = any(act in ("ARMED_THREAT", "ROBBERY_THREAT", "WEAPON_DETECTED") for act in activities)
        has_coercion_or_flight = any(
            act in ("HANDS_RAISED", "RUNNING", "ESCAPE_ATTEMPT", "ASSAULT_STRIKE") for act in activities
        )
        if has_armed and has_coercion_or_flight:
            return self._build_narrative(
                narrative_type=NarrativeType.ARMED_ROBBERY_INCIDENT,
                title="Armed Coercion / Robbery Sequence",
                primary_track_id=track_id,
                confidence=0.95,
                stages=history,
                summary=(
                    f"Critical armed threat: Track #{track_id} involved in armed/robbery threat "
                    f"combined with coercion or evasion activity."
                ),
                reasons=[
                    "High-severity armed/robbery crime sequence detected",
                    "Weapon or coercive threat paired with distress/evasion response"
                ]
            )

        # ----------------------------------------------------
        # Pattern 8: THEFT_AND_FLIGHT
        # Pickpocketing / Bag Snatching / Tampering -> Flight
        # ----------------------------------------------------
        theft_idx = -1
        for i, act in enumerate(activities):
            if act in ("PICKPOCKETING", "BAG_SNATCHING", "THEFT_ATTEMPT", "SUSPICIOUS_TAMPERING"):
                theft_idx = i
                break

        if theft_idx >= 0:
            for j in range(theft_idx + 1, len(activities)):
                if activities[j] in ("RUNNING", "ESCAPE_ATTEMPT", "RAPID_TRANSIT", "CHASE_DETECTED"):
                    return self._build_narrative(
                        narrative_type=NarrativeType.THEFT_AND_FLIGHT,
                        title="Theft / Snatching & Rapid Flee Sequence",
                        primary_track_id=track_id,
                        confidence=0.92,
                        stages=history[theft_idx:j + 1],
                        summary=(
                            f"Theft & flight: Track #{track_id} exhibited theft/tampering ({activities[theft_idx]}) "
                            f"followed by rapid departure ({activities[j]})."
                        ),
                        reasons=[
                            "Property crime signature followed by rapid scene exit",
                            f"Transitioned from {activities[theft_idx]} to {activities[j]}"
                        ]
                    )

        # ----------------------------------------------------
        # Pattern 9: VIOLENT_ASSAULT_ESCALATION
        # Aggressive Posture / Strike -> Fight / Victim Fall
        # ----------------------------------------------------
        assault_idx = -1
        for i, act in enumerate(activities):
            if act in ("AGGRESSIVE_POSTURE", "ASSAULT_STRIKE"):
                assault_idx = i
                break

        if assault_idx >= 0:
            for j in range(assault_idx + 1, len(activities)):
                if activities[j] in ("FIGHT_DETECTION", "FALL_DETECTED", "LYING_DOWN"):
                    return self._build_narrative(
                        narrative_type=NarrativeType.VIOLENT_ASSAULT_ESCALATION,
                        title="Aggressive Strike Escalated to Brawl / Collapse",
                        primary_track_id=track_id,
                        confidence=0.93,
                        stages=history[assault_idx:j + 1],
                        summary=(
                            f"Violent escalation: Track #{track_id} progressed from {activities[assault_idx]} "
                            f"to {activities[j]} in {history[j]['zone']}."
                        ),
                        reasons=[
                            "Escalating physical violence pattern detected",
                            f"Aggressive strike preceded {activities[j]}"
                        ]
                    )

        return None

    # ========================================================
    # 3. Narrative Builder Helper
    # ========================================================

    def _build_narrative(
        self,
        narrative_type: str,
        title: str,
        primary_track_id: int,
        confidence: float,
        stages: List[Dict[str, Any]],
        summary: str,
        reasons: List[str],
        related_tracks: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """Constructs an explainable, structured Security Narrative Package."""
        timeline = []
        for s in stages:
            timeline.append({
                "activity": s["activity"],
                "threat_level": s["threat_level"],
                "zone": s["zone"],
                "start_time": round(s["start_time"], 1),
                "end_time": round(s["end_time"], 1),
                "duration": round(s["duration"], 1),
                "score": s["score"]
            })

        total_dur = round(stages[-1]["end_time"] - stages[0]["start_time"], 1)
        nid = f"NAR_{narrative_type}_{primary_track_id}_{int(stages[-1]['end_time'])}"

        all_r_ids = set([primary_track_id])
        if related_tracks:
            all_r_ids.update(related_tracks)

        return {
            "narrative_id": nid,
            "narrative_type": narrative_type,
            "title": title,
            "severity": "HIGH RISK",
            "score": 5,
            "confidence": round(confidence, 2),
            "primary_track_id": primary_track_id,
            "related_track_ids": sorted(list(all_r_ids)),
            "total_duration": total_dur,
            "stages_count": len(stages),
            "timeline": timeline,
            "executive_summary": summary,
            "reasons": reasons
        }

    def get_narrative_for_track(self, track_id: int) -> Optional[Dict[str, Any]]:
        """Returns the most recent active narrative associated with a track ID."""
        return self.track_active_narrative.get(track_id)

    def get_all_active_narratives(self) -> List[Dict[str, Any]]:
        """Returns all recognized narratives in chronological order."""
        return list(self.active_narratives.values())
