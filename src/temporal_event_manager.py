import time


class TemporalEventManager:

    def __init__(
        self,
        minimum_event_duration=1.0,
        max_missing_time=2.0
    ):

        self.minimum_event_duration = minimum_event_duration
        self.max_missing_time = max_missing_time

        self.active_events = {}
        self.completed_events = []

    def update(
        self,
        track_id,
        activity,
        threat_level,
        confidence,
        current_time=None,
        score=0
    ):

        if current_time is None:
            current_time = time.time()

        if track_id not in self.active_events:

            self.active_events[track_id] = {
                "track_id": track_id,
                "activity": activity,
                "threat_level": threat_level,
                "start_time": current_time,
                "last_seen": current_time,
                "max_confidence": float(confidence),
                "score": score
            }

            return None

        event = self.active_events[track_id]

        event["last_seen"] = current_time

        event["max_confidence"] = max(
            event["max_confidence"],
            float(confidence)
        )
        event["score"] = max(event["score"], score)

        if activity != event["activity"]:

            completed_event = self._close_event(
                track_id
            )

            self.active_events[track_id] = {
                "track_id": track_id,
                "activity": activity,
                "threat_level": threat_level,
                "start_time": current_time,
                "last_seen": current_time,
                "max_confidence": float(confidence),
                "score": score
            }

            return completed_event

        if threat_level == "HIGH RISK":

            event["threat_level"] = "HIGH RISK"

        return None

    def _close_event(self, track_id):

        if track_id not in self.active_events:
            return None

        event = self.active_events.pop(track_id)

        duration = (
            event["last_seen"]
            - event["start_time"]
        )

        if duration < self.minimum_event_duration:
            return None

        completed_event = {
            "track_id": event["track_id"],
            "activity": event["activity"],
            "threat_level": event["threat_level"],
            "start_time": event["start_time"],
            "end_time": event["last_seen"],
            "duration": duration,
            "max_confidence": event["max_confidence"],
            "score": event["score"]
        }

        self.completed_events.append(
            completed_event
        )

        return completed_event

    def close_missing_tracks(
        self,
        current_track_ids,
        current_time=None
    ):

        if current_time is None:
            current_time = time.time()

        closed_events = []

        for track_id in list(
            self.active_events.keys()
        ):

            if track_id in current_track_ids:
                continue

            event = self.active_events[track_id]

            missing_time = (
                current_time
                - event["last_seen"]
            )

            if missing_time >= self.max_missing_time:

                completed_event = self._close_event(
                    track_id
                )

                if completed_event:
                    closed_events.append(
                        completed_event
                    )

        return closed_events

    def get_completed_events(self):

        return list(
            self.completed_events
        )
