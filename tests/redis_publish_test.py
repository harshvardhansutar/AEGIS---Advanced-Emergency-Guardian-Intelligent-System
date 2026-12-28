from src.event_bus import EventBus


event_bus = EventBus()

test_alert = {

    "alert_id": "TEST_001",

    "timestamp": "2026-10-06 16:30:00",

    "camera_id": "CAM_01",

    "track_id": 5,

    "activity": "RUNNING",

    "threat_level": "HIGH RISK",

    "confidence": 0.94,

    "score": 4,

    "evidence_path": "evidence/TEST_001.jpg"
}


event_bus.publish_alert(
    test_alert
)