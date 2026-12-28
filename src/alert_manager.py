import os
import time
import cv2

from datetime import datetime


class AlertManager:

    def __init__(
        self,
        evidence_dir="evidence",
        cooldown_seconds=10,
        camera_id="CAM_01"
    ):

        self.evidence_dir = evidence_dir
        self.cooldown_seconds = cooldown_seconds
        self.camera_id = camera_id

        # Create evidence directory
        os.makedirs(
            self.evidence_dir,
            exist_ok=True
        )

        # Stores the last alert time
        self.last_alert_times = {}

    def generate_alert(
        self,
        activity,
        threat_level,
        track_id,
        confidence,
        frame,
        score=0,
        zone="PUBLIC AREA",
        reasons=None,
        narrative=None
    ):

        # Don't create alerts for normal activity
        if threat_level == "NORMAL":
            return None

        current_time = time.time()

        # Unique key for this person + activity
        alert_key = (
            track_id,
            activity,
            threat_level
        )

        # Check cooldown
        if alert_key in self.last_alert_times:

            elapsed_time = (
                current_time
                - self.last_alert_times[alert_key]
            )

            if elapsed_time < self.cooldown_seconds:

                return None

        # Update last alert time
        self.last_alert_times[alert_key] = current_time

        # Generate timestamp
        timestamp = datetime.now()

        timestamp_string = timestamp.strftime(
            "%Y%m%d_%H%M%S"
        )

        readable_timestamp = timestamp.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        # Generate Alert ID
        alert_id = (
            f"ALT_"
            f"{timestamp_string}_"
            f"{track_id}"
        )

        # Evidence file path
        evidence_filename = (
            f"{alert_id}.jpg"
        )

        evidence_path = os.path.join(
            self.evidence_dir,
            evidence_filename
        )

        # Save evidence frame
        success = cv2.imwrite(
            evidence_path,
            frame
        )

        if not success:

            print(
                "[ERROR] Failed to save evidence frame"
            )

            return None

        # Create alert information
        alert = {

            "alert_id": alert_id,

            "timestamp": readable_timestamp,

            "camera_id": self.camera_id,

            "track_id": track_id,

            "activity": activity,

            "threat_level": threat_level,

            "confidence": float(confidence),

            "score": score,

            "zone": zone,

            "reasons": reasons or [],

            "narrative": narrative,

            "evidence_path": evidence_path
        }

        return alert