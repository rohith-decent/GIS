import os
import threading
from datetime import datetime, timezone
from typing import Optional, Literal, Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, field_validator

import database
from osrm_client import snap_to_nearest_road, haversine_meters
from optimizer import optimize_collection_routes

app = FastAPI(title="GIS Smart Waste Route Optimizer")
optimize_lock = threading.Lock()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BBOX = {
    "min_lat": float(os.environ.get("BBOX_MIN_LAT", "12.9")),
    "max_lat": float(os.environ.get("BBOX_MAX_LAT", "13.3")),
    "min_lon": float(os.environ.get("BBOX_MIN_LON", "77.4")),
    "max_lon": float(os.environ.get("BBOX_MAX_LON", "77.9")),
}
KG_PER_STREAM = {"WET": 25.0, "DRY": 18.0, "SANITARY": 12.0}

STATE = {
    "cutoff_frozen": False,
    "cutoff": "06:00",
    "app_tz": "Asia/Kolkata",
    "demand_snapshot": None,
    "depot": {"id": 0, "code": "BBMP-DEPOT-YEL", "lat": 13.1007, "lon": 77.5963, "node_type": "DEPOT"},
    "transfer": {"id": 1, "code": "BBMP-TRANSFER-YEL", "lat": 13.1095, "lon": 77.5875, "node_type": "TRANSFER"},
    "checkpoints": [
        {"id": 1, "code": "H-101", "lat": 13.1045, "lon": 77.5991, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 25.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 2, "code": "H-102", "lat": 13.1062, "lon": 77.6025, "confirmed_yes": True, "waste_stream": "DRY", "demand_kg": 18.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 3, "code": "H-103", "lat": 13.1021, "lon": 77.6048, "confirmed_yes": False, "waste_stream": "WET", "demand_kg": 20.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 4, "code": "H-104", "lat": 13.0978, "lon": 77.6012, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 30.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 5, "code": "H-105", "lat": 13.0955, "lon": 77.5940, "confirmed_yes": True, "waste_stream": "SANITARY", "demand_kg": 12.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 6, "code": "H-106", "lat": 13.0989, "lon": 77.5910, "confirmed_yes": False, "waste_stream": "DRY", "demand_kg": 15.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 7, "code": "H-107", "lat": 13.1038, "lon": 77.5922, "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 28.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
        {"id": 8, "code": "H-108", "lat": 13.1079, "lon": 77.5955, "confirmed_yes": True, "waste_stream": "DRY", "demand_kg": 22.0, "service_time": 180, "area": "Yelahanka", "active": True, "source": "manual", "created_at": None},
    ],
    "next_id": 9,
    "latest_solution": None,
    "live_telemetry": {},
    "households": {},
    "tracker_reached": {},
}


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_location(lat: float, lon: float):
    if not -90 <= lat <= 90:
        raise HTTPException(status_code=422, detail="lat must be between -90 and 90")
    if not -180 <= lon <= 180:
        raise HTTPException(status_code=422, detail="lon must be between -180 and 180")
    if not (BBOX["min_lat"] <= lat <= BBOX["max_lat"] and BBOX["min_lon"] <= lon <= BBOX["max_lon"]):
        raise HTTPException(status_code=422, detail="Point is outside the configured service area")


def stale_solution():
    if STATE["latest_solution"]:
        STATE["latest_solution"]["stale"] = True
    STATE["tracker_reached"] = {}
    STATE["live_telemetry"] = {}


class CheckpointCreate(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    code: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,30}$")
    confirmed_yes: bool = True
    waste_stream: Literal["WET", "DRY", "SANITARY"] = "WET"
    demand_kg: float = Field(25.0, gt=0, le=2000)
    area: Optional[str] = None
    active: bool = True

    @field_validator("waste_stream", mode="before")
    @classmethod
    def normalize_stream(cls, value):
        return str(value).strip().upper()


class CheckpointPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: Optional[str] = None
    code: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,30}$")
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)
    demand_kg: Optional[float] = Field(default=None, gt=0, le=2000)
    waste_stream: Optional[Literal["WET", "DRY", "SANITARY"]] = None
    confirmed_yes: Optional[bool] = None
    wet_kg: Optional[float] = Field(default=None, ge=0)
    dry_kg: Optional[float] = Field(default=None, ge=0)
    san_kg: Optional[float] = Field(default=None, ge=0)
    area: Optional[str] = None
    active: Optional[bool] = None

    @field_validator("waste_stream", mode="before")
    @classmethod
    def normalize_stream(cls, value):
        return str(value).strip().upper() if value is not None else None


