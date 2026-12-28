from ultralytics import YOLO

import cv2

from src.activity_analyzer import ActivityAnalyzer
from src.threat_classifier import ThreatClassifier
from src.alert_manager import AlertManager
from src.incident_manager import IncidentManager
from src.event_bus import EventBus
from src.incident_decision import IncidentDecision
from src.temporal_event_manager import TemporalEventManager


# Load YOLO model
model = YOLO("yolov8n.pt")


# Initialize threat classifier
threat_classifier = ThreatClassifier()


# Initialize alert manager
alert_manager = AlertManager(
    evidence_dir="evidence",
    cooldown_seconds=10,
    camera_id="CAM_01"
)


# Initialize incident manager
incident_manager = IncidentManager()


# Initialize Redis event bus
event_bus = EventBus()


# Initialize incident decision
incident_decision = IncidentDecision()


# Initialize temporal event manager
event_manager = TemporalEventManager(
    minimum_event_duration=1.0,
    max_missing_time=2.0
)


# Initialize activity analyzer
activity_analyzer = ActivityAnalyzer(
    movement_threshold=12,
    loitering_time=10,
    walking_threshold=50,
    running_threshold=320,
    min_running_frames=4,
    speed_window=8,
    crowd_min_people=3,
    crowd_distance=150
)


# Store currently active security events
active_security_events = {}


# Open webcam
cap = cv2.VideoCapture(0)


if not cap.isOpened():

    print("ERROR: Could not open camera")

    exit()


