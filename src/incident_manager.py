import json
import os
from datetime import datetime


class IncidentManager:

    def __init__(
        self,
        data_file="data/incidents.json"
    ):

        self.data_file = data_file

        # Create data directory
        os.makedirs(
            os.path.dirname(self.data_file),
            exist_ok=True
        )

        # Create JSON file if it doesn't exist
        if not os.path.exists(self.data_file):

            with open(
                self.data_file,
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    [],
                    file,
                    indent=4
                )

    def _load_incidents(self):

        try:

            with open(
                self.data_file,
                "r",
                encoding="utf-8"
            ) as file:

                return json.load(file)

        except (
            json.JSONDecodeError,
            FileNotFoundError
        ):

            return []

    def _save_incidents(
        self,
        incidents
    ):

        with open(
            self.data_file,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                incidents,
                file,
                indent=4
            )

    def add_incident(
        self,
        alert
    ):

        incidents = self._load_incidents()

        incident = {
            "alert_id": alert["alert_id"],
            "timestamp": alert["timestamp"],
            "camera_id": alert["camera_id"],
            "track_id": int(alert["track_id"]),
            "activity": alert["activity"],
            "threat_level": alert["threat_level"],
            "confidence": float(alert["confidence"]),
            "score": int(alert["score"]),
            "zone": alert.get("zone", "PUBLIC AREA"),
            "reasons": alert.get("reasons", []),
            "narrative": alert.get("narrative"),
            "evidence_path": alert["evidence_path"],
            "status": "PENDING"
        }

        incidents.append(incident)

        self._save_incidents(
            incidents
        )

        return incident

    def add_security_incident(
        self,
        track_id,
        activity,
        threat_level,
        confidence,
        score,
        camera_id="CAM_01",
        zone="PUBLIC AREA",
        reasons=None,
        narrative=None
    ):

        incidents = self._load_incidents()

        timestamp = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        incident = {
            "alert_id": None,
            "timestamp": timestamp,
            "camera_id": camera_id,
            "track_id": int(track_id),
            "activity": activity,
            "threat_level": threat_level,
            "confidence": float(confidence),
            "score": int(score),
            "zone": zone,
            "reasons": reasons or [],
            "narrative": narrative,
            "evidence_path": None,
            "status": "PENDING"
        }

        incidents.append(incident)

        self._save_incidents(
            incidents
        )

        return incident

    def get_all_incidents(self):

        return self._load_incidents()

    def get_incident(
        self,
        alert_id
    ):

        incidents = self._load_incidents()

        for incident in incidents:

            if incident["alert_id"] == alert_id:

                return incident

        return None

    def update_status(
        self,
        alert_id,
        new_status
    ):

        incidents = self._load_incidents()

        for incident in incidents:

            if incident["alert_id"] == alert_id:

                incident["status"] = new_status
                self._save_incidents(incidents)
                return incident
        return None

    def clear_all_incidents(self):
        self._save_incidents([])
        return True