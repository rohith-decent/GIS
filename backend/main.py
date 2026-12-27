import threading
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
from osrm_client import snap_to_nearest_road, haversine_meters
from optimizer import optimize_collection_routes

app = FastAPI(title="GIS Smart Waste Route Optimizer")

# Concurrency guard: only one optimization at a time.
optimize_lock = threading.Lock()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pre-seeded Yelahanka (Bengaluru) Ward Demo State
STATE = {
    "cutoff_frozen": False,
    "depot": {
        "id": 0,
        "code": "BBMP-DEPOT-YEL",
        "lat": 13.1007,
        "lon": 77.5963,
        "node_type": "DEPOT"
    },
    "checkpoints": [
        {"id": 1, "code": "H-101", "lat": 13.1045, "lon": 77.5991, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 25.0, "service_time": 180},
        {"id": 2, "code": "H-102", "lat": 13.1062, "lon": 77.6025, "confirmed_yes": True, "waste_stream": "DRY", "demand_kg": 18.0, "service_time": 180},
        {"id": 3, "code": "H-103", "lat": 13.1021, "lon": 77.6048, "confirmed_yes": False, "waste_stream": "WET", "demand_kg": 20.0, "service_time": 180},
        {"id": 4, "code": "H-104", "lat": 13.0978, "lon": 77.6012, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 30.0, "service_time": 180},
        {"id": 5, "code": "H-105", "lat": 13.0955, "lon": 77.5940, "confirmed_yes": True, "waste_stream": "SANITARY", "demand_kg": 12.0, "service_time": 180},
        {"id": 6, "code": "H-106", "lat": 13.0989, "lon": 77.5910, "confirmed_yes": False, "waste_stream": "DRY", "demand_kg": 15.0, "service_time": 180},
        {"id": 7, "code": "H-107", "lat": 13.1038, "lon": 77.5922, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 28.0, "service_time": 180},
        {"id": 8, "code": "H-108", "lat": 13.1079, "lon": 77.5955, "confirmed_yes": True, "waste_stream": "DRY", "demand_kg": 22.0, "service_time": 180},
    ],
    "next_id": 9,
    "latest_solution": None,
    "live_telemetry": {}
}


class CheckpointCreate(BaseModel):
    lat: float
    lon: float
    code: Optional[str] = None
    confirmed_yes: bool = True
    waste_stream: str = "WET"
    demand_kg: float = 20.0
    area: Optional[str] = None
    active: bool = True


class CheckpointPatch(BaseModel):
    label: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    wet_kg: Optional[float] = None
    dry_kg: Optional[float] = None
    san_kg: Optional[float] = None
    area: Optional[str] = None
    active: Optional[bool] = None


class CitizenConfirmation(BaseModel):
    confirmed_yes: bool
    waste_stream: str = "WET"
    demand_kg: Optional[float] = None


class OptimizeRequest(BaseModel):
    num_vehicles: int = 2
    vehicle_capacity_kg: float = 120.0
    max_shift_min: int = 480


class TelemetryUpdate(BaseModel):
    vehicle_id: str
    lat: float
    lon: float
    speed_kmh: float = 20.0
    current_stop_seq: int = 1


@app.get("/api/state")
def get_system_state():
    return {
        "cutoff_frozen": STATE["cutoff_frozen"],
        "depot": STATE["depot"],
        "checkpoints": STATE["checkpoints"],
        "latest_solution": STATE["latest_solution"],
        "live_telemetry": STATE["live_telemetry"]
    }


