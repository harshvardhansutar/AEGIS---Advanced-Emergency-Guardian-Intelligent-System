import math
from pathlib import Path
from typing import Dict, List, Any, Optional
from ultralytics import YOLO

from src.zone_manager import ZoneManager, ZoneType


# COCO Class IDs relevant to security & crime detection
SECURITY_OBJECT_CLASSES: Dict[int, str] = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
    24: "backpack",
    26: "handbag",
    28: "suitcase",
    34: "baseball bat",
    39: "bottle",
    43: "knife",
    67: "cell phone",
    76: "scissors",
}

WEAPON_NAMES = {
    "knife", "scissors", "baseball bat", "gun", "pistol", "rifle",
    "handgun", "firearm", "weapon", "blade", "machete", "weapon_gun", "weapon_knife"
}
LUGGAGE_NAMES = {
    "backpack", "handbag", "suitcase", "bag", "luggage", "duffel", "package", "box"
}
VEHICLE_NAMES = {"bicycle", "car", "motorcycle", "bus", "truck"}
FIRE_NAMES = {"fire", "flame"}
SMOKE_NAMES = {"smoke"}


class SecurityObjectDetector:
    """
    Secondary object detection pipeline combining:
      1. Base COCO detector (yolov8n.pt) for luggage, weapons, and vehicles.
      2. Optional custom Colab-trained model (e.g., models/aegis_custom.pt) for
         specialized CCTV classes: gun/pistol, knife, fire, smoke, bag/package.

    Maintains persistent spatial IDs across brief missed-detection cycles (_object_memory)
    so luggage abandonment timers never reset on single-frame confidence dips.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        custom_model_path: Optional[str] = None,
        detect_interval: int = 3,
        conf_threshold: float = 0.16,
        weapon_conf_threshold: float = 0.40,
        vehicle_conf_threshold: float = 0.28,
        imgsz: int = 960,
        missing_ttl_cycles: int = 4
    ):
        project_root = Path(__file__).resolve().parent.parent
        if model_path is None:
            candidate = project_root / "yolov8n.pt"
            model_path = str(candidate) if candidate.exists() else "yolov8n.pt"

        if custom_model_path is None:
            custom_cand = project_root / "models" / "aegis_custom.pt"
            if custom_cand.exists():
                custom_model_path = str(custom_cand)

        self.model_path = model_path
        self.custom_model_path = custom_model_path
        self.detect_interval = max(1, int(detect_interval))
        self.conf_threshold = conf_threshold
        self.weapon_conf_threshold = weapon_conf_threshold
        self.vehicle_conf_threshold = vehicle_conf_threshold
        self.imgsz = imgsz
        self.missing_ttl_cycles = missing_ttl_cycles

        self._model: Optional[YOLO] = None
        self._load_failed = False
        self._custom_model: Optional[YOLO] = None
        self._custom_load_failed = False

        self._frame_counter = 0
        self._next_obj_id = 1
        self._cached_objects: List[Dict[str, Any]] = []
        self._object_memory: Dict[str, Dict[str, Any]] = {}
        self._target_classes = sorted(SECURITY_OBJECT_CLASSES.keys())

    def reset(self):
        self._frame_counter = 0
        self._next_obj_id = 1
        self._cached_objects = []
        self._object_memory.clear()

    def _ensure_model(self) -> Optional[YOLO]:
        if self._model is not None:
            return self._model
        if self._load_failed:
            return None
        try:
            self._model = YOLO(self.model_path)
            return self._model
        except Exception as e:
            print(f"[SecurityObjectDetector] Warning: Could not load object model '{self.model_path}': {e}")
            self._load_failed = True
            return None

    def _ensure_custom_model(self) -> Optional[YOLO]:
        if not self.custom_model_path:
            return None
        if self._custom_model is not None:
            return self._custom_model
        if self._custom_load_failed:
            return None
        try:
            if Path(self.custom_model_path).exists():
                self._custom_model = YOLO(self.custom_model_path)
                print(f"[SecurityObjectDetector] Loaded custom AEGIS weights: {self.custom_model_path}")
                return self._custom_model
        except Exception as e:
            print(f"[SecurityObjectDetector] Warning: Could not load custom model '{self.custom_model_path}': {e}")
        self._custom_load_failed = True
        return None

    @staticmethod
    def _normalize_label(raw_name: str) -> str:
        name = raw_name.strip().lower().replace("-", "_").replace(" ", "_")
        if name in {"weapon_gun", "gun", "pistol", "handgun", "rifle", "firearm"}:
            return "gun"
        if name in {"weapon_knife", "knife", "blade", "machete"}:
            return "knife"
        if name in {"bag", "duffel", "luggage", "package"}:
            return "backpack"
        return raw_name.strip().lower()

    def _accept_detection(self, cls_name: str, conf_f: float) -> bool:
        if cls_name in WEAPON_NAMES:
            return conf_f >= self.weapon_conf_threshold
        if cls_name in VEHICLE_NAMES:
            return conf_f >= self.vehicle_conf_threshold
        if cls_name in FIRE_NAMES or cls_name in SMOKE_NAMES:
            return conf_f >= 0.35
        if cls_name in LUGGAGE_NAMES:
            return conf_f >= self.conf_threshold
        return conf_f >= 0.35

    def detect(self, frame) -> List[Dict[str, Any]]:
        """
        Detects security-relevant objects in the frame (every detect_interval frames,
        returning spatially matched persistent detections on intermediate frames).
        """
        self._frame_counter += 1
        if (self._frame_counter - 1) % self.detect_interval != 0 and self._frame_counter > 1:
            return list(self._cached_objects)

        raw_detections = []

        # 1. Base COCO security objects (bags, knives, bats, vehicles)
        model = self._ensure_model()
        if model is not None:
            results = model.predict(
                frame,
                classes=self._target_classes,
                conf=self.conf_threshold,
                iou=0.45,
                imgsz=self.imgsz,
                verbose=False
            )
            if results and results[0].boxes is not None and len(results[0].boxes) > 0:
                res = results[0]
                for box, cls_id, conf in zip(
                    res.boxes.xyxy.cpu().numpy(),
                    res.boxes.cls.int().cpu().tolist(),
                    res.boxes.conf.cpu().numpy()
                ):
                    cls_name = SECURITY_OBJECT_CLASSES.get(int(cls_id))
                    if cls_name and self._accept_detection(cls_name, float(conf)):
                        raw_detections.append((box, cls_name, float(conf)))

        # 2. Optional Custom Colab-Trained Model (guns, knives, fire, smoke, bags)
        custom_model = self._ensure_custom_model()
        if custom_model is not None:
            c_results = custom_model.predict(
                frame,
                conf=max(0.22, self.conf_threshold),
                iou=0.45,
                imgsz=min(self.imgsz, 640),
                verbose=False
            )
            if c_results and c_results[0].boxes is not None and len(c_results[0].boxes) > 0:
                cres = c_results[0]
                names_map = cres.names if hasattr(cres, "names") else getattr(custom_model, "names", {})
                for box, cls_id, conf in zip(
                    cres.boxes.xyxy.cpu().numpy(),
                    cres.boxes.cls.int().cpu().tolist(),
                    cres.boxes.conf.cpu().numpy()
                ):
                    raw_label = str(names_map.get(int(cls_id), ""))
                    cls_name = self._normalize_label(raw_label)
                    if cls_name and cls_name != "person" and self._accept_detection(cls_name, float(conf)):
                        raw_detections.append((box, cls_name, float(conf)))

        new_objects: List[Dict[str, Any]] = []
        used_mem_ids = set()

        for box, cls_name, conf_f in raw_detections:
            x1, y1, x2, y2 = [int(v) for v in box]
            cx = float((x1 + x2) / 2.0)
            cy = float((y1 + y2) / 2.0)

            matched_id = None
            best_dist = 80.0
            for oid, mem in self._object_memory.items():
                if oid in used_mem_ids:
                    continue
                prev = mem["obj"]
                same_group = (
                    prev["class_name"] == cls_name
                    or (prev["class_name"] in LUGGAGE_NAMES and cls_name in LUGGAGE_NAMES)
                )
                if not same_group:
                    continue
                d = math.hypot(prev["center"][0] - cx, prev["center"][1] - cy)
                if d < best_dist:
                    best_dist = d
                    matched_id = oid

            if matched_id is None:
                matched_id = f"obj_{self._next_obj_id}"
                self._next_obj_id += 1
            used_mem_ids.add(matched_id)

            obj_dict = {
                "id": matched_id,
                "class_name": cls_name,
                "confidence": round(conf_f, 3),
                "center": (cx, cy),
                "box": [x1, y1, x2, y2],
            }
            self._object_memory[matched_id] = {"obj": obj_dict, "missed": 0}
            new_objects.append(obj_dict)

        for oid in list(self._object_memory.keys()):
            if oid not in used_mem_ids:
                self._object_memory[oid]["missed"] += 1
                mem_obj = self._object_memory[oid]["obj"]
                if mem_obj["class_name"] in LUGGAGE_NAMES and self._object_memory[oid]["missed"] <= self.missing_ttl_cycles:
                    new_objects.append(mem_obj)
                elif self._object_memory[oid]["missed"] > self.missing_ttl_cycles:
                    self._object_memory.pop(oid, None)

        self._cached_objects = new_objects
        return list(new_objects)

    @staticmethod
    def evaluate_custom_hazards(detected_objects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Extracts FIRE_DETECTED and SMOKE_DETECTED directly when custom YOLO weights detect them."""
        alerts: List[Dict[str, Any]] = []
        for obj in detected_objects:
            cls_name = obj.get("class_name", "").lower()
            if cls_name in FIRE_NAMES:
                alerts.append({
                    "interaction_type": "FIRE_DETECTED",
                    "object_id": f"CUSTOM_{obj['id']}",
                    "class_name": cls_name,
                    "confidence": obj.get("confidence", 0.8),
                    "threat_level": "HIGH RISK",
                    "score": 5,
                    "box": obj.get("box", []),
                    "reasons": [f"YOLO model detected active {cls_name} ({int(obj.get('confidence', 0.8) * 100)}%)"]
                })
            elif cls_name in SMOKE_NAMES:
                alerts.append({
                    "interaction_type": "SMOKE_DETECTED",
                    "object_id": f"CUSTOM_{obj['id']}",
                    "class_name": cls_name,
                    "confidence": obj.get("confidence", 0.75),
                    "threat_level": "HIGH RISK",
                    "score": 4,
                    "box": obj.get("box", []),
                    "reasons": [f"YOLO model detected {cls_name} plume ({int(obj.get('confidence', 0.75) * 100)}%)"]
                })
        return alerts

    @staticmethod
    def evaluate_vehicle_intrusions(
        detected_objects: List[Dict[str, Any]],
        zone_manager: ZoneManager,
        camera_id: str = "CAM_01"
    ) -> List[Dict[str, Any]]:
        """Checks whether any detected vehicle entered a RESTRICTED or DANGER zone."""
        alerts: List[Dict[str, Any]] = []
        for obj in detected_objects:
            cls_name = obj.get("class_name", "").lower()
            if cls_name not in VEHICLE_NAMES:
                continue

            box = obj.get("box", [])
            if len(box) < 4:
                continue
            ground_pt = (float((box[0] + box[2]) / 2.0), float(box[3]))

            for zone in zone_manager.zones.values():
                if zone.camera_id != camera_id:
                    continue
                if zone.zone_type in (ZoneType.RESTRICTED, ZoneType.DANGER) and zone.contains_point(ground_pt):
                    alerts.append({
                        "interaction_type": "VEHICLE_INTRUSION",
                        "object_id": obj["id"],
                        "class_name": cls_name,
                        "confidence": obj.get("confidence", 0.7),
                        "threat_level": "HIGH RISK",
                        "score": 5,
                        "zone": zone.name,
                        "box": box,
                        "reasons": [
                            f"Unauthorized vehicle ({cls_name}) detected inside {zone.zone_type} zone '{zone.name}'"
                        ]
                    })
                    break
        return alerts
