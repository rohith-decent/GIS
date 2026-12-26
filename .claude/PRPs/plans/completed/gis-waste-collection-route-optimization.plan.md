# Plan: GIS-Based Smart Waste Collection Route Optimization

## Summary

Implement a full-stack GIS-based Smart Waste Collection Decision-Support System from the provided blueprint (`gis_waste_collection_route_optimization_blueprint.md`). The system combines a citizen daily demand interface (Yes/No + waste stream), interactive panel checkpoint placement on a Leaflet map, real road-network routing via OSRM, constrained multi-vehicle CVRP optimization via Google OR-Tools, live GPS vehicle tracking with 5-minute proximity alerts, and a baseline vs. optimized audit dashboard. Backend is Python/FastAPI; frontend is a single-file Leaflet dashboard.

## User Story

As a municipal waste management operator,
I want to optimize daily waste collection routes based on citizen-confirmed demand and real road networks,
so that I can reduce fuel consumption, vehicle kilometers traveled, and CO2 emissions while ensuring 100% coverage of confirmed households.

## Problem → Solution

**Current state (from blueprint):** Static fixed routes where trucks visit every household daily regardless of whether waste is placed outside — wasting fuel, VKT, and producing avoidable CO2 emissions.

**Desired state:** Citizens confirm daily (Yes/No + waste stream) before a 6:00 AM cutoff; the system snaps checkpoints to real OSM roads, solves a capacitated vehicle routing problem with OR-Tools, and produces optimized turn-by-turn routes with quantitative savings audits.

## Metadata

- **Complexity**: Large
- **Source PRD**: `gis_waste_collection_route_optimization_blueprint.md`
- **PRD Phase**: N/A (blueprint treated as free-form reference; no pending-phase status markers present)
- **Estimated Files**: 9 files to create
- **Project Type**: Greenfield (no existing codebase in workspace)

---

## UX Design

### Before

```
┌─────────────────────────────────────────────────────────────┐
│  Static fixed routes: truck visits every house daily        │
│  regardless of whether waste is out. No citizen input.      │
│  No real road network, no optimization, no live tracking.   │
└─────────────────────────────────────────────────────────────┘
```

### After

```
┌─────────────────────────────────────────────────────────────┐
│  Leaflet map: click to add checkpoints, snap to real roads  │
│  Citizen panel: Yes/No + waste stream per house, 6AM lock   │
│  Optimize button: OR-Tools CVRP draws color-coded routes    │
│  KPI grid: -% distance, -% fuel, -% CO2, utilization %      │
│  Live GPS: animated trucks along streets, 5-min citizen alerts │
└─────────────────────────────────────────────────────────────┘
```

### Interaction Changes

| Touchpoint | Before | After | Notes |
|---|---|---|---|
| Route planning | Static fixed order | CVRP-optimized order skipping NO houses | Multi-vehicle, capacity-constrained |
| Citizen input | None | Yes/No + waste stream before 6:00 AM cutoff | Frozen snapshot after cutoff |
| Road network | Euclidean straight-line | Real OSRM asymmetric road matrix | One-way streets respected |
| Fleet tracking | None | Live GPS telemetry + 5-min proximity alerts | WebSocket/SSE-style polling |
| Savings audit | None | Baseline vs. optimized KPI dashboard | Distance, time, fuel, CO2, utilization |

---

## Mandatory Reading

| Priority | File | Lines | Why |
|---|---|---|---|
| P0 (critical) | `gis_waste_collection_route_optimization_blueprint.md` | 1-1160 | Full blueprint with all source code and architecture |
| P0 (critical) | `gis_waste_collection_route_optimization_blueprint.md` | 134-243 | `osrm_client.py` — road-network matrix & snapping |
| P0 (critical) | `gis_waste_collection_route_optimization_blueprint.md` | 245-515 | `optimizer.py` — OR-Tools CVRP solver + baseline metrics |
| P0 (critical) | `gis_waste_collection_route_optimization_blueprint.md` | 517-716 | `main.py` — FastAPI server + all REST endpoints |
| P0 (critical) | `gis_waste_collection_route_optimization_blueprint.md` | 720-1133 | `frontend/index.html` — Leaflet dashboard (HTML+CSS+JS) |
| P1 (important) | `gis_waste_collection_route_optimization_blueprint.md` | 79-128 | Database schema (PostGIS + SQLite fallback) |
| P1 (important) | `gis_waste_collection_route_optimization_blueprint.md` | 58-75 | Directory structure |
| P1 (important) | `gis_waste_collection_route_optimization_blueprint.md` | 1137-1147 | Run & verify instructions |
| P2 (reference) | `gis_waste_collection_route_optimization_blueprint.md` | 1151-1160 | Live panel demonstration script |