class CitizenConfirmation(BaseModel):
    confirmed_yes: bool
    waste_stream: Literal["WET", "DRY", "SANITARY"] = "WET"
    demand_kg: Optional[float] = Field(default=None, gt=0, le=2000)

    @field_validator("waste_stream", mode="before")
    @classmethod
    def normalize_stream(cls, value):
        return str(value).strip().upper()


class OptimizeRequest(BaseModel):
    num_vehicles: int = Field(2, ge=1, le=10)
    vehicle_capacity_kg: float = Field(120, gt=0, le=50000)
    max_shift_min: int = Field(480, ge=30, le=960)
    time_limit_s: int = Field(5, ge=1, le=60)
    w_dist: float = Field(0.4, ge=0, le=1)
    w_time: float = Field(0.3, ge=0, le=1)
    w_fuel: float = Field(0.2, ge=0, le=1)
    w_emis: float = Field(0.1, ge=0, le=1)
    compartment_caps: Optional[Dict[str, float]] = None


class DepotRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class TransferRequest(DepotRequest):
    pass


class HouseholdCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    code: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,30}$")
    waste_stream: Literal["WET", "DRY", "SANITARY"] = "WET"

    @field_validator("waste_stream", mode="before")
    @classmethod
    def normalize_stream(cls, value):
        return str(value).strip().upper()


class TelemetryUpdate(BaseModel):
    vehicle_id: str
    lat: float
    lon: float
    speed_kmh: float = Field(20.0, ge=0)
    current_stop_seq: int = Field(1, ge=0)


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "sqlite", "osrm": "configured"}


@app.get("/api/config")
def get_config():
    return {"KG_PER_STREAM": KG_PER_STREAM, "CUTOFF": "06:00", "APP_TZ": "Asia/Kolkata",
            "BBOX": BBOX, "vehicle_capacity_kg": 120.0, "max_shift_min": 480,
            "transfer_unloading_min": 10, "service_time_sec": 180}


@app.get("/api/state")
def get_system_state():
    from zoneinfo import ZoneInfo
    now_utc = datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(STATE["app_tz"])
        now_local = now_utc.astimezone(tz)
    except Exception:
        now_local = now_utc
    target_day = now_local.date().isoformat()
    cutoff_h, cutoff_m = (int(x) for x in STATE["cutoff"].split(":"))
    cutoff_dt = now_local.replace(hour=cutoff_h, minute=cutoff_m, second=0, microsecond=0)
    seconds_to_cutoff = int((cutoff_dt - now_local).total_seconds()) if now_local < cutoff_dt else 0
    return {
        "cutoff_frozen": STATE["cutoff_frozen"],
        "target_locked": STATE["cutoff_frozen"],
        "cutoff": STATE["cutoff"],
        "target_day": target_day,
        "seconds_to_cutoff": seconds_to_cutoff,
        "depot": STATE["depot"],
        "transfer": STATE["transfer"],
        "facilities": {"depot": STATE["depot"], "transfer": STATE["transfer"]},
        "checkpoints": STATE["checkpoints"],
        "latest_solution": STATE["latest_solution"],
        "routing_source": (STATE["latest_solution"] or {}).get("routing_source"),
        "live_telemetry": STATE["live_telemetry"],
    }


