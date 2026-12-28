import json
from pathlib import Path
from typing import Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = PROJECT_ROOT / "data" / "settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "model_weights": "yolov8n-pose.pt",
    "object_model_weights": "yolov8n.pt",
    "custom_model_weights": "models/aegis_custom.pt",
    "person_confidence": 0.28,
    "object_confidence": 0.16,
    "nms_threshold": 0.50,
    "frame_skip": 0,
    "loitering_time": 10.0,
    "unattended_bag_time": 5.0,
    "sound_alerts": False,
    "retention_days": 30,
    "webhook_url": "",
}


class SettingsManager:
    """Persists and serves runtime detection and alert configuration."""

    def __init__(self, data_file: Path = SETTINGS_FILE):
        self.data_file = data_file

    def load(self) -> Dict[str, Any]:
        cfg = dict(DEFAULT_SETTINGS)
        if self.data_file.exists():
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    cfg.update(saved)
            except Exception:
                pass
        return cfg

    def save(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.load()
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS and v is not None:
                cfg[k] = v
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        return cfg