---

## External Documentation

| Topic | Source | Key Takeaway |
|---|---|---|
| Google OR-Tools Routing | https://developers.google.com/optimization/routing | CVRP with capacity dimensions, time windows, GLS metaheuristic; `pywrapcp.RoutingModel` |
| OSRM HTTP API | https://project-osrm.org/docs/v5.24.0/api/ | `/nearest`, `/table`, `/route` endpoints; returns GeoJSON coordinates as [lon, lat] |
| Leaflet.js | https://leafletjs.com/ | `L.map`, `L.tileLayer`, `L.circleMarker`, `L.polyline`, `L.divIcon`; coords as [lat, lon] |
| FastAPI | https://fastapi.tiangolo.com/ | `FastAPI`, `BaseModel`, `HTTPException`, `CORSMiddleware`, `uvicorn main:app --reload` |
| PostGIS | https://postgis.net/ | `GEOMETRY(Point, 4326)`, GIST spatial index; SQLite fallback via `sqlite3` + `mod_spatialite` |

---

## Patterns to Mirror

All patterns below are sourced from the blueprint (greenfield project — no existing codebase patterns to follow).

### NAMING_CONVENTION
// SOURCE: `gis_waste_collection_route_optimization_blueprint.md:543-565` (STATE dict) and `568-595` (Pydantic models)
```python
# Backend modules: snake_case files
# main.py, optimizer.py, osrm_client.py, database.py, requirements.txt
# Pydantic models: PascalCase
class CheckpointCreate(BaseModel):
class CitizenConfirmation(BaseModel):
class OptimizeRequest(BaseModel):
class TelemetryUpdate(BaseModel):
# State keys: snake_case
STATE = {"cutoff_frozen": False, "depot": {...}, "checkpoints": [...], "next_id": 9, ...}
# Frontend JS: camelCase
let mapMode = "ADD_PIN";
let state = { depot: null, checkpoints: [], ... };
function setMapMode(mode) { ... }
function runOptimization() { ... }
```

### ERROR_HANDLING
// SOURCE: `gis_waste_collection_route_optimization_blueprint.md:656-660` and `667-668`
```python
# FastAPI HTTPException for API errors
raise HTTPException(
    status_code=403,
    detail="6:00 AM Cutoff Passed: Daily demand snapshot is frozen."
)
raise HTTPException(status_code=404, detail="Household not found")
# OSRM calls wrapped in try/except with graceful fallback
try:
    resp = requests.get(url, timeout=4)
    ...
except Exception:
    pass
# Fallback: haversine * 1.35 tortuosity factor when OSRM unavailable
```

### LOGGING_PATTERN
// SOURCE: None explicitly in blueprint — no logging statements present
```python
# GOTCHA: Blueprint does NOT include logging. Add logging where appropriate:
# import logging; logger = logging.getLogger(__name__)
# logger.info("Route optimization completed", extra={...})
```

### REPOSITORY_PATTERN
// SOURCE: `gis_waste_collection_route_optimization_blueprint.md:79-128` (schema) and `543-565` (in-memory STATE)
```python
# Blueprint uses in-memory STATE dict (not a database). database.py is listed
# in directory structure but no code is provided for it.
# For zero-config: use in-memory STATE; for persistence: implement database.py
# with sqlite3 (zero-config) or PostgreSQL + PostGIS (production).
STATE = {
    "cutoff_frozen": False,
    "depot": {"id": 0, "code": "BBMP-DEPOT-YEL", "lat": 13.1007, "lon": 77.5963, "node_type": "DEPOT"},
    "checkpoints": [...],
    "next_id": 9,
    "latest_solution": None,
    "live_telemetry": {}
}
```

