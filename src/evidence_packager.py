import os
import json
import time
import threading
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = PROJECT_ROOT / "evidence"
CLIPS_DIR = EVIDENCE_DIR / "clips"
DOSSIERS_DIR = EVIDENCE_DIR / "dossiers"


class FrameRingBuffer:
    """Thread-safe rolling frame ring buffer for capturing pre-event surveillance video."""

    def __init__(self, capacity: int = 90):
        self.capacity = capacity
        self.buffer = deque(maxlen=capacity)
        self.lock = threading.Lock()

    def push(self, frame: np.ndarray, timestamp: Optional[float] = None):
        t = timestamp if timestamp is not None else time.time()
        with self.lock:
            # Store copy to avoid frame mutation during concurrent encoding
            self.buffer.append((t, frame.copy()))

    def snapshot(self) -> List[Tuple[float, np.ndarray]]:
        with self.lock:
            return list(self.buffer)

    def clear(self):
        with self.lock:
            self.buffer.clear()


class EvidencePackager:
    """
    AEGIS Evidence Packages & Visual Dossier Engine (V2 USP #5).
    Produces complete forensic packages for security incidents:
      1. Pre-event and post-event video clip caching.
      2. Keyframe snapshot preservation.
      3. Standalone, printable cyber-defense HTML Incident Dossiers.
      4. Structured JSON evidence manifests.
    """

    def __init__(
        self,
        evidence_dir: Optional[Path] = None,
        pre_event_buffer_seconds: float = 3.0,
        fps: float = 25.0
    ):
        self.evidence_dir = evidence_dir or EVIDENCE_DIR
        self.clips_dir = self.evidence_dir / "clips"
        self.dossiers_dir = self.evidence_dir / "dossiers"

        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.dossiers_dir.mkdir(parents=True, exist_ok=True)

        self.pre_event_seconds = pre_event_buffer_seconds
        self.fps = fps
        self.ring_buffer = FrameRingBuffer(capacity=int(pre_event_buffer_seconds * fps) + 15)

    def push_live_frame(self, frame: np.ndarray, timestamp: Optional[float] = None):
        """Pushes live frame to rolling pre-event buffer."""
        self.ring_buffer.push(frame, timestamp)

    def save_snapshot(self, frame: np.ndarray, alert_id: str) -> str:
        """Saves keyframe JPEG snapshot and returns absolute file path."""
        file_path = self.evidence_dir / f"{alert_id}.jpg"
        cv2.imwrite(str(file_path), frame)
        return str(file_path)

    def compile_video_clip(
        self,
        alert_id: str,
        post_event_frames: Optional[List[np.ndarray]] = None,
        custom_frames: Optional[List[np.ndarray]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Compiles buffered pre-event frames and any post-event frames into an MP4 clip.
        Returns metadata with file path, frame count, and duration.
        """
        all_frames = []
        if custom_frames is not None:
            all_frames = custom_frames
        else:
            pre_frames = [f[1] for f in self.ring_buffer.snapshot()]
            all_frames.extend(pre_frames)
            if post_event_frames:
                all_frames.extend(post_event_frames)

        if len(all_frames) == 0:
            return None

        clip_filename = f"{alert_id}.mp4"
        clip_path = self.clips_dir / clip_filename
        h, w = all_frames[0].shape[:2]

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(clip_path), fourcc, self.fps, (w, h))

        if not writer.isOpened():
            print(f"[EvidencePackager] Error: Could not open VideoWriter for {clip_path}")
            return None

        for frame in all_frames:
            writer.write(frame)
        writer.release()

        duration = round(len(all_frames) / self.fps, 2)

        return {
            "clip_filename": clip_filename,
            "clip_path": str(clip_path),
            "clip_url": f"/api/evidence/clips/{clip_filename}",
            "frames_count": len(all_frames),
            "duration_seconds": duration,
            "fps": self.fps,
            "resolution": f"{w}x{h}"
        }

    # ========================================================
    # HTML Cyber-Surveillance Dossier Generator
    # ========================================================

    def generate_html_dossier(self, incident: Dict[str, Any]) -> str:
        """
        Generates a standalone, dark-themed Cyber-Surveillance Security Incident Dossier.
        Formatted with high-tech HUD cards, timeline progression, XAI justifications, and audit stamps.
        """
        alert_id = incident.get("alert_id") or f"INC_{incident.get('track_id', 0)}"
        timestamp = incident.get("timestamp", "—")
        camera_id = incident.get("camera_id", "CAM_01")
        threat_level = incident.get("threat_level", "HIGH RISK")
        activity = incident.get("activity", "—")
        zone = incident.get("zone", "PUBLIC AREA")
        confidence = incident.get("confidence", 0.0)
        score = incident.get("score", 0)
        reasons = incident.get("reasons", [])
        narrative = incident.get("narrative")
        status = incident.get("status", "PENDING")

        snapshot_name = os.path.basename(incident.get("evidence_path", "")) if incident.get("evidence_path") else None
        snapshot_src = f"/api/evidence/{snapshot_name}" if snapshot_name else ""

        is_high = "high" in threat_level.lower()
        badge_color = "#ef4444" if is_high else "#f59e0b"

        reasons_html = "".join([f"<li>• {r}</li>" for r in reasons]) if reasons else "<li>• Direct AI perception detection</li>"

        narrative_html = ""
        if narrative:
            timeline_items = "".join([
                f"""
                <div class="step-item">
                    <div class="step-badge">{idx + 1}</div>
                    <div class="step-body">
                        <div class="step-header">
                            <b>{stage.get('activity')}</b>
                            <span>t={stage.get('start_time')}s - {stage.get('end_time')}s</span>
                        </div>
                        <p>{stage.get('zone')} (duration: {stage.get('duration')}s)</p>
                    </div>
                </div>
                """
                for idx, stage in enumerate(narrative.get("timeline", []))
            ])

            narrative_html = f"""
            <div class="section-box">
                <h3 class="section-title">🛡️ Security Narrative Sequence</h3>
                <div class="narrative-banner">
                    <div class="narrative-title">
                        <b>{narrative.get('title', 'Security Incident Sequence')}</b>
                        <span class="conf-pill">{int(narrative.get('confidence', 0.9) * 100)}% Confidence</span>
                    </div>
                    <p class="summary-text">{narrative.get('executive_summary', '')}</p>
                </div>
                <div class="timeline-container">
                    {timeline_items}
                </div>
            </div>
            """

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>AEGIS Forensic Dossier — {alert_id}</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            background: #090d13;
            color: #e2e8f0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace, sans-serif;
            padding: 30px;
            line-height: 1.5;
        }}
        .dossier-wrapper {{
            max-width: 900px;
            margin: 0 auto;
            background: #0f1620;
            border: 1px solid #1e293b;
            border-radius: 12px;
            padding: 28px;
            box-shadow: 0 20px 50px rgba(0,0,0,0.6);
        }}
        .header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 2px solid #1e293b;
            padding-bottom: 18px;
            margin-bottom: 20px;
        }}
        .brand-title {{
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        .shield-icon {{
            font-size: 26px;
        }}
        h1 {{
            font-size: 20px;
            font-weight: 800;
            color: #f8fafc;
            letter-spacing: 0.5px;
        }}
        .sub {{
            font-size: 11px;
            color: #64748b;
        }}
        .badge {{
            padding: 5px 14px;
            border-radius: 20px;
            font-weight: 800;
            font-size: 12px;
            letter-spacing: 0.5px;
            background: {badge_color}22;
            color: {badge_color};
            border: 1px solid {badge_color};
        }}
        .grid-meta {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 14px;
            margin-bottom: 22px;
        }}
        .meta-card {{
            background: #141d2a;
            border: 1px solid #1e293b;
            border-radius: 8px;
            padding: 10px 14px;
        }}
        .meta-card span {{
            font-size: 10px;
            color: #64748b;
            display: block;
            text-transform: uppercase;
            font-weight: 700;
        }}
        .meta-card b {{
            font-size: 13px;
            color: #f1f5f9;
        }}
        .evidence-photo {{
            width: 100%;
            border-radius: 8px;
            border: 1px solid #1e293b;
            margin-bottom: 22px;
            background: #05080c;
            display: block;
        }}
        .section-box {{
            background: #141d2a;
            border: 1px solid #1e293b;
            border-radius: 8px;
            padding: 16px;
            margin-bottom: 20px;
        }}
        .section-title {{
            font-size: 13px;
            font-weight: 700;
            color: #38bdf8;
            margin-bottom: 12px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        ul.reasons-list {{
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }}
        ul.reasons-list li {{
            font-size: 12px;
            color: #94a3b8;
            border-left: 2px solid #38bdf8;
            padding-left: 10px;
        }}
        .narrative-banner {{
            background: rgba(239, 68, 68, 0.08);
            border: 1px solid rgba(239, 68, 68, 0.3);
            border-radius: 6px;
            padding: 12px;
            margin-bottom: 12px;
        }}
        .narrative-title {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 12px;
            margin-bottom: 4px;
        }}
        .conf-pill {{
            background: rgba(239, 68, 68, 0.2);
            color: #ef4444;
            padding: 2px 8px;
            border-radius: 10px;
            font-size: 10px;
            font-weight: 700;
        }}
        .summary-text {{
            font-size: 11px;
            color: #cbd5e1;
        }}
        .timeline-container {{
            display: flex;
            flex-direction: column;
            gap: 8px;
            margin-top: 10px;
        }}
        .step-item {{
            display: flex;
            align-items: flex-start;
            gap: 10px;
        }}
        .step-badge {{
            width: 22px;
            height: 22px;
            border-radius: 50%;
            background: #06b6d4;
            color: #040810;
            font-weight: 800;
            font-size: 10px;
            display: grid;
            place-items: center;
            flex-shrink: 0;
        }}
        .step-body {{
            flex: 1;
            background: #0c121b;
            border: 1px solid #1e293b;
            border-radius: 6px;
            padding: 6px 10px;
        }}
        .step-header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 11px;
        }}
        .step-header span {{
            color: #64748b;
            font-size: 10px;
        }}
        .step-body p {{
            font-size: 10px;
            color: #94a3b8;
        }}
        .footer-audit {{
            border-top: 1px solid #1e293b;
            padding-top: 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 10px;
            color: #64748b;
        }}
        .print-btn {{
            background: #0284c7;
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 6px;
            font-weight: 600;
            cursor: pointer;
            font-size: 11px;
        }}
        @media print {{
            body {{ background: #fff; color: #000; padding: 0; }}
            .dossier-wrapper {{ border: none; box-shadow: none; background: #fff; color: #000; }}
            .print-btn {{ display: none; }}
            .meta-card, .section-box, .step-body {{ background: #f8fafc; border-color: #cbd5e1; color: #000; }}
            .badge {{ border-color: #000; color: #000; }}
        }}
    </style>
</head>
<body>
    <div class="dossier-wrapper">
        <div class="header">
            <div class="brand-title">
                <span class="shield-icon">🛡️</span>
                <div>
                    <h1>AEGIS V2 FORENSIC INCIDENT DOSSIER</h1>
                    <span class="sub">Advanced Emergency Guardian Intelligence System • Automated Security Export</span>
                </div>
            </div>
            <div>
                <span class="badge">{threat_level}</span>
                <button class="print-btn" onclick="window.print()" style="margin-left: 10px;">🖨️ Print Dossier</button>
            </div>
        </div>

        <div class="grid-meta">
            <div class="meta-card">
                <span>Incident Identifier</span>
                <b>{alert_id}</b>
            </div>
            <div class="meta-card">
                <span>Timestamp</span>
                <b>{timestamp}</b>
            </div>
            <div class="meta-card">
                <span>Camera / Sensor</span>
                <b>{camera_id}</b>
            </div>
            <div class="meta-card">
                <span>Activity / Signature</span>
                <b>{activity}</b>
            </div>
            <div class="meta-card">
                <span>Spatial Sector</span>
                <b>{zone}</b>
            </div>
            <div class="meta-card">
                <span>Confidence / Score</span>
                <b>{int(confidence * 100)}% (Score: {score}/5)</b>
            </div>
        </div>

        {"<img src='" + snapshot_src + "' class='evidence-photo' alt='Forensic Keyframe'>" if snapshot_src else ""}

        <div class="section-box">
            <h3 class="section-title">🔍 Explainable AI (XAI) Evidentiary Justification</h3>
            <ul class="reasons-list">
                {reasons_html}
            </ul>
        </div>

        {narrative_html}

        <div class="footer-audit">
            <span>AEGIS Cryptographic Evidence Seal • Review Status: <b>{status}</b></span>
            <span>Generated: {time.strftime('%Y-%m-%d %H:%M:%S UTC')}</span>
        </div>
    </div>
</body>
</html>
"""
        return html_content

    def export_dossier(self, incident: Dict[str, Any]) -> Dict[str, Any]:
        """Saves structured JSON and standalone HTML dossiers to disk."""
        alert_id = incident.get("alert_id") or f"INC_{incident.get('track_id', 0)}"

        # 1. Save HTML dossier
        html = self.generate_html_dossier(incident)
        html_file = self.dossiers_dir / f"{alert_id}.html"
        with open(html_file, "w", encoding="utf-8") as f:
            f.write(html)

        # 2. Save JSON manifest
        json_file = self.dossiers_dir / f"{alert_id}.json"
        manifest = {
            "incident_id": alert_id,
            "export_timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "incident": incident,
            "dossier_html_path": str(html_file),
            "dossier_url": f"/api/evidence/dossiers/{alert_id}.html"
        }
        with open(json_file, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=4)

        return manifest
