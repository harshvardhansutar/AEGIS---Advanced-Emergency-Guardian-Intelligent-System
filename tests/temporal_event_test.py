from src.temporal_event_manager import (
    TemporalEventManager
)

import time


manager = TemporalEventManager(
    minimum_event_duration=0.5
)


print("Starting temporal event test...")


# Person starts running

manager.update(
    track_id=1,
    activity="RUNNING",
    threat_level="SUSPICIOUS",
    confidence=0.90
)


time.sleep(1)


# Person continues running

manager.update(
    track_id=1,
    activity="RUNNING",
    threat_level="SUSPICIOUS",
    confidence=0.94
)


time.sleep(1)


# Person stops running

event = manager.update(
    track_id=1,
    activity="NORMAL",
    threat_level="NORMAL",
    confidence=0.92
)


print()
print(
    "========== COMPLETED EVENT =========="
)

print(event)

print(
    "====================================="
)