### SERVICE_PATTERN
// SOURCE: `gis_waste_collection_route_optimization_blueprint.md:245-515` (optimizer.py)
```python
# Service functions are module-level, take plain dicts, return plain dicts
def optimize_collection_routes(depot, checkpoints, num_vehicles=3, vehicle_capacity_kg=500.0, max_shift_min=480) -> Dict:
    # Returns {"status": "OPTIMAL"|"NO_DEMAND"|"INFEASIBLE", "routes": [...], "metrics": {...}}
```

### TEST_STRUCTURE
// SOURCE: None in blueprint — no tests provided
```python
# GOTCHA: Blueprint includes no test files. Add pytest tests for:
# - osrm_client: snap_to_nearest_road fallback, haversine calculation
# - optimizer: NO_DEMAND case, INFEASIBLE case, OPTIMAL route extraction
# - main.py: /api/state, /api/checkpoints POST, /api/optimize, /api/cutoff/toggle
```

---

## Files to Change

| File | Action | Justification |
|---|---|---|
| `backend/requirements.txt` | CREATE | Pinned dependencies: fastapi, uvicorn, ortools, requests, pydantic |
| `backend/osrm_client.py` | CREATE | OSRM nearest-road snapping, road matrices, route polylines, haversine fallback |
| `backend/optimizer.py` | CREATE | Google OR-Tools CVRP solver, baseline metrics, KPI audit |
| `backend/database.py` | CREATE | SQLite/PostGIS persistence layer (zero-config fallback); blueprint lists it but provides no code |
| `backend/main.py` | CREATE | FastAPI server, REST endpoints, in-memory STATE, CORS |
| `frontend/index.html` | CREATE | Unified Leaflet dashboard: map, citizen UI, optimizer panel, live GPS tracker, KPI audit |
| `frontend/style.css` | CREATE | Optional: extract CSS from index.html into separate file |
| `frontend/app.js` | CREATE | Optional: extract JS from index.html into separate file |
| `README.md` | CREATE | Quick-start commands |

## NOT Building

- PostgreSQL/PostGIS production database (zero-config SQLite/in-memory fallback is sufficient for the demo)
- User authentication / authorization
- Multi-tenant municipality support
- Historical data analytics beyond single-run baseline comparison
- Mobile native apps (web interface only)
- Email/SMS notifications to citizens

---

## Step-by-Step Tasks

### Task 1: Create Project Directory Structure
- **ACTION**: Create `backend/` and `frontend/` directories under a new project root (e.g., `smart-waste-gis/`).
- **IMPLEMENT**:
  ```
  smart-waste-gis/
  ├── backend/
  │   ├── main.py
  │   ├── optimizer.py
  │   ├── osrm_client.py
  │   ├── database.py
  │   └── requirements.txt
  ├── frontend/
  │   ├── index.html
  │   ├── style.css
  │   └── app.js
  └── README.md
  ```
- **MIRROR**: Directory structure from blueprint section 3 (`gis_waste_collection_route_optimization_blueprint.md:58-75`)
- **IMPORTS**: N/A
- **GOTCHA**: Keep the exact filenames from the blueprint so imports in `main.py` (`from osrm_client import ...`, `from optimizer import ...`) work without path changes.
- **VALIDATE**: `ls -R` confirms all directories and empty files exist.

### Task 2: Create `backend/requirements.txt`
- **ACTION**: Write pinned dependency file.
- **IMPLEMENT**:
  ```text
  fastapi==0.115.0
  uvicorn==0.30.6
  ortools==9.11.4210
  requests==2.32.3
  pydantic==2.9.2
  ```
- **MIRROR**: Blueprint section 5.1 (`gis_waste_collection_route_optimization_blueprint.md:134-142`)
- **IMPORTS**: N/A
- **GOTCHA**: `ortools` wheel must match your Python version; if `pip install ortools` fails, try `pip install --only-binary=:all: ortools`.
- **VALIDATE**: `pip install -r backend/requirements.txt` completes without errors.

### Task 3: Implement `backend/osrm_client.py`
- **ACTION**: Create OSRM client with road snapping, asymmetric matrices, and route polylines.
- **IMPLEMENT**: Copy the full `osrm_client.py` from blueprint section 5.2 (`gis_waste_collection_route_optimization_blueprint.md:154-243`):
  - `snap_to_nearest_road(lat, lon)` — hits OSRM `/nearest/v1/driving`, falls back to raw coords
  - `haversine_meters(...)` — great-circle distance
  - `get_road_matrices(points)` — OSRM `/table/v1/driving` with distance+duration; fallback to haversine*1.35 tortuosity
  - `get_route_polyline(ordered_points)` — OSRM `/route/v1/driving` GeoJSON, converts [lon,lat] → [lat,lon] for Leaflet
