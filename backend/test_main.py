"""
Backend tests for the GIS Waste Collection Route Optimizer.

Environment:
  DB_PATH       - path to test SQLite database
  USE_OSRM      - set to "0" to avoid real OSRM calls (tests use fallback/monkeypatch)
  DEMO_MODE     - set to "1" for demo mode

Runs with:
  cd backend
  $env:DB_PATH="test_waste.db"; $env:USE_OSRM="0"; $env:DEMO_MODE="1"
  python -m pytest test_main.py -v
"""
import os
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

# Force test database path before importing main/database
os.environ.setdefault("DB_PATH", os.path.join(os.path.dirname(__file__), "test_waste.db"))
os.environ.setdefault("USE_OSRM", "0")
os.environ.setdefault("DEMO_MODE", "1")

import database  # noqa: E402
import main  # noqa: E402
from main import app, STATE  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_state_and_db():
    """Reset in-memory STATE and recreate the test DB before each test."""
    # Reset in-memory STATE to a known baseline
    STATE["cutoff_frozen"] = False
    STATE["depot"] = {
        "id": 0,
        "code": "BBMP-DEPOT-YEL",
        "lat": 13.1007,
        "lon": 77.5963,
        "node_type": "DEPOT",
    }
    _now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    STATE["checkpoints"] = [
        {"id": 1, "code": "H-101", "lat": 13.1045, "lon": 77.5991,
         "confirmed_yes": True, "waste_stream": "WET", "demand_kg": 25.0,
         "service_time": 180, "active": True, "area": None, "created_at": _now},
        {"id": 2, "code": "H-102", "lat": 13.1062, "lon": 77.6025,
         "confirmed_yes": True, "waste_stream": "DRY", "demand_kg": 18.0,
         "service_time": 180, "active": True, "area": None, "created_at": _now},
        {"id": 3, "code": "H-103", "lat": 13.1021, "lon": 77.6048,
         "confirmed_yes": False, "waste_stream": "WET", "demand_kg": 20.0,
         "service_time": 180, "active": True, "area": None, "created_at": _now},
    ]
    STATE["next_id"] = 4
    STATE["latest_solution"] = None
    STATE["live_telemetry"] = {}

    # Recreate test DB
    db_path = database.DB_PATH
    if os.path.exists(db_path):
        os.remove(db_path)
    database.init_db()

    yield

    # Teardown: clean up test DB
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Monkeypatch OSRM to avoid network calls in tests
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def mock_osrm(monkeypatch):
    """Replace OSRM matrix/polyline/snap calls with fast deterministic stubs.

    Patches the module-level names used by optimizer.py and main.py
    (they import these functions into their own namespaces).
    """
    import osrm_client

    def fake_matrices(points):
        n = len(points)
        dist = [[0] * n for _ in range(n)]
        dur = [[0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i != j:
                    dist[i][j] = 1000 * (abs(i - j) + 1)
                    dur[i][j] = 60 * (abs(i - j) + 1)
        return dist, dur

    def fake_polyline(points):
        return [[p["lat"], p["lon"]] for p in points]

    def fake_snap(lat, lon):
        return (round(lat, 6), round(lon, 6))

    monkeypatch.setattr(osrm_client, "get_road_matrices", fake_matrices)
    monkeypatch.setattr(osrm_client, "get_route_polyline", fake_polyline)
    monkeypatch.setattr(osrm_client, "snap_to_nearest_road", fake_snap)
    monkeypatch.setattr(main, "snap_to_nearest_road", fake_snap)
    monkeypatch.setattr("optimizer.get_road_matrices", fake_matrices)
    monkeypatch.setattr("optimizer.get_route_polyline", fake_polyline)


# ---------------------------------------------------------------------------
# TestClient
# ---------------------------------------------------------------------------

client = TestClient(app)


# ---------------------------------------------------------------------------
# Database migration tests
# ---------------------------------------------------------------------------

def test_init_db_adds_area_and_active_columns_idempotently():
    """init_db() adds area/active columns and is safe to run twice."""
    db_path = database.DB_PATH
    if os.path.exists(db_path):
        os.remove(db_path)
    database.init_db()
    database.init_db()  # second run must not error

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(checkpoints)")
    cols = {row[1] for row in cursor.fetchall()}
    conn.close()

    assert "area" in cols
    assert "active" in cols


def test_save_checkpoint_stores_area_and_active():
    """save_checkpoint() persists area and active columns."""
    cid = database.save_checkpoint("H-900", "HOUSEHOLD", 13.1, 77.6,
                                   area="North Zone", active=True)
    row = database.get_checkpoint_by_id(cid)
    assert row is not None
    assert row["code"] == "H-900"
    assert row["area"] == "North Zone"
    assert row["active"] == 1


def test_get_checkpoint_by_id_returns_none_for_missing():
    """get_checkpoint_by_id() returns None for unknown id."""
    assert database.get_checkpoint_by_id(99999) is None


def test_update_checkpoint_modifies_fields():
    """update_checkpoint() updates allowed fields and returns rowcount."""
    cid = database.save_checkpoint("H-901", "HOUSEHOLD", 13.1, 77.6)
    assert database.update_checkpoint(cid, area="South Zone", active=False) is True
    row = database.get_checkpoint_by_id(cid)
    assert row["area"] == "South Zone"
    assert row["active"] == 0
    assert database.update_checkpoint(99999, area="X") is False


# ---------------------------------------------------------------------------
# Checkpoints API tests
# ---------------------------------------------------------------------------

def test_post_checkpoint_includes_area_active_created_at():
    """POST /api/checkpoints stores area, active, created_at."""
    resp = client.post("/api/checkpoints", json={
        "lat": 13.2, "lon": 77.7, "code": "H-500",
        "area": "East Zone", "active": True,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()
    cp = data["checkpoint"]
    assert cp["area"] == "East Zone"
    assert cp["active"] is True
    assert "created_at" in cp


def test_get_state_returns_checkpoint_fields():
    """GET /api/state returns checkpoints with area/active/created_at."""
    resp = client.get("/api/state")
    assert resp.status_code == 200
    cps = resp.json()["checkpoints"]
    assert len(cps) > 0
    for cp in cps:
        assert "area" in cp
        assert "active" in cp
        assert "created_at" in cp


def test_patch_checkpoint_valid_update():
    """PATCH /api/checkpoints/{id} updates fields and returns checkpoint."""
    # Add a checkpoint first
    post_resp = client.post("/api/checkpoints", json={
        "lat": 13.3, "lon": 77.8, "code": "H-PATCH",
        "wet_kg": 10.0, "dry_kg": 0.0, "san_kg": 0.0,
    })
    cp_id = post_resp.json()["checkpoint"]["id"]

    resp = client.patch(f"/api/checkpoints/{cp_id}", json={
        "area": "West Zone",
        "active": False,
        "wet_kg": 5.0,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["checkpoint"]["area"] == "West Zone"
    assert data["checkpoint"]["active"] is False


def test_patch_checkpoint_unknown_id_returns_404():
    """PATCH /api/checkpoints/{id} returns 404 for unknown id."""
    resp = client.patch("/api/checkpoints/99999", json={"area": "X"})
    assert resp.status_code == 404


def test_patch_checkpoint_kg_sum_zero_returns_422():
    """PATCH returns 422 when wet_kg+dry_kg+san_kg <= 0."""
    post_resp = client.post("/api/checkpoints", json={
        "lat": 13.3, "lon": 77.8, "code": "H-KG",
        "wet_kg": 10.0, "dry_kg": 0.0, "san_kg": 0.0,
    })
    cp_id = post_resp.json()["checkpoint"]["id"]

    resp = client.patch(f"/api/checkpoints/{cp_id}", json={
        "wet_kg": 0.0, "dry_kg": 0.0, "san_kg": 0.0,
    })
    assert resp.status_code == 422, resp.text


def test_delete_checkpoint_valid():
    """DELETE /api/checkpoints/{id} removes the checkpoint."""
    post_resp = client.post("/api/checkpoints", json={
        "lat": 13.3, "lon": 77.8, "code": "H-DEL",
    })
    cp_id = post_resp.json()["checkpoint"]["id"]

    resp = client.delete(f"/api/checkpoints/{cp_id}")
    assert resp.status_code == 200

    # Confirm it's gone from state
    state_resp = client.get("/api/state")
    ids = [c["id"] for c in state_resp.json()["checkpoints"]]
    assert cp_id not in ids


def test_delete_checkpoint_unknown_id():
    """DELETE /api/checkpoints/{id} on unknown id (no-op, returns 200)."""
    # Current implementation filters the list; unknown id is a no-op returning 200.
    resp = client.delete("/api/checkpoints/99999")
    assert resp.status_code == 200


def test_delete_all_checkpoints():
    """DELETE /api/checkpoints clears all checkpoints."""
    resp = client.delete("/api/checkpoints")
    assert resp.status_code == 200
    state_resp = client.get("/api/state")
    assert state_resp.json()["checkpoints"] == []


# ---------------------------------------------------------------------------
# Optimize tests
# ---------------------------------------------------------------------------

def test_optimize_excludes_active_false_checkpoints():
    """checkpoints with active=False are excluded from the plan."""
    # Deactivate one of the baseline checkpoints
    for cp in STATE["checkpoints"]:
        if cp["code"] == "H-102":
            cp["active"] = False

    resp = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 500.0,
        "max_shift_min": 480,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()

    # H-102 should not appear in any route
    all_codes = []
    for route in data.get("routes", []):
        for stop in route.get("stop_sequence", []):
            all_codes.append(stop["code"])
    assert "H-102" not in all_codes, "active=false checkpoint should be excluded"


def test_optimize_concurrent_returns_409():
    """Second concurrent optimize call returns 409 and lock is released."""
    results = []

    def call_optimize():
        r = client.post("/api/optimize", json={
            "num_vehicles": 1,
            "vehicle_capacity_kg": 500.0,
            "max_shift_min": 480,
        })
        results.append(r.status_code)

    # First call
    r1 = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 500.0,
        "max_shift_min": 480,
    })
    assert r1.status_code == 200, r1.text

    # Second call while first is "running" — simulate by holding the lock
    main.optimize_lock.acquire()
    try:
        t = threading.Thread(target=call_optimize)
        t.start()
        t.join()
        assert results[0] == 409, f"Expected 409, got {results[0]}"
    finally:
        main.optimize_lock.release()

    # Lock released: subsequent call should succeed
    r2 = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 500.0,
        "max_shift_min": 480,
    })
    assert r2.status_code == 200, r2.text


def test_optimize_plan_invariants():
    """Plan: depot first, depot last, len(stops) >= 2 for active routes."""
    resp = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 500.0,
        "max_shift_min": 480,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()

    for route in data.get("routes", []):
        seq = route["stop_sequence"]
        assert len(seq) >= 2, "route must have depot + at least one stop"
        assert seq[0]["code"] == "BBMP-DEPOT-YEL", "route must start at depot"
        assert seq[-1]["code"] == "BBMP-DEPOT-YEL", "route must end at depot"


def test_optimize_route_timeline_fields():
    """Optimized route stops include leg_km, leg_min, eta_min; eta non-decreasing."""
    resp = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 500.0,
        "max_shift_min": 480,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()

    for route in data.get("routes", []):
        tl = route.get("stop_timeline", [])
        assert len(tl) > 0, "stop_timeline must be present"
        etas = [e["eta_min"] for e in tl]
        assert etas == sorted(etas), f"eta_min not non-decreasing: {etas}"
        assert all(e["leg_km"] >= 0 for e in tl), "leg_km must be non-negative"
        assert all(e["leg_min"] >= 0 for e in tl), "leg_min must be non-negative"
        assert all(e["eta_min"] >= 0 for e in tl), "eta_min must be non-negative"
        # Depot (first stop) has zero legs
        assert tl[0]["leg_km"] == 0
        assert tl[0]["leg_min"] == 0
        assert tl[0]["eta_min"] == 0


def test_optimize_capacity_too_small_returns_infeasible():
    """Very small capacity yields INFEASIBLE status (no feasible plan)."""
    resp = client.post("/api/optimize", json={
        "num_vehicles": 1,
        "vehicle_capacity_kg": 0.001,  # far too small
        "max_shift_min": 480,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "INFEASIBLE", f"Expected INFEASIBLE, got {data.get('status')}"


# ---------------------------------------------------------------------------
# Cutoff / frozen tests (403 kept)
# ---------------------------------------------------------------------------

def test_citizen_confirm_returns_403_when_frozen():
    """PATCH /api/checkpoints/{id}/confirm returns 403 when day is frozen."""
    STATE["cutoff_frozen"] = True
    resp = client.patch("/api/checkpoints/1/confirm", json={
        "confirmed_yes": True,
        "waste_stream": "WET",
    })
    assert resp.status_code == 403, resp.text
    assert "frozen" in resp.json()["detail"].lower()


def test_citizen_confirm_works_when_not_frozen():
    """PATCH /api/checkpoints/{id}/confirm works when day is open."""
    STATE["cutoff_frozen"] = False
    resp = client.patch("/api/checkpoints/1/confirm", json={
        "confirmed_yes": False,
        "waste_stream": "DRY",
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["checkpoint"]["confirmed_yes"] is False


# ---------------------------------------------------------------------------
# Database path env var test
# ---------------------------------------------------------------------------

def test_db_path_respects_env_var():
    """database.DB_PATH honors the DB_PATH environment variable."""
    expected = os.environ["DB_PATH"]
    assert database.DB_PATH == expected
