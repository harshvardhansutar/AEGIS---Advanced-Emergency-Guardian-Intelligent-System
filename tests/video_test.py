from src.video_processor import VideoProcessor


VIDEO_PATH = "test_video.mp4"


processor = VideoProcessor()

print(
    "Starting video analysis..."
)

results = processor.process_video(
    VIDEO_PATH
)

print()
print(
    "========== AEGIS VIDEO ANALYSIS =========="
)

print(
    "Total Frames:",
    results["total_frames"]
)

print(
    "FPS:",
    results["fps"]
)

print(
    "Frames Processed:",
    results["frames_processed"]
)

print(
    "Unique People:",
    results["unique_people"]
)

print(
    "Suspicious Events:",
    results["suspicious_events"]
)

print(
    "High Risk Events:",
    results["high_risk_events"]
)

print(
    "Loitering Events:",
    results["loitering_events"]
)

print(
    "Running Events:",
    results["running_events"]
)

print(
    "Walking Events:",
    results["walking_events"]
)

print(
    "Crowd Events:",
    results["crowd_events"]
)

print(
    "==========================================="
)