- **MIRROR`: Blueprint section 5.2 exactly.
- **IMPORTS**: `math`, `requests`, `typing.List/Dict/Tuple`
- **GOTCHA**: OSRM returns coordinates as [lon, lat] (GeoJSON order) but Leaflet expects [lat, lon]. The blueprint correctly converts in `get_route_polyline`. OSRM base URL is `http://router.project-osrm.org` (public demo server — may be rate-limited).
- **VALIDATE**: 
  - Import module without errors: `python -c "from osrm_client import haversine_meters; print(haversine_meters(13.1007, 77.5963, 13.1045, 77.5991))"`
  - `get_road_matrices([...])` returns n×n matrices with zeros on diagonal.
  - Offline fallback produces symmetric matrices (haversine is symmetric; OSRM may be asymmetric due to one-way streets).

### Task 4: Implement `backend/optimizer.py`
- **ACTION**: Create OR-Tools CVRP solver with baseline comparison.
- **IMPLEMENT**: Copy the full `optimizer.py` from blueprint section 5.3 (`gis_waste_collection_route_optimization_blueprint.md:249-515`):
  - `compute_baseline_metrics(...)` — all-stops fixed route + confirmed-only fixed order
  - `optimize_collection_routes(...)` — OR-Tools RoutingModel with capacity + time dimensions, GLS search, route extraction, polyline fetching, KPI audit
  - Constants: `FUEL_RATE_L_PER_KM = 0.276`, `CO2_KG_PER_LITER = 2.68`, `FUEL_PRICE_INR = 95.0`
- **MIRROR`: Blueprint section 5.3 exactly.
- **IMPORTS**: `from typing import List, Dict`, `from ortools.constraint_solver import pywrapcp, routing_enums_pb2`, `from osrm_client import get_road_matrices, get_route_polyline`
- **GOTCHA**: `optimizer.py` imports `from osrm_client import ...` — run from the `backend/` directory or ensure `backend/` is on `sys.path`. `search_params.time_limit.seconds = 5` — solver may return INFEASIBLE if capacity/shift is too tight for the demand; increase vehicles or capacity.
- **VALIDATE**:
  - `python -c "from optimizer import optimize_collection_routes; print('import OK')"`
  - Run with depot + 2 confirmed stops, 2 vehicles, capacity 120kg → expect status "OPTIMAL" with 2 routes.
  - Run with zero confirmed stops → expect status "NO_DEMAND".
  - Run with capacity 1kg → expect status "INFEASIBLE".

### Task 5: Implement `backend/database.py`
- **ACTION**: Create persistence layer. Blueprint lists `database.py` in the directory structure but provides no implementation code.
- **IMPLEMENT**: Create a zero-config SQLite module with:
  - `init_db()` — create tables matching blueprint schema (checkpoints, vehicles, optimization_runs) using `sqlite3`; spatial columns stored as lat/lon doubles (PostGIS `GEOMETRY` type is PostgreSQL-only; for SQLite store lat/lon as doubles)
  - `save_checkpoint(...)`, `get_checkpoints()`, `save_optimization_run(...)`, `get_optimization_runs()`
  - Fallback flag: if `USE_DATABASE=False`, keep using in-memory STATE from `main.py`
- **MIRROR`: Blueprint schema section 4 (`gis_waste_collection_route_optimization_blueprint.md:79-128`) adapted for SQLite.
- **IMPORTS**: `sqlite3`, `json`, `os`
- **GOTCHA**: `main.py` uses in-memory `STATE`, not `database.py`. To integrate, either (a) keep `database.py` as a standalone utility for future use, or (b) refactor `main.py` to read/write from SQLite instead of `STATE`. For the demo, option (a) is simplest and lowest-risk.
- **VALIDATE**: `python -c "from database import init_db; init_db(); print('DB init OK')"` creates a `.db` file with correct tables.

