import json
import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import cv2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ZONES_DATA_FILE = PROJECT_ROOT / "data" / "zones.json"


class ZoneType:
    RESTRICTED = "RESTRICTED"
    DANGER = "DANGER"
    ENTRY_EXIT = "ENTRY_EXIT"
    PUBLIC = "PUBLIC"


class SpatialZone:
    """Represents a spatial polygon zone within a camera view."""

    def __init__(
        self,
        zone_id: str,
        name: str,
        zone_type: str,
        polygon: List[Tuple[float, float]],
        camera_id: str = "CAM_01",
        dwell_threshold: float = 2.0,
        color: Optional[Tuple[int, int, int]] = None
    ):
        self.zone_id = zone_id
        self.name = name
        self.zone_type = zone_type.upper()
        self.polygon = [(float(x), float(y)) for x, y in polygon]
        self.camera_id = camera_id
        self.dwell_threshold = dwell_threshold

        if color is not None:
            self.color = color
        elif self.zone_type == ZoneType.DANGER:
            self.color = (247, 85, 168)   # Purple (#a855f7 in BGR)
        elif self.zone_type == ZoneType.RESTRICTED:
            self.color = (68, 68, 239)    # Red (#ef4444 in BGR)
        elif self.zone_type == ZoneType.ENTRY_EXIT:
            self.color = (8, 179, 234)    # Amber (#eab308 in BGR)
        else:
            self.color = (94, 197, 34)    # Green (#22c55e in BGR)

    def contains_point(self, point: Tuple[float, float]) -> bool:
        """Ray-casting algorithm for Point-in-Polygon (PIP) testing."""
        x, y = point
        n = len(self.polygon)
        if n < 3:
            return False

        inside = False
        p1x, p1y = self.polygon[0]
        for i in range(n + 1):
            p2x, p2y = self.polygon[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y

        return inside

    def to_dict(self) -> Dict[str, Any]:
        return {
            "zone_id": self.zone_id,
            "name": self.name,
            "zone_type": self.zone_type,
            "polygon": self.polygon,
            "camera_id": self.camera_id,
            "dwell_threshold": self.dwell_threshold,
            "color": list(self.color)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SpatialZone":
        color = tuple(data["color"]) if "color" in data else None
        return cls(
            zone_id=data["zone_id"],
            name=data["name"],
            zone_type=data.get("zone_type", ZoneType.PUBLIC),
            polygon=[(p[0], p[1]) for p in data["polygon"]],
            camera_id=data.get("camera_id", "CAM_01"),
            dwell_threshold=float(data.get("dwell_threshold", 2.0)),
            color=color
        )


class VirtualTripwire:
    """Represents a virtual line tripwire with directional crossing detection."""

    def __init__(
        self,
        tripwire_id: str,
        name: str,
        start_point: Tuple[float, float],
        end_point: Tuple[float, float],
        camera_id: str = "CAM_01",
        direction: str = "ANY",  # ANY, FORWARD, REVERSE
        threat_level: str = "HIGH RISK"
    ):
        self.tripwire_id = tripwire_id
        self.name = name
        self.start_point = (float(start_point[0]), float(start_point[1]))
        self.end_point = (float(end_point[0]), float(end_point[1]))
        self.camera_id = camera_id
        self.direction = direction.upper()
        self.threat_level = threat_level

    @staticmethod
    def _ccw(p1, p2, p3):
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])

    def check_crossing(
        self,
        p_prev: Tuple[float, float],
        p_curr: Tuple[float, float]
    ) -> bool:
        """Determines if the segment p_prev -> p_curr crosses this tripwire."""
        A = self.start_point
        B = self.end_point
        C = p_prev
        D = p_curr

        d1 = self._ccw(A, B, C)
        d2 = self._ccw(A, B, D)
        d3 = self._ccw(C, D, A)
        d4 = self._ccw(C, D, B)

        intersects = ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))
        if not intersects:
            return False

        if self.direction == "ANY":
            return True

        # Directional crossing:
        # FORWARD crossing moves from d1 > 0 to d2 < 0 (left-to-right relative to AB vector)
        # REVERSE crossing moves from d1 < 0 to d2 > 0 (right-to-left relative to AB vector)
        if self.direction == "FORWARD" and d1 > 0 and d2 < 0:
            return True
        if self.direction == "REVERSE" and d1 < 0 and d2 > 0:
            return True

        return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tripwire_id": self.tripwire_id,
            "name": self.name,
            "start_point": list(self.start_point),
            "end_point": list(self.end_point),
            "camera_id": self.camera_id,
            "direction": self.direction,
            "threat_level": self.threat_level
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VirtualTripwire":
        return cls(
            tripwire_id=data["tripwire_id"],
            name=data["name"],
            start_point=tuple(data["start_point"]),
            end_point=tuple(data["end_point"]),
            camera_id=data.get("camera_id", "CAM_01"),
            direction=data.get("direction", "ANY"),
            threat_level=data.get("threat_level", "HIGH RISK")
        )