@app.get("/api/plan/current")
def get_current_plan():
    return {"plan": STATE["latest_solution"]}


def auto_code():
    used = {cp["code"] for cp in STATE["checkpoints"]}
    i = STATE["next_id"]
    while f"H-{100 + i}" in used:
        i += 1
    STATE["next_id"] = max(STATE["next_id"], i + 1)
    return f"H-{100 + i}"


def snap_result(lat, lon):
    result = snap_to_nearest_road(lat, lon)
    if len(result) == 4:
        return result
    snapped_lat, snapped_lon = result
    return snapped_lat, snapped_lon, "fallback", haversine_meters(lat, lon, snapped_lat, snapped_lon)


@app.post("/api/checkpoints")
def add_manual_checkpoint(payload: CheckpointCreate):
    validate_location(payload.lat, payload.lon)
    code = payload.code or auto_code()
    if any(cp["code"] == code for cp in STATE["checkpoints"]):
        raise HTTPException(status_code=409, detail="Checkpoint code already exists")
    snapped_lat, snapped_lon, snap_source, snap_distance = snap_result(payload.lat, payload.lon)
    cid = STATE["next_id"]
    STATE["next_id"] += 1
    demand = payload.demand_kg if payload.demand_kg is not None else KG_PER_STREAM[payload.waste_stream]
    cp = {"id": cid, "code": code, "lat": snapped_lat, "lon": snapped_lon,
          "raw_lat": payload.lat, "raw_lon": payload.lon, "confirmed_yes": payload.confirmed_yes,
          "waste_stream": payload.waste_stream, "demand_kg": round(demand, 1),
          "service_time": 180, "area": payload.area, "active": payload.active,
          "source": "manual", "snap_source": snap_source, "snap_distance_m": snap_distance,
          "created_at": now_iso()}
    STATE["checkpoints"].append(cp)
    stale_solution()
    try:
        database.save_checkpoint(code, "HOUSEHOLD", payload.lat, payload.lon, snapped_lat, snapped_lon,
                                 payload.confirmed_yes, payload.waste_stream, demand, 180,
                                 payload.area, payload.active, cp["created_at"])
    except Exception:
        pass
    return {"message": "Checkpoint snapped to road and added", "checkpoint": cp}