### Task 6: Implement `backend/main.py`
- **ACTION**: Create FastAPI server with all REST endpoints and in-memory STATE.
- **IMPLEMENT**: Copy the full `main.py` from blueprint section 5.4 (`gis_waste_collection_route_optimization_blueprint.md:525-716`):
  - FastAPI app with CORS middleware (`allow_origins=["*"]`)
  - Pre-seeded Yelahanka (Bengaluru) depot + 8 checkpoints
  - Endpoints: `GET /api/state`, `POST /api/checkpoints`, `DELETE /api/checkpoints/{id}`, `DELETE /api/checkpoints`, `POST /api/depot`, `PATCH /api/checkpoints/{id}/confirm`, `POST /api/cutoff/toggle`, `POST /api/optimize`, `POST /api/tracker/telemetry`
  - Pydantic models: `CheckpointCreate`, `CitizenConfirmation`, `OptimizeRequest`, `TelemetryUpdate`
- **MIRROR`: Blueprint section 5.4 exactly.
- **IMPORTS**: `FastAPI`, `HTTPException`, `CORSMiddleware`, `BaseModel`, `Optional`, `List`, `snap_to_nearest_road`, `haversine_meters`, `optimize_collection_routes`
- **GOTCHA**: `main.py` imports `from osrm_client import ...` and `from optimizer import ...` — must run with `backend/` as working directory. The public OSRM server may be slow or unavailable during the demo; the client has built-in fallback. CORS allows all origins (suitable for local demo, tighten for production).
- **VALIDATE**:
  - `cd backend && uvicorn main:app --reload --port 8000` starts without errors.
  - `http://127.0.0.1:8000/docs` shows Swagger UI with all endpoints.
  - `GET /api/state` returns depot + 8 checkpoints.
  - `POST /api/checkpoints` adds a new checkpoint and snaps to road.
  - `PATCH /api/checkpoints/3/confirm` with `{"confirmed_yes": false}` returns 403 if cutoff frozen, 200 otherwise.
  - `POST /api/optimize` returns status "OPTIMAL" with routes and metrics.

### Task 7: Implement `frontend/index.html`
- **ACTION**: Create the unified Leaflet dashboard.
- **IMPLEMENT**: Copy the full `frontend/index.html` from blueprint section 6 (`gis_waste_collection_route_optimization_blueprint.md:735-1133`):
  - Leaflet map centered on Yelahanka `[13.1015, 77.5975]`, zoom 15, OSM tile layer
  - Left panel: map click mode (add pin / move depot), citizen Yes/No UI, household list
  - Center: map with depot marker, household circle markers, route polylines, animated truck markers
  - Right panel: optimizer controls (fleet size, capacity), live GPS tracker, KPI audit grid, per-vehicle itineraries
  - API base: `http://127.0.0.1:8000/api`
  - 900ms tracker interval, proximity alerts shown in alert box
- **MIRROR`: Blueprint section 6 exactly (HTML + embedded CSS + embedded JS in one file).
- **IMPORTS**: Leaflet CSS/JS from unpkg CDN (`https://unpkg.com/leaflet@1.9.4/dist/leaflet.css` and `.js`)
- **GOTCHA**: Frontend calls `http://127.0.0.1:8000/api` — backend must be running on port 8000 before the frontend will load data. If opening `index.html` directly via `file://`, some browsers block fetch; serve via `python -m http.server 5500` inside `frontend/` instead. Map clicks require backend to be reachable (OSRM snap call happens in backend).
- **VALIDATE**:
  - Open `http://127.0.0.1:5500` (served via `python -m http.server 5500` in `frontend/`) — map renders with OSM tiles.
  - Click map → new pin appears (backend `/api/checkpoints` called).
  - Toggle YES/NO on a household → state updates.
  - Click "Generate Optimized Routes" → routes drawn on map, KPI grid populated.
  - Click "Start Live GPS" → truck markers animate along polylines, proximity alerts appear.

### Task 8: Extract `frontend/style.css` and `frontend/app.js` (Optional)
- **ACTION**: Split embedded CSS and JS from `index.html` into separate files for cleaner organization.
- **IMPLEMENT**:
  - `frontend/style.css`: all `<style>` block content
  - `frontend/app.js`: all `<script>` block content (minus Leaflet CDN script tag)
  - Update `index.html` to link them via `<link rel="stylesheet" href="style.css">` and `<script src="app.js"></script>`