@app.post("/api/checkpoints")
def add_manual_checkpoint(payload: CheckpointCreate):
    """Allows live addition of checkpoints by clicking on the map during the demo."""
    snapped_lat, snapped_lon = snap_to_nearest_road(payload.lat, payload.lon)
    cid = STATE["next_id"]
    STATE["next_id"] += 1

    new_cp = {
        "id": cid,
        "code": payload.code or f"H-{100 + cid}",
        "lat": snapped_lat,
        "lon": snapped_lon,
        "raw_lat": payload.lat,
        "raw_lon": payload.lon,
        "confirmed_yes": payload.confirmed_yes,
        "waste_stream": payload.waste_stream.upper(),
        "demand_kg": payload.demand_kg,
        "service_time": 180,
        "area": payload.area,
        "active": payload.active,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    STATE["checkpoints"].append(new_cp)
    return {"message": "Checkpoint snapped to road and added", "checkpoint": new_cp}


@app.delete("/api/checkpoints/{checkpoint_id}")
def delete_checkpoint(checkpoint_id: int):
    STATE["checkpoints"] = [c for c in STATE["checkpoints"] if c["id"] != checkpoint_id]
    return {"message": "Checkpoint removed"}


@app.patch("/api/checkpoints/{checkpoint_id}")
def patch_checkpoint(checkpoint_id: int, payload: CheckpointPatch):
    """Partially update a checkpoint. Validates kg sum > 0 if any kg field provided."""
    for cp in STATE["checkpoints"]:
        if cp["id"] == checkpoint_id:
            update_data = payload.model_dump(exclude_unset=True)

            # Validate kg sum > 0 if any kg field is being updated
            kg_fields = ("wet_kg", "dry_kg", "san_kg")
            if any(k in update_data for k in kg_fields):
                wet = update_data.get("wet_kg", cp.get("wet_kg", 0.0) or 0.0)
                dry = update_data.get("dry_kg", cp.get("dry_kg", 0.0) or 0.0)
                san = update_data.get("san_kg", cp.get("san_kg", 0.0) or 0.0)
                if (wet + dry + san) <= 0:
                    raise HTTPException(
                        status_code=422,
                        detail="At least one of wet_kg, dry_kg, san_kg must be greater than 0."
                    )

            # Apply updates
            for key, value in update_data.items():
                if key == "label":
                    cp["code"] = value
                elif key == "lat":
                    cp["lat"] = value
                elif key == "lon":
                    cp["lon"] = value
                else:
                    cp[key] = value

            return {"message": "Checkpoint updated", "checkpoint": cp}

    raise HTTPException(status_code=404, detail="Checkpoint not found")


@app.delete("/api/checkpoints")
def clear_all_checkpoints():
    STATE["checkpoints"] = []
    STATE["latest_solution"] = None
    STATE["cutoff_frozen"] = False
    return {"message": "All checkpoints cleared for fresh map demo"}


@app.post("/api/depot")
def update_depot(lat: float, lon: float):
    snapped_lat, snapped_lon = snap_to_nearest_road(lat, lon)
    STATE["depot"]["lat"] = snapped_lat
    STATE["depot"]["lon"] = snapped_lon
    return {"depot": STATE["depot"]}


@app.patch("/api/checkpoints/{checkpoint_id}/confirm")
def citizen_confirm_waste(checkpoint_id: int, payload: CitizenConfirmation):
    """Citizen interface endpoint to submit YES/NO and waste stream before 6:00 AM."""
    if STATE["cutoff_frozen"]:
        raise HTTPException(
            status_code=403,
            detail="6:00 AM Cutoff Passed: Daily demand snapshot is frozen."
        )
    for cp in STATE["checkpoints"]:
        if cp["id"] == checkpoint_id:
            cp["confirmed_yes"] = payload.confirmed_yes
            cp["waste_stream"] = payload.waste_stream.upper()
            if payload.demand_kg is not None:
                cp["demand_kg"] = payload.demand_kg
            return {"message": "Citizen daily status updated", "checkpoint": cp}
    raise HTTPException(status_code=404, detail="Household not found")


@app.post("/api/cutoff/toggle")
def toggle_cutoff(freeze: bool):
    """Simulates the 6:00 AM automatic demand lock."""
    STATE["cutoff_frozen"] = freeze
    return {"cutoff_frozen": STATE["cutoff_frozen"]}


@app.post("/api/optimize")
def run_route_optimization(req: OptimizeRequest):
    """Freezes demand snapshot and solves CVRP using Google OR-Tools.
    Only active checkpoints are loaded as manual stops.
    Concurrency guard: a second concurrent call returns 409."""
    if not optimize_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail="An optimization is already running."
        )
    try:
        active_checkpoints = [c for c in STATE["checkpoints"] if c.get("active", True)]
        result = optimize_collection_routes(
            depot=STATE["depot"],
            checkpoints=active_checkpoints,
            num_vehicles=req.num_vehicles,
            vehicle_capacity_kg=req.vehicle_capacity_kg,
            max_shift_min=req.max_shift_min
        )
        STATE["latest_solution"] = result
        return result
    finally:
        optimize_lock.release()


@app.post("/api/tracker/telemetry")
def update_vehicle_gps(data: TelemetryUpdate):
    """Receives live GPS coordinates from driver phone/simulator and computes ETA."""
    alerts = []
    for cp in STATE["checkpoints"]:
        if cp["confirmed_yes"]:
            dist_m = haversine_meters(data.lat, data.lon, cp["lat"], cp["lon"])
            eta_min = round((dist_m / 1000.0) / max(5.0, data.speed_kmh) * 60.0, 1)
            if eta_min <= 5.0:
                alerts.append({
                    "house_code": cp["code"],
                    "distance_m": int(dist_m),
                    "eta_min": eta_min,
                    "alert": f"Truck {data.vehicle_id} is {eta_min} min away from {cp['code']}!"
                })

    STATE["live_telemetry"][data.vehicle_id] = {
        "vehicle_id": data.vehicle_id,
        "lat": data.lat,
        "lon": data.lon,
        "speed_kmh": data.speed_kmh,
        "proximity_alerts": alerts
    }
    return STATE["live_telemetry"][data.vehicle_id]