class ZoneManager:
    """
    AEGIS Spatial Intelligence & Zone Manager (V2).
    Manages polygonal zones, virtual tripwires, spatial dwell times,
    and intrusion triggers per target.
    """

    def __init__(self, data_file: Path = ZONES_DATA_FILE):
        self.data_file = data_file
        self.zones: Dict[str, SpatialZone] = {}
        self.tripwires: Dict[str, VirtualTripwire] = {}

        # Tracking state:
        # dwell_times[zone_id][track_id] -> seconds
        self.dwell_times: Dict[str, Dict[int, float]] = {}
        # active_targets_zones[track_id] -> set(zone_id)
        self.active_targets_zones: Dict[int, set] = {}
        # previous_positions[track_id] -> (x, y)
        self.previous_positions: Dict[int, Tuple[float, float]] = {}
        self._last_sig: Tuple[int, int] = (0, 0)

        self.load_configuration()

    def load_configuration_if_modified(self):
        """Checks if zones.json was modified on disk and hot-reloads without restarting."""
        try:
            if self.data_file.exists():
                st = self.data_file.stat()
                sig = (st.st_mtime_ns, st.st_size)
                if sig != self._last_sig:
                    self.load_configuration()
        except Exception:
            pass

    def load_configuration(self):
        """Loads zones and tripwires from persistent JSON storage."""
        if not self.data_file.exists():
            self._save_configuration()
            return

        try:
            st = self.data_file.stat()
            self._last_sig = (st.st_mtime_ns, st.st_size)
            with open(self.data_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.zones = {
                    z["zone_id"]: SpatialZone.from_dict(z)
                    for z in data.get("zones", [])
                }
                self.tripwires = {
                    t["tripwire_id"]: VirtualTripwire.from_dict(t)
                    for t in data.get("tripwires", [])
                }
        except Exception as e:
            print(f"[ZoneManager] Warning: Error loading {self.data_file}: {e}")
            self.zones = {}
            self.tripwires = {}

    def _save_configuration(self):
        """Persists zones and tripwires to data/zones.json."""
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "zones": [z.to_dict() for z in self.zones.values()],
            "tripwires": [t.to_dict() for t in self.tripwires.values()]
        }
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        try:
            st = self.data_file.stat()
            self._last_sig = (st.st_mtime_ns, st.st_size)
        except Exception:
            pass

    def add_zone(self, zone: SpatialZone):
        self.zones[zone.zone_id] = zone
        self._save_configuration()

    def remove_zone(self, zone_id: str) -> bool:
        if zone_id in self.zones:
            del self.zones[zone_id]
            self.dwell_times.pop(zone_id, None)
            self._save_configuration()
            return True
        return False

    def add_tripwire(self, tripwire: VirtualTripwire):
        self.tripwires[tripwire.tripwire_id] = tripwire
        self._save_configuration()

    def remove_tripwire(self, tripwire_id: str) -> bool:
        if tripwire_id in self.tripwires:
            del self.tripwires[tripwire_id]
            self._save_configuration()
            return True
        return False

    def get_all_zones(self, camera_id: Optional[str] = None) -> List[Dict[str, Any]]:
        zones = list(self.zones.values())
        if camera_id is not None:
            zones = [z for z in zones if z.camera_id == camera_id]
        return [z.to_dict() for z in zones]

    def get_all_tripwires(self, camera_id: Optional[str] = None) -> List[Dict[str, Any]]:
        tripwires = list(self.tripwires.values())
        if camera_id is not None:
            tripwires = [t for t in tripwires if t.camera_id == camera_id]
        return [t.to_dict() for t in tripwires]

    def clear_all(self):
        self.zones.clear()
        self.tripwires.clear()
        self.dwell_times.clear()
        self.active_targets_zones.clear()
        self.previous_positions.clear()
        self._save_configuration()

    def reset_track(self, track_id: int):
        self.active_targets_zones.pop(track_id, None)
        self.previous_positions.pop(track_id, None)
        for zone_id in self.dwell_times:
            self.dwell_times[zone_id].pop(track_id, None)

    # ========================================================
    # Target Evaluation (Spatial Perception Engine)
    # ========================================================

    def evaluate_target(
        self,
        track_id: int,
        feet_position: Tuple[float, float],
        dt: float = 0.04,
        camera_id: str = "CAM_01"
    ) -> Dict[str, Any]:
        """
        Evaluates a target's spatial position against all zones and tripwires.
        Returns active zones, dwell times, and intrusion/tripwire triggers.
        """
        self.load_configuration_if_modified()
        fx, fy = feet_position
        matching_zones: List[SpatialZone] = []

        # 1. Point in Polygon Checks
        for zone in self.zones.values():
            if zone.camera_id == camera_id and zone.contains_point((fx, fy)):
                matching_zones.append(zone)

        # Update dwell times for matching zones
        active_zone_ids = set()
        highest_priority_zone: Optional[SpatialZone] = None
        is_intrusion = False
        intrusion_zone: Optional[SpatialZone] = None
        reasons: List[str] = []

        priority_order = {
            ZoneType.DANGER: 4,
            ZoneType.RESTRICTED: 3,
            ZoneType.ENTRY_EXIT: 2,
            ZoneType.PUBLIC: 1
        }

        for zone in matching_zones:
            zid = zone.zone_id
            active_zone_ids.add(zid)
            if zid not in self.dwell_times:
                self.dwell_times[zid] = {}

            prev_dwell = self.dwell_times[zid].get(track_id, 0.0)
            curr_dwell = prev_dwell + dt
            self.dwell_times[zid][track_id] = curr_dwell

            # Determine dominant zone
            if (
                highest_priority_zone is None or
                priority_order.get(zone.zone_type, 0) > priority_order.get(highest_priority_zone.zone_type, 0)
            ):
                highest_priority_zone = zone

            # Intrusion condition
            if zone.zone_type == ZoneType.DANGER:
                is_intrusion = True
                intrusion_zone = zone
                reasons.append(f"Target breached perimeter of DANGER zone '{zone.name}'")
            elif zone.zone_type == ZoneType.RESTRICTED and curr_dwell >= zone.dwell_threshold:
                is_intrusion = True
                intrusion_zone = zone
                reasons.append(f"Target remained in RESTRICTED zone '{zone.name}' for {curr_dwell:.1f}s")

        # Drain dwell times for zones target has exited
        prev_zones = self.active_targets_zones.get(track_id, set())
        exited_zones = prev_zones - active_zone_ids
        for zid in exited_zones:
            if zid in self.dwell_times:
                self.dwell_times[zid].pop(track_id, None)

        self.active_targets_zones[track_id] = active_zone_ids

        # 2. Virtual Tripwire Checks
        tripwire_crossed = None
        p_prev = self.previous_positions.get(track_id)
        if p_prev is not None:
            for wire in self.tripwires.values():
                if wire.camera_id == camera_id and wire.check_crossing(p_prev, (fx, fy)):
                    tripwire_crossed = wire
                    is_intrusion = True
                    reasons.append(f"Target crossed virtual tripwire '{wire.name}'")
                    break

        self.previous_positions[track_id] = (fx, fy)

        # Primary zone details
        zone_name = highest_priority_zone.name if highest_priority_zone else "PUBLIC AREA"
        zone_type = highest_priority_zone.zone_type if highest_priority_zone else ZoneType.PUBLIC
        active_dwell = 0.0
        if highest_priority_zone and highest_priority_zone.zone_id in self.dwell_times:
            active_dwell = round(self.dwell_times[highest_priority_zone.zone_id].get(track_id, 0.0), 1)

        return {
            "track_id": track_id,
            "active_zones": [z.to_dict() for z in matching_zones],
            "primary_zone": zone_name,
            "zone_type": zone_type,
            "dwell_time": active_dwell,
            "is_intrusion": is_intrusion,
            "intrusion_zone": intrusion_zone.to_dict() if intrusion_zone else None,
            "tripwire_crossed": tripwire_crossed.to_dict() if tripwire_crossed else None,
            "reasons": reasons
        }

    # ========================================================
    # Visual HUD Overlay Rendering
    # ========================================================

    def draw_zones(self, frame: np.ndarray, camera_id: str = "CAM_01") -> np.ndarray:
        """Draws semi-transparent polygon zones and virtual tripwires on frame."""
        self.load_configuration_if_modified()
        overlay = frame.copy()
        h, w = frame.shape[:2]

        # 1. Draw Zones
        for zone in self.zones.values():
            if zone.camera_id != camera_id or len(zone.polygon) < 3:
                continue

            pts = np.array(
                [[int(x), int(y)] for x, y in zone.polygon],
                np.int32
            ).reshape((-1, 1, 2))

            # Filled semi-transparent polygon
            cv2.fillPoly(overlay, [pts], zone.color)

            # Solid outline
            cv2.polylines(frame, [pts], isClosed=True, color=zone.color, thickness=2, lineType=cv2.LINE_AA)

            # Zone label badge
            top_pt = min(zone.polygon, key=lambda p: p[1])
            bx, by = int(top_pt[0]), int(top_pt[1])
            badge_text = f"[{zone.zone_type}] {zone.name}"
            (tw, th), _ = cv2.getTextSize(badge_text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            cv2.rectangle(frame, (bx, max(0, by - 18)), (bx + tw + 6, max(0, by)), (15, 20, 25), -1)
            cv2.putText(
                frame,
                badge_text,
                (bx + 3, max(12, by - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                zone.color,
                1,
                cv2.LINE_AA
            )

        # Blend semi-transparent polygons with 18% opacity
        cv2.addWeighted(overlay, 0.18, frame, 0.82, 0, frame)

        # 2. Draw Tripwires
        for wire in self.tripwires.values():
            if wire.camera_id != camera_id:
                continue

            p1 = (int(wire.start_point[0]), int(wire.start_point[1]))
            p2 = (int(wire.end_point[0]), int(wire.end_point[1]))

            # Tripwire line
            cv2.line(frame, p1, p2, (0, 60, 255), 2, cv2.LINE_AA)
            # Endpoints
            cv2.circle(frame, p1, 4, (0, 255, 255), -1)
            cv2.circle(frame, p2, 4, (0, 255, 255), -1)

            # Midpoint label
            mx, my = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
            cv2.putText(
                frame,
                f"TRIPWIRE: {wire.name}",
                (mx + 5, my - 5),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (0, 255, 255),
                1,
                cv2.LINE_AA
            )

        return frame
