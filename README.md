# GIS Smart Waste Route Optimizer

A full-stack GIS-based Smart Waste Collection Decision-Support System that optimizes waste collection routes based on citizen-confirmed daily demand, real road networks (OSRM), and constrained multi-vehicle optimization (Google OR-Tools).

## Features

- **Citizen Daily Demand Interface**: Residents confirm Yes/No + waste stream (Wet/Dry/Sanitary) before a 6:00 AM cutoff
- **Interactive Map Checkpoint Placement**: Click on Leaflet map to add household checkpoints, automatically snapped to real OSM roads
- **Real Road-Network Routing**: OSRM asymmetric distance/duration matrices (respecting one-way streets) with haversine fallback
- **Constrained Multi-Vehicle Optimization**: Google OR-Tools CVRP with capacity and shift duration constraints
- **Live GPS Vehicle Tracker**: Animated trucks along optimized routes with 5-minute citizen proximity alerts
- **Baseline vs. Optimized Audit Dashboard**: Quantifies distance, time, fuel, CO2 savings and fleet utilization

## Project Structure

```
smart-waste-gis/
├── backend/
│   ├── main.py              # FastAPI server, REST APIs, Live Tracker state
│   ├── optimizer.py         # Google OR-Tools CVRP solver & baseline comparison
│   ├── osrm_client.py       # Real road-network matrix & geometry fetcher
│   ├── database.py          # SQLite persistence layer (zero-config fallback)
│   └── requirements.txt     # Exact pinned dependencies
├── frontend/
│   ├── index.html           # Unified Dashboard: Map, Manual Pins, Citizen UI, Tracker
│   ├── style.css            # Styles (extracted from index.html)
│   └── app.js               # Application logic (extracted from index.html)
└── README.md                # Quick-start commands
```

## Quick Start

### 1. Install Backend Dependencies

```bash
cd backend
pip install -r requirements.txt
```

### 2. Start the Backend Server

```bash
uvicorn main:app --reload --port 8000
```

Verify the API is live by opening `http://127.0.0.1:8000/docs` in your browser.

### 3. Open the Frontend Dashboard

```bash
cd frontend
python -m http.server 5500
```

Visit `http://127.0.0.1:5500` in your browser.

## Panel Demonstration Script

Follow this sequence when presenting to your review panel:

1. **Show the Existing Baseline** — Pre-loaded Yelahanka ward map with green (YES) and grey (NO) pins
2. **Demonstrate the Citizen Interface** — Toggle a household YES→NO, change waste stream, toggle 6 AM Lock to show late edits are rejected
3. **Interactive Checkpoint Test** — Click **Clear All Pins**, enable **Add House Pin** mode, click map locations to snap checkpoints to real roads
4. **Run the Multi-Vehicle Optimizer** — Set fleet size (K) and truck capacity, click **Generate Optimized Routes**
5. **Audit Quantitative Savings** — Review the KPI grid showing distance, fuel, CO2 reductions and fleet utilization improvement
6. **Launch the Live GPS Tracker** — Click **Start Live GPS** to animate trucks and trigger 5-minute citizen proximity alerts

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/state` | GET | Get full system state (depot, checkpoints, solution, telemetry) |
| `/api/checkpoints` | POST | Add a manual checkpoint (snapped to nearest road) |
| `/api/checkpoints/{id}` | DELETE | Remove a specific checkpoint |
| `/api/checkpoints` | DELETE | Clear all checkpoints |
| `/api/depot` | POST | Update depot location (snapped to road) |
| `/api/checkpoints/{id}/confirm` | PATCH | Citizen Yes/No + waste stream confirmation |
| `/api/cutoff/toggle` | POST | Toggle 6:00 AM demand lock |
| `/api/optimize` | POST | Run CVRP route optimization |
| `/api/tracker/telemetry` | POST | Submit live GPS telemetry, get proximity alerts |

## Dependencies

- `fastapi==0.115.0` — Web framework
- `uvicorn==0.30.6` — ASGI server
- `ortools==9.11.4210` — Google OR-Tools constraint solver
- `requests==2.32.3` — HTTP client for OSRM API
- `pydantic==2.9.2` — Data validation

## Notes

- The public OSRM server (`router.project-osrm.org`) is used for road-network data. If unavailable, the system falls back to haversine-based distance estimates with a 1.35x tortuosity factor.
- The backend uses in-memory state by default. `database.py` provides a SQLite persistence layer for future use.
- CORS is configured to allow all origins (suitable for local demo; tighten for production).