@app.delete("/api/checkpoints/{checkpoint_id}")
def delete_checkpoint(checkpoint_id: int):
    target = next((c for c in STATE["checkpoints"] if c["id"] == checkpoint_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    STATE["checkpoints"] = [c for c in STATE["checkpoints"] if c["id"] != checkpoint_id]
    try:
        database.delete_checkpoint_by_code(target["code"])
    except Exception:
        pass
    stale_solution()
    return {"message": "Checkpoint removed"}


@app.patch("/api/checkpoints/{checkpoint_id}")
def patch_checkpoint(checkpoint_id: int, payload: CheckpointPatch):
    cp = next((c for c in STATE["checkpoints"] if c["id"] == checkpoint_id), None)
    if cp is None:
        raise HTTPException(status_code=404, detail="Checkpoint not found")
    data = payload.model_dump(exclude_unset=True)
    if "label" in data:
        data["code"] = data.pop("label")
    if "lat" in data or "lon" in data:
        lat = data.get("lat", cp["lat"])
        lon = data.get("lon", cp["lon"])
        validate_location(lat, lon)
        snapped_lat, snapped_lon, snap_source, snap_distance = snap_result(lat, lon)
        data["lat"], data["lon"] = snapped_lat, snapped_lon
        cp["snap_source"] = snap_source
        cp["snap_distance_m"] = snap_distance
    if "code" in data and data["code"]:
        if any(c["code"] == data["code"] and c["id"] != checkpoint_id for c in STATE["checkpoints"]):
            raise HTTPException(status_code=409, detail="Checkpoint code already exists")
    kg_fields = ("wet_kg", "dry_kg", "san_kg")
    if any(k in data for k in kg_fields):
        wet = data.get("wet_kg", cp.get("wet_kg", 0) or 0)
        dry = data.get("dry_kg", cp.get("dry_kg", 0) or 0)
        san = data.get("san_kg", cp.get("san_kg", 0) or 0)
        if wet + dry + san <= 0:
            raise HTTPException(status_code=422, detail="At least one compartment demand must be greater than 0")
        cp["demand_kg"] = round(wet + dry + san, 1)
        for key in kg_fields:
            cp[key] = data[key] if key in data else cp.get(key, 0)
    old_code = cp["code"]
    for key, value in data.items():
        if key not in kg_fields:
            cp[key] = value
    try:
        db_updates = {}
        for k in ("code", "area", "active", "confirmed_yes", "waste_stream", "demand_kg"):
            if k in cp:
                db_updates[k] = cp[k]
        if "lat" in data or "lon" in data:
            db_updates["snapped_lat"] = cp["lat"]
            db_updates["snapped_lon"] = cp["lon"]
        database.update_checkpoint_by_code(old_code, **db_updates)
    except Exception:
        pass
    stale_solution()
    return {"message": "Checkpoint updated", "checkpoint": cp}


@app.delete("/api/checkpoints")
def clear_all_checkpoints():
    STATE["checkpoints"] = []
    STATE["latest_solution"] = None
    STATE["live_telemetry"] = {}
    STATE["tracker_reached"] = {}
    STATE["cutoff_frozen"] = False
    try:
        database.clear_household_checkpoints()
    except Exception:
        pass
    return {"message": "All checkpoints cleared for fresh map demo"}


@app.post("/api/depot")
def update_depot(payload: DepotRequest = None, lat: Optional[float] = None, lon: Optional[float] = None):
    if payload is not None:
        lat, lon = payload.lat, payload.lon
    if lat is None or lon is None:
        raise HTTPException(status_code=422, detail="lat and lon are required")
    validate_location(lat, lon)
    snapped_lat, snapped_lon, snap_source, snap_distance = snap_result(lat, lon)
    STATE["depot"]["lat"], STATE["depot"]["lon"] = snapped_lat, snapped_lon
    STATE["depot"]["snap_source"], STATE["depot"]["snap_distance_m"] = snap_source, snap_distance
    stale_solution()
    return {"depot": STATE["depot"]}


@app.post("/api/transfer")
def update_transfer(payload: TransferRequest):
    validate_location(payload.lat, payload.lon)
    snapped_lat, snapped_lon, snap_source, snap_distance = snap_result(payload.lat, payload.lon)
    STATE["transfer"].update(lat=snapped_lat, lon=snapped_lon, snap_source=snap_source, snap_distance_m=snap_distance)
    stale_solution()
    return {"transfer": STATE["transfer"]}


@app.patch("/api/checkpoints/{checkpoint_id}/confirm")
def citizen_confirm_waste(checkpoint_id: int, payload: CitizenConfirmation):
    if STATE["cutoff_frozen"]:
        raise HTTPException(status_code=403, detail="6:00 AM Cutoff Passed: Daily demand snapshot is frozen.")
    cp = next((c for c in STATE["checkpoints"] if c["id"] == checkpoint_id), None)
    if cp is None:
        raise HTTPException(status_code=404, detail="Household not found")
    old_stream = cp["waste_stream"]
    cp["confirmed_yes"] = payload.confirmed_yes
    cp["waste_stream"] = payload.waste_stream
    cp["demand_kg"] = round(payload.demand_kg if payload.demand_kg is not None else KG_PER_STREAM[payload.waste_stream], 1)
    try:
        database.update_checkpoint_by_code(
            cp["code"],
            confirmed_yes=cp["confirmed_yes"],
            waste_stream=cp["waste_stream"],
            demand_kg=cp["demand_kg"],
        )
    except Exception:
        pass
    stale_solution()
    return {"message": "Citizen daily status updated", "checkpoint": cp}


@app.post("/api/cutoff/toggle")
def toggle_cutoff(freeze: bool):
    STATE["cutoff_frozen"] = freeze
    if freeze:
        STATE["demand_snapshot"] = [dict(c) for c in STATE["checkpoints"]]
    return {"cutoff_frozen": STATE["cutoff_frozen"], "demand_snapshot": STATE["demand_snapshot"]}


@app.post("/api/cutoff/auto")
def cutoff_status():
    return {"cutoff": STATE["cutoff"], "app_tz": STATE["app_tz"],
            "frozen": STATE["cutoff_frozen"], "demand_snapshot_ready": STATE["demand_snapshot"] is not None}


@app.post("/api/households")
def create_household(payload: HouseholdCreate):
    validate_location(payload.lat, payload.lon)
    code = payload.code or auto_code()
    if any(cp["code"] == code for cp in STATE["checkpoints"]):
        raise HTTPException(status_code=409, detail="Household code already exists")
    snapped_lat, snapped_lon, snap_source, snap_distance = snap_result(payload.lat, payload.lon)
    cid = STATE["next_id"]
    STATE["next_id"] += 1
    cp = {"id": cid, "code": code, "name": payload.name, "lat": snapped_lat, "lon": snapped_lon,
          "confirmed_yes": True, "waste_stream": payload.waste_stream,
          "demand_kg": round(KG_PER_STREAM[payload.waste_stream], 1),
          "service_time": 180, "area": None, "active": True, "source": "citizen",
          "snap_source": snap_source, "snap_distance_m": snap_distance, "created_at": now_iso()}
    STATE["checkpoints"].append(cp)
    STATE["households"][code] = cp
    stale_solution()
    return {"household": cp}


@app.get("/api/households/{code}")
def get_household(code: str):
    cp = next((c for c in STATE["checkpoints"] if c["code"] == code), None)
    if cp is None:
        raise HTTPException(status_code=404, detail="Household not found")
    return {"household": cp}


@app.post("/api/optimize")
def run_route_optimization(req: OptimizeRequest):
    if not optimize_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="An optimization is already running")
    try:
        if sum((req.w_dist, req.w_time, req.w_fuel, req.w_emis)) <= 0:
            raise HTTPException(status_code=422, detail="At least one objective weight must be greater than 0")
        active = [c for c in STATE["checkpoints"] if c.get("active", True)]
        result = optimize_collection_routes(
            depot=STATE["depot"], checkpoints=active,
            transfer=STATE["transfer"], num_vehicles=req.num_vehicles,
            vehicle_capacity_kg=req.vehicle_capacity_kg, max_shift_min=req.max_shift_min,
            time_limit_s=req.time_limit_s, compartment_caps=req.compartment_caps,
            w_dist=req.w_dist, w_time=req.w_time, w_fuel=req.w_fuel, w_emis=req.w_emis)
        STATE["latest_solution"] = result
        STATE["live_telemetry"] = {}
        STATE["tracker_reached"] = {}
        try:
            database.save_optimization_run(
                result["metrics"].get("confirmed_yes_houses", 0),
                result["metrics"].get("baseline_all_distance_km", 0),
                result["metrics"].get("optimized_distance_km", 0),
                result["metrics"].get("baseline_time_min", 0),
                result["metrics"].get("optimized_time_min", 0),
                result["metrics"].get("baseline_fuel_l", 0),
                result["metrics"].get("optimized_fuel_l", 0),
                result["metrics"].get("co2_saved_daily_kg", 0),
                result["metrics"].get("utilization_before_pct", 0),
                result["metrics"].get("utilization_after_pct", 0))
        except Exception:
            pass
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        optimize_lock.release()


@app.post("/api/tracker/telemetry")
def update_vehicle_gps(data: TelemetryUpdate):
    now = datetime.now(timezone.utc)
    plan = STATE["latest_solution"]
    alerts = []
    reached = STATE["tracker_reached"].get(data.vehicle_id, set())
    if isinstance(reached, list):
        reached = set(reached)
    if plan:
        route = next((r for r in plan.get("routes", []) if r["vehicle_id"] == data.vehicle_id), None)
        if route:
            upcoming = [s for s in route.get("stop_sequence", []) if s.get("kind") == "stop" and s["code"] not in reached]
            for s in upcoming:
                dist = haversine_meters(data.lat, data.lon, s["lat"], s["lon"])
                if dist <= 40:
                    reached.add(s["code"])
                    alerts.append({"house_code": s["code"], "distance_m": round(dist, 1),
                                   "eta_min": 0.0, "alert": f"Truck {data.vehicle_id} reached {s['code']}!"})
                    break
            # ETA for each next stop is based on remaining ordered route legs.
            for s in upcoming:
                if s["code"] not in reached:
                    dist = haversine_meters(data.lat, data.lon, s["lat"], s["lon"])
                    eta = round((dist / 1000.0) / max(5.0, data.speed_kmh) * 60.0, 1)
                    if eta <= 5:
                        alerts.append({"house_code": s["code"], "distance_m": round(dist, 1),
                                       "eta_min": eta, "alert": f"Truck {data.vehicle_id} is {eta} min away from {s['code']}!"})
                    break
    STATE["tracker_reached"][data.vehicle_id] = reached
    STATE["live_telemetry"][data.vehicle_id] = {
        "vehicle_id": data.vehicle_id, "lat": data.lat, "lon": data.lon,
        "speed_kmh": data.speed_kmh, "current_stop_seq": data.current_stop_seq,
        "reached_codes": sorted(reached), "proximity_alerts": alerts,
        "ts": int(now.timestamp() * 1000),
        "updated_at": now.isoformat().replace("+00:00", "Z"),
    }
    return STATE["live_telemetry"][data.vehicle_id]


@app.get("/api/tracker/state")
def tracker_state():
    now = datetime.now(timezone.utc)
    result = {}
    for vehicle_id, telemetry in STATE["live_telemetry"].items():
        item = dict(telemetry)
        try:
            updated = datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00"))
            item["offline"] = (now - updated).total_seconds() > 15
        except Exception:
            item["offline"] = True
        result[vehicle_id] = item
    return {"telemetry": result, "reached": {k: sorted(v) for k, v in STATE["tracker_reached"].items()}}


@app.post("/api/tracker/reset")
def reset_tracker():
    STATE["live_telemetry"] = {}
    STATE["tracker_reached"] = {}
    return {"message": "Tracker reset"}


database.init_db()

# Load persisted households when present. Seed demo state remains the fallback.
try:
    persisted = database.get_checkpoints()
    household_rows = [r for r in persisted if r.get("node_type") == "HOUSEHOLD"]
    if household_rows:
        loaded = []
        for row in household_rows:
            loaded.append({
                "id": row["id"],
                "code": row["code"],
                "lat": row["snapped_lat"] if row.get("snapped_lat") is not None else row["latitude"],
                "lon": row["snapped_lon"] if row.get("snapped_lon") is not None else row["longitude"],
                "confirmed_yes": bool(row["confirmed_yes"]),
                "waste_stream": row["waste_stream"],
                "demand_kg": round(float(row["demand_kg"]), 1),
                "service_time": row.get("service_time") or row.get("service_time_sec") or 180,
                "area": row.get("area"),
                "active": bool(row["active"]),
                "source": "citizen" if row["node_type"] == "HOUSEHOLD" else "manual",
                "created_at": row.get("created_at"),
            })
        STATE["checkpoints"] = loaded
        STATE["next_id"] = max([r["id"] for r in loaded], default=0) + 1
except Exception:
    pass

# LAST route: mount the frontend as a static application.
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
