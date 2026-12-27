# GIS Smart Waste Route Optimizer

A FastAPI, OR-Tools, Leaflet, and SQLite prototype for planning daily waste collection routes.

## Quick start

From the repository root in PowerShell:

```powershell
cd backend
python -m pip install -r requirements.txt
$env:USE_OSRM="1"
python -m uvicorn main:app --reload --port 8000
```

Open `http://127.0.0.1:8000/admin.html`, `http://127.0.0.1:8000/index.html`, `http://127.0.0.1:8000/citizen.html`, or `http://127.0.0.1:8000/docs`. No second frontend server is required.

## Tests

```powershell
cd backend
python -m pip install -r requirements-dev.txt
$env:USE_OSRM="0"
$env:DB_PATH="test_waste.db"
python -m pytest -v
```

## Data and routing

- Optimized routes start at the depot and end at the transfer station.
- Confirmed stops that do not fit the fleet are reported as unserved; partial plans remain usable.
- The public OSRM service is optional. Set `OSRM_URL` to a compatible server. Set `USE_OSRM=0` for deterministic local fallback.
- `DB_PATH` selects the SQLite database. Persistence is enabled and the database is migrated at startup.
- The default service area is Yelahanka and is configurable with `BBOX_MIN_LAT`, `BBOX_MAX_LAT`, `BBOX_MIN_LON`, and `BBOX_MAX_LON`.
- The tracker is a client-side simulator unless a driver device posts real telemetry.

## Main API

State and mutation: `/api/state`, `/api/checkpoints`, `/api/depot`, `/api/transfer`, `/api/checkpoints/{id}/confirm`, `/api/checkpoints/{id}`, `/api/cutoff/toggle`, `/api/cutoff/auto`.

Citizen and config: `/api/households`, `/api/households/{code}`, `/api/config`, `/api/health`.

Planning and tracker: `/api/optimize`, `/api/tracker/telemetry`, `/api/tracker/state`, `/api/tracker/reset`.

## Limitations

- **Prototype uses SQLite; PostGIS is the production spatial database path.**
- The public OSRM service is rate-limited and may be unavailable.
- Reported fuel and CO2 savings are modelled estimates, not measurements.
- The dashboard tracker is a simulator, not real GPS.
- This local prototype has no authentication or authorization.