while True:

    ret, frame = cap.read()

    if not ret:

        print("ERROR: Could not read frame")

        break


    # Run YOLO tracking
    results = model.track(
        frame,
        persist=True,
        tracker="bytetrack.yaml",
        classes=[0],
        verbose=False
    )


    result = results[0]

    annotated_frame = frame.copy()


    # Store tracked positions
    current_positions = {}

    person_data = []


    # Extract tracked people
    if result.boxes.id is not None:

        boxes = (
            result.boxes
            .xyxy
            .cpu()
            .numpy()
        )


        track_ids = (
            result.boxes.id
            .int()
            .cpu()
            .tolist()
        )


        confidences = (
            result.boxes.conf
            .cpu()
            .numpy()
        )


        for box, track_id, confidence in zip(
            boxes,
            track_ids,
            confidences
        ):

            x1, y1, x2, y2 = map(
                int,
                box
            )


            # Calculate center point
            center_x = int(
                (x1 + x2) / 2
            )


            center_y = int(
                (y1 + y2) / 2
            )


            current_position = (
                center_x,
                center_y
            )


            current_positions[
                track_id
            ] = current_position


            # Analyze activity
            activity = activity_analyzer.analyze(
                track_id,
                current_position,
                box=(x1, y1, x2, y2)
            )


            person_data.append({
                "box": (
                    x1,
                    y1,
                    x2,
                    y2
                ),
                "track_id": track_id,
                "confidence": float(confidence),
                "activity": activity
            })


    # Detect crowd
    crowd_detected = (
        activity_analyzer.detect_crowd(
            current_positions
        )
    )


    # Remove events for tracks that are no longer visible
    missing_tracks = (
        set(active_security_events.keys())
        - set(current_positions.keys())
    )


    for track_id in missing_tracks:

        del active_security_events[track_id]
        activity_analyzer.remove_track(track_id)


    for person in person_data:

        x1, y1, x2, y2 = person["box"]

        track_id = person["track_id"]

        confidence = person["confidence"]

        activity = person["activity"]

        status = activity["status"]

        stationary_duration = (
            activity["stationary_duration"]
        )

        average_speed = (
            activity["average_speed"]
        )


        # Classify threat
        threat = threat_classifier.classify(
            status,
            crowd_detected
        )


        threat_level = threat["threat_level"]

        threat_score = threat["score"]


        # Decide whether this is an incident
        decision = incident_decision.evaluate({
            "threat_level": threat_level
        })


        # Create a unique key for the current activity state
        current_event_key = (
            status,
            threat_level
        )


        previous_event_key = (
            active_security_events.get(track_id)
        )


        # Detect whether this is a new security event
        new_security_event = (
            decision["is_incident"]
            and previous_event_key != current_event_key
        )


        if new_security_event:

            # Store suspicious incident and send realtime event
            if threat_level == "SUSPICIOUS":

                incident = incident_manager.add_security_incident(
                    track_id=track_id,
                    activity=status,
                    threat_level=threat_level,
                    confidence=confidence,
                    score=threat_score,
                    camera_id="CAM_01"
                )


                print(
                    f"[INCIDENT CREATED] "
                    f"Track: {track_id} | "
                    f"Activity: {status} | "
                    f"Threat: {threat_level}"
                )


                # Send suspicious incident to Redis
                event_bus.publish_alert(
                    incident
                )


                active_security_events[
                    track_id
                ] = current_event_key


            # Create alert for high-risk incident
            elif threat_level == "HIGH RISK":

                alert = alert_manager.generate_alert(
                    activity=status,
                    threat_level=threat_level,
                    track_id=track_id,
                    confidence=confidence,
                    frame=annotated_frame,
                    score=threat_score
                )


                if alert:

                    incident = incident_manager.add_incident(
                        alert
                    )


                    print(
                        f"[ALERT CREATED] "
                        f"{alert['alert_id']} | "
                        f"Threat: {alert['threat_level']} | "
                        f"Activity: {alert['activity']} | "
                        f"Evidence: {alert['evidence_path']}"
                    )


                    print(
                        f"[INCIDENT STORED] "
                        f"{incident['alert_id']} | "
                        f"Status: {incident['status']}"
                    )


                    # Send high-risk incident to Redis
                    event_bus.publish_alert(
                        incident
                    )


                    active_security_events[
                        track_id
                    ] = current_event_key


        # Keep the current security event active
        elif decision["is_incident"]:

            active_security_events[
                track_id
            ] = current_event_key


        # Clear security event when activity becomes normal
        else:

            active_security_events.pop(
                track_id,
                None
            )


        # Update temporal event manager
        event_manager.update(
            track_id=track_id,
            activity=status,
            threat_level=threat_level,
            confidence=confidence
        )


        # Choose box color
        if threat_level == "HIGH RISK":

            box_color = (
                0,
                0,
                255
            )


        elif threat_level == "SUSPICIOUS":

            box_color = (
                0,
                165,
                255
            )


        else:

            box_color = (
                0,
                255,
                0
            )


        # Draw bounding box
        cv2.rectangle(
            annotated_frame,
            (x1, y1),
            (x2, y2),
            box_color,
            2
        )


        # Calculate center point
        center_x = int(
            (x1 + x2) / 2
        )


        center_y = int(
            (y1 + y2) / 2
        )


        cv2.circle(
            annotated_frame,
            (center_x, center_y),
            5,
            box_color,
            -1
        )


        # Display ID, activity, duration and person confidence
        stat_dur = activity.get("stationary_duration", 0.0)
        dur_str = f" {stat_dur:.1f}s |" if (status in ["LOITERING", "SITTING"] or stat_dur >= 3.0) else " |"
        label_text = f"ID {track_id} | [{status}]{dur_str} {int(confidence * 100)}%"
        cv2.putText(
            annotated_frame,
            label_text,
            (
                x1,
                max(y1 - 35, 25)
            ),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            box_color,
            2
        )


        # Display threat level
        cv2.putText(
            annotated_frame,
            f"Threat: {threat_level}",
            (
                x1,
                max(y1 - 10, 25)
            ),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            box_color,
            2
        )


        # Display confidence
        cv2.putText(
            annotated_frame,
            f"Confidence: {confidence:.2f}",
            (x1, y2 + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            box_color,
            1
        )


        # Display average speed
        cv2.putText(
            annotated_frame,
            f"Avg Speed: {average_speed:.1f} px/s",
            (x1, y2 + 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            box_color,
            1
        )


        # Display stationary duration
        if stationary_duration > 0:

            cv2.putText(
                annotated_frame,
                f"Still: {stationary_duration:.1f}s",
                (x1, y2 + 60),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                box_color,
                1
            )


        # Print suspicious activity
        if threat_level == "SUSPICIOUS":

            print(
                f"[WARNING] "
                f"Person ID: {track_id} | "
                f"Activity: {status} | "
                f"Threat: {threat_level}"
            )


        # Print high-risk activity
        elif threat_level == "HIGH RISK":

            print(
                f"[HIGH RISK] "
                f"Person ID: {track_id} | "
                f"Activity: {status} | "
                f"Threat: {threat_level} | "
                f"Score: {threat_score}"
            )


    # Display crowd warning
    if crowd_detected:

        cv2.rectangle(
            annotated_frame,
            (0, 55),
            (
                annotated_frame.shape[1],
                105
            ),
            (128, 0, 128),
            -1
        )


        cv2.putText(
            annotated_frame,
            "CROWD FORMATION DETECTED",
            (20, 90),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (255, 255, 255),
            2
        )


    # Draw AEGIS header
    cv2.rectangle(
        annotated_frame,
        (0, 0),
        (
            annotated_frame.shape[1],
            55
        ),
        (20, 20, 20),
        -1
    )


    cv2.putText(
        annotated_frame,
        "AEGIS | INTELLIGENT SURVEILLANCE",
        (20, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        2
    )


    # Display system status
    cv2.putText(
        annotated_frame,
        "SYSTEM: ACTIVE",
        (
            annotated_frame.shape[1] - 220,
            35
        ),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (0, 255, 0),
        2
    )


    # Show video
    cv2.imshow(
        "AEGIS - Threat Detection",
        annotated_frame
    )


    # Press Q to exit
    if cv2.waitKey(1) & 0xFF == ord("q"):

        break


# Release resources
cap.release()

cv2.destroyAllWindows()