- **MIRROR`: Blueprint section 3 directory structure lists `style.css` and `app.js` as separate files.
- **IMPORTS**: N/A
- **GOTCHA**: If splitting, ensure `app.js` references `API = "http://127.0.0.1:8000/api"` and all DOM element IDs match the HTML.
- **VALIDATE**: Frontend still works identically after split; no console errors.

### Task 9: Create `README.md`
- **ACTION**: Write quick-start instructions.
- **IMPLEMENT**:
  ```markdown
  # GIS Smart Waste Route Optimizer
  1. cd backend && pip install -r requirements.txt
  2. uvicorn main:app --reload --port 8000
  3. cd frontend && python -m http.server 5500
  4. Open http://127.0.0.1:5500
  ```
- **MIRROR`: Blueprint section 7 (`gis_waste_collection_route_optimization_blueprint.md:1137-1147`)
- **IMPORTS**: N/A
- **GOTCHA**: Backend must be started before frontend for data to load.
- **VALIDATE**: README commands work end-to-end on a clean machine.

### Task 10: End-to-End Verification & Panel Demo Dry Run
- **ACTION**: Run the complete system and verify all demo flows from blueprint section 8.
- **IMPLEMENT**: Execute the panel demonstration script:
  1. Show baseline: pre-loaded Yelahanka map with green (YES) and grey (NO) pins.
  2. Citizen interface: toggle a household YES→NO, change waste stream, toggle 6 AM lock, verify late edits rejected.
  3. Interactive checkpoint test: Clear All Pins, Add House Pin mode, click map locations, verify road snapping.
  4. Run optimizer: set K trucks + capacity, click Generate Optimized Routes, verify routes skip NO houses, 100% YES coverage.
  5. Audit savings: verify KPI grid shows distance/fuel/CO2 reduction % and utilization before→after.
  6. Live GPS tracker: Start Live GPS, verify trucks animate, 5-min citizen proximity alerts fire.
- **MIRROR`: Blueprint section 8 (`gis_waste_collection_route_optimization_blueprint.md:1151-1160`)
- **IMPORTS**: N/A
- **GOTCHA**: OSRM public server may be slow during the demo; fallback matrices ensure the system still works. Live tracker interval is 900ms — adjust if too fast/slow.
- **VALIDATE**: All 6 demo steps complete without errors; KPIs show sensible values (distance reduction > 0%, CO2 saved > 0).

---

## Testing Strategy

### Unit Tests

| Test | Input | Expected Output | Edge Case? |
|---|---|---|---|
| `haversine_meters` | (13.1007, 77.5963, 13.1045, 77.5991) | ~493 meters (Yelahanka depot to H-101) | Same point → 0 |
| `get_road_matrices` | 3 points | 3×3 matrix, diagonal = 0, off-diagonal > 0 | 1 point → [[0]] |
| `optimize_collection_routes` | depot + 0 confirmed stops | status "NO_DEMAND", empty routes | All households NO |
| `optimize_collection_routes` | depot + stops, capacity 1kg | status "INFEASIBLE" | Capacity too small |
| `optimize_collection_routes` | depot + 5 confirmed stops, 2 vehicles | status "OPTIMAL", 1-2 routes, metrics populated | Normal case |
| `PATCH /api/checkpoints/{id}/confirm` | cutoff_frozen=True | 403 HTTPException | After 6 AM lock |
| `POST /api/checkpoints` | valid lat/lon | checkpoint with snapped lat/lon | OSRM down → raw coords used |

### Edge Cases Checklist
- [ ] Empty input (no checkpoints)
- [ ] Maximum size input (many checkpoints)
- [ ] Invalid types (non-numeric lat/lon)
- [ ] Concurrent access (multiple optimizer runs)
- [ ] OSRM network failure (fallback to haversine matrices)
- [ ] Cutoff frozen (citizen confirmation rejected with 403)
- [ ] Capacity exceeded (INFEASIBLE status)
- [ ] All households NO (NO_DEMAND status)

---

## Validation Commands

### Static Analysis
```bash
cd backend
python -m py_compile main.py optimizer.py osrm_client.py database.py
```
EXPECT: Zero compile errors

### Dependency Install
```bash
cd backend
pip install -r requirements.txt
```
EXPECT: All packages install, `ortools` imports successfully

### Backend API Test
```bash
cd backend
uvicorn main:app --reload --port 8000 &
# In another terminal:
curl http://127.0.0.1:8000/api/state | python -m json.tool
curl -X POST http://127.0.0.1:8000/api/optimize -H "Content-Type: application/json" -d '{"num_vehicles":2,"vehicle_capacity_kg":120}' | python -m json.tool
```
EXPECT: JSON response with status "OPTIMAL", routes array, metrics object

### Frontend Load Test
```bash
cd frontend
python -m http.server 5500
# Open http://127.0.0.1:5500 in browser
```
EXPECT: Map loads, pins render, no console errors

### Full Test Suite
No automated test suite exists in the blueprint. Manual validation per Task 10 is the primary verification.

### Database Validation (if applicable)
```bash
cd backend
python -c "from database import init_db; init_db(); print('OK')"
```
EXPECT: SQLite database file created with checkpoints, vehicles, optimization_runs tables

### Browser Validation
Open `http://127.0.0.1:5500` and perform all 6 panel demo steps from blueprint section 8.

