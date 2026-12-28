from typing import List, Optional, Tuple
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.zone_manager import ZoneManager, SpatialZone, VirtualTripwire, ZoneType

router = APIRouter(prefix="/api/zones", tags=["Spatial Intelligence Zones"])
zone_manager = ZoneManager()


class CreateZoneRequest(BaseModel):
    zone_id: str
    name: str
    zone_type: str = "RESTRICTED"
    polygon: List[List[float]]
    camera_id: Optional[str] = "CAM_01"
    dwell_threshold: Optional[float] = 2.0
    color: Optional[List[int]] = None


class CreateTripwireRequest(BaseModel):
    tripwire_id: str
    name: str
    start_point: List[float]
    end_point: List[float]
    camera_id: Optional[str] = "CAM_01"
    direction: Optional[str] = "ANY"
    threat_level: Optional[str] = "HIGH RISK"


@router.get("")
def list_zones(camera_id: Optional[str] = None):
    """List all configured spatial polygon zones."""
    return {
        "count": len(zone_manager.zones),
        "zones": zone_manager.get_all_zones(camera_id)
    }


@router.post("")
def create_or_update_zone(req: CreateZoneRequest):
    """Create or update a polygonal zone for a camera."""
    if len(req.polygon) < 3:
        raise HTTPException(
            status_code=400,
            detail="A polygon zone requires at least 3 vertices."
        )

    valid_types = {ZoneType.RESTRICTED, ZoneType.DANGER, ZoneType.ENTRY_EXIT, ZoneType.PUBLIC}
    if req.zone_type.upper() not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid zone_type. Must be one of: {', '.join(valid_types)}"
        )

    poly = [(p[0], p[1]) for p in req.polygon]
    color = tuple(req.color) if req.color and len(req.color) == 3 else None

    zone = SpatialZone(
        zone_id=req.zone_id,
        name=req.name,
        zone_type=req.zone_type.upper(),
        polygon=poly,
        camera_id=req.camera_id or "CAM_01",
        dwell_threshold=req.dwell_threshold or 2.0,
        color=color
    )
    zone_manager.add_zone(zone)
    return {
        "status": "SUCCESS",
        "message": f"Zone '{req.name}' saved successfully",
        "zone": zone.to_dict()
    }


@router.delete("/{zone_id}")
def delete_zone(zone_id: str):
    """Delete a spatial polygon zone."""
    removed = zone_manager.remove_zone(zone_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Zone not found")
    return {
        "status": "SUCCESS",
        "message": f"Zone '{zone_id}' removed successfully"
    }


@router.get("/tripwires")
def list_tripwires(camera_id: Optional[str] = None):
    """List all configured virtual tripwires."""
    return {
        "count": len(zone_manager.tripwires),
        "tripwires": zone_manager.get_all_tripwires(camera_id)
    }


@router.post("/tripwires")
def create_or_update_tripwire(req: CreateTripwireRequest):
    """Create or update a virtual line tripwire."""
    if len(req.start_point) < 2 or len(req.end_point) < 2:
        raise HTTPException(status_code=400, detail="Tripwire requires 2D start and end coordinates.")

    tripwire = VirtualTripwire(
        tripwire_id=req.tripwire_id,
        name=req.name,
        start_point=(req.start_point[0], req.start_point[1]),
        end_point=(req.end_point[0], req.end_point[1]),
        camera_id=req.camera_id or "CAM_01",
        direction=req.direction or "ANY",
        threat_level=req.threat_level or "HIGH RISK"
    )
    zone_manager.add_tripwire(tripwire)
    return {
        "status": "SUCCESS",
        "message": f"Tripwire '{req.name}' saved successfully",
        "tripwire": tripwire.to_dict()
    }


@router.delete("/tripwires/{tripwire_id}")
def delete_tripwire(tripwire_id: str):
    """Delete a virtual tripwire."""
    removed = zone_manager.remove_tripwire(tripwire_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Tripwire not found")
    return {
        "status": "SUCCESS",
        "message": f"Tripwire '{tripwire_id}' removed successfully"
    }


@router.delete("/clear/all")
def clear_all_zones():
    """Remove all polygon zones and virtual tripwires."""
    zone_manager.clear_all()
    return {
        "status": "SUCCESS",
        "message": "All zones and tripwires cleared"
    }


@router.post("/reset-defaults")
def reset_default_zones(camera_id: str = "CAM_01"):
    """Installs sample demo zones and tripwires for testing and demonstration."""
    zone_manager.clear_all()

    # Sample Restricted Zone: Left Wall Corridor
    z_restricted = SpatialZone(
        zone_id="zone_sec_corridor",
        name="Security Perimeter",
        zone_type=ZoneType.RESTRICTED,
        polygon=[(50, 180), (220, 180), (220, 480), (50, 480)],
        camera_id=camera_id,
        dwell_threshold=2.0
    )
    # Sample Danger Zone: High Voltage / Restricted Ledge
    z_danger = SpatialZone(
        zone_id="zone_danger_ledge",
        name="Restricted Ledge",
        zone_type=ZoneType.DANGER,
        polygon=[(30, 240), (140, 240), (140, 380), (30, 380)],
        camera_id=camera_id,
        dwell_threshold=0.5
    )
    # Sample Virtual Tripwire: Virtual Access Line
    tripwire = VirtualTripwire(
        tripwire_id="wire_entrance",
        name="Restricted Line",
        start_point=(220, 180),
        end_point=(220, 480),
        camera_id=camera_id,
        direction="FORWARD"
    )

    zone_manager.add_zone(z_restricted)
    zone_manager.add_zone(z_danger)
    zone_manager.add_tripwire(tripwire)

    return {
        "status": "SUCCESS",
        "message": "Sample zones and tripwire created",
        "zones": zone_manager.get_all_zones(camera_id),
        "tripwires": zone_manager.get_all_tripwires(camera_id)
    }