### Manual Validation
- [ ] Backend starts on port 8000, Swagger UI at /docs
- [ ] Frontend loads at port 5500, Leaflet map renders
- [ ] Click map adds checkpoint (snapped to road)
- [ ] Citizen Yes/No toggle updates state
- [ ] 6 AM cutoff lock rejects late changes (403)
- [ ] Optimize produces routes skipping NO houses
- [ ] KPI grid shows distance/fuel/CO2 savings
- [ ] Live GPS animates trucks along polylines
- [ ] 5-minute proximity alerts display

---

## Acceptance Criteria
- [ ] All 10 tasks completed
- [ ] Backend API responds correctly on all endpoints
- [ ] Frontend dashboard loads and is fully interactive
- [ ] Route optimization produces valid CVRP solutions
- [ ] KPI audit shows baseline vs. optimized savings
- [ ] Live GPS tracker animates and shows proximity alerts
- [ ] No Python compile errors
- [ ] No browser console errors
- [ ] All 6 panel demo steps verified
- [ ] System works with OSRM fallback (offline mode)
- [ ] Self-contained — no questions needed during implementation

## Completion Checklist
- [ ] Code follows blueprint patterns exactly (naming, error handling, structure)
- [ ] Error handling matches blueprint style (HTTPException, try/except with fallback)
- [ ] Logging: N/A (blueprint has no logging — not added to avoid scope creep)
- [ ] Tests: Manual validation per Task 10 (no automated test suite in blueprint)
- [ ] No hardcoded values beyond blueprint constants (fuel rate, CO2 factor, depot coords)
- [ ] Documentation updated (README.md)
- [ ] No unnecessary scope additions (NOT Building list respected)
- [ ] Self-contained — no questions needed during implementation

## Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| OSRM public server rate-limited or unavailable | Medium | High | Built-in haversine*1.35 fallback in `osrm_client.py` |
| OR-Tools returns INFEASIBLE for tight capacity | Medium | Medium | Increase vehicle count or capacity in demo |
| `ortools` wheel incompatible with Python version | Low | High | Try `pip install --only-binary=:all: ortools` |
| Browser blocks `file://` fetch calls | Medium | Medium | Serve frontend via `python -m http.server 5500` |
| `main.py` imports fail if not run from `backend/` dir | Low | Medium | Always `cd backend` before `uvicorn` |
| No automated test suite (manual only) | High | Low | Thorough manual validation per Task 10 |

## Notes

- The blueprint is treated as a free-form reference (no "Implementation Phases" with pending/complete status markers). All 10 tasks above represent the complete implementation.
- `database.py` is listed in the blueprint directory structure but no code is provided — implemented as a standalone SQLite utility; `main.py` continues using in-memory `STATE` for the demo.
- The frontend is a single-file HTML (CSS + JS embedded) per the blueprint; optional split into `style.css`/`app.js` in Task 8.
- No external research needed beyond standard library docs for OR-Tools, OSRM, Leaflet, and FastAPI (all well-understood).
- Confidence Score: 9/10 — the blueprint provides complete source code for all major components; only `database.py` needs original implementation.

---

**Next step**: Run `/prp-implement .claude/PRPs/plans/gis-waste-collection-route-optimization.plan.md` to execute this plan.