# MASTER PROMPT: Fix, complete and upgrade the GIS Waste Route Optimizer repo

> Paste everything below the line into your IDE assistant (Cursor / Claude Code / Copilot). Commit or branch first: `git checkout -b fix-and-upgrade`.

---

## 0. ROLE AND RULES

You are a senior full-stack engineer working in THIS repository (`rohith-decent/GIS`). It is a FastAPI + OR-Tools backend with in-memory state, a SQLite persistence module that is not wired in, and a single-file Leaflet frontend (`frontend/index.html`).

Your job has three parts, in this order:
1. **Fix the verified bugs** in Section 2 (crashes, security, wrong numbers).
2. **Complete the features the project claims but does not implement** in Section 3.
3. **Upgrade the UI into an operations dashboard** (Section 4).

Rules:
- Read every file in `backend/` and `frontend/` and `README.md` BEFORE editing. Run the app first and confirm the current behaviour (Section 1).
- Keep the stack: Python 3.11/3.12, FastAPI, OR-Tools, requests, SQLite, vanilla JS + Leaflet 1.9.4 from CDN, no build step, no frameworks. Add at most `pytest` (dev only). Do not add other dependencies without a strong reason.
- API changes must be ADDITIVE. Existing endpoints and response fields keep working. The one intentional exception is listed in Section 2 (P1-6).
- Never invent data. Every metric on screen must come from real application data. A control must perform a real action.
- Work in phases (Section 6). After each phase run the app and the tests. Do not move on while anything is failing. Do not weaken or delete tests to get green.
- Do not claim a check passed unless you ran it. At the end give the report in Section 8.
- The user is on Windows. All commands you give must work in PowerShell. Use `python -m uvicorn ...`, never bash-only syntax.

## 1. BASELINE: run it first

```powershell
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --port 8000
# second terminal
cd frontend
python -m http.server 5500
```
Open `http://127.0.0.1:5500`. Note what works today (map, pins, citizen YES/NO, freeze toggle, optimize, tracker). Do not regress it.

## 2. VERIFIED PROBLEMS TO FIX (each was reproduced by running the repo)

### P0: crashes, security, data corruption

**P0-1. Three inputs kill the whole server process.**
`POST /api/optimize` with `num_vehicles = 0`, `num_vehicles = -1` or `vehicle_capacity_kg = -5` makes OR-Tools abort the Python process (C++ `Check failed` / `std::length_error`), so uvicorn dies and the dashboard goes dead. The HTML `min`/`max` attributes do not stop a typed `0`. In a browser test, typing 0 vehicles and clicking Generate took the backend down.
**Fix:**
- In `OptimizeRequest` use pydantic constraints: `num_vehicles: int = Field(2, ge=1, le=10)`, `vehicle_capacity_kg: float = Field(120, gt=0, le=50000)`, `max_shift_min: int = Field(480, ge=30, le=960)`.
- ALSO guard at the top of `optimize_collection_routes` (raise `ValueError` before any OR-Tools call). OR-Tools aborts must be impossible even if called from elsewhere.
- Map `ValueError` to HTTP 422 with a readable `detail`.
- Frontend validates the same ranges before sending.

**P0-2. Checkpoints accept garbage, and garbage poisons routing.**
`CheckpointCreate` has no validation. Verified: `demand_kg = -50` is accepted and lets the solver exceed truck capacity; `lat = 999` is accepted and makes every later optimization `INFEASIBLE`; `waste_stream = "banana"` is accepted; a duplicate `code` (`H-101`) is accepted; `code` can be any string.
**Fix:** use `Field` constraints and enums:
- `lat` in -90..90, `lon` in -180..180, and a sanity check that the point lies inside a configurable service-area bounding box (default around Yelahanka, with `BBOX` configurable).
- `demand_kg` with `gt=0, le=2000`.
- `waste_stream: Literal["WET","DRY","SANITARY"]` (normalise case before validation).
- `code` must match `^[A-Za-z0-9_-]{1,30}$` and be unique (HTTP 409 on duplicate).
- Auto-generated codes must not collide with existing ones (loop until unused).
- Apply the same validation to the citizen confirm endpoint and to any new PATCH.

**P0-3. Stored XSS.**
`index.html` writes `cp.code`, `cp.waste_stream` and others straight into `innerHTML` and Leaflet popups. Verified in a browser: a checkpoint with code `<img src=x onerror=...>` executes script when the page loads.
**Fix:** add an `esc()` helper and use it for every dynamic string, or build DOM with `textContent`. Backend validation of `code` (P0-2) is the second layer.

**P0-4. Delete/modify bugs and stale results.**
- `DELETE /api/checkpoints/{id}` returns 200 for an id that does not exist. It should return 404.
- After a checkpoint is deleted, `latest_solution` still contains and draws the deleted stop (verified).
- Moving the depot, adding, deleting or editing a stop also leaves a stale solution.
**Fix:** any mutation that affects routing must either clear `latest_solution` or set `latest_solution["stale"] = true`. The UI must show a "Plan is out of date, regenerate" badge. Return 404 for unknown ids.

**P0-5. Frontend error handling.**
- When the API returns 422, `runOptimization` does `alert(data.message)`, which shows the text `undefined` (verified).
- `fetch` failures are not caught anywhere, and the add-pin handler ignores `!res.ok`.
**Fix:** one `api()` helper that throws `Error(detail)` for non-2xx responses and network errors, flattening pydantic detail arrays into readable text. Show errors in a toast or inline banner, not `alert()`.

### P1: misleading or wrong numbers (dangerous in front of a panel)

**P1-1. `service_coverage_pct` is hard-coded to `100.0`**, and the UI prints `${confirmed}/${confirmed}` so it can never show anything else.
**Fix:** make the solver allow dropping stops with a large penalty (`routing.AddDisjunction([index], penalty)`), report `unserved: [{code, reason}]`, and compute `coverage = served / confirmed * 100`. A plan with unserved stops returns `status: "PARTIAL"` instead of throwing the whole plan away.

**P1-2. One oversized stop destroys the whole plan.**
A single 130 kg stop with 120 kg trucks returns `INFEASIBLE` for ALL stops (verified).
**Fix:** pre-validate stops against capacity and report that stop as unserved with the reason, while still routing the rest (needs P1-1).

**P1-3. `utilization_before_pct` always equals `utilization_after_pct`** (verified: 56.2/56.2, 67.5/67.5, 75.0/75.0 across scenarios), because both use the same total waste and the same vehicle count.
**Fix:** compute "before" from the baseline routes' actual loads and trips (see P1-4), or remove the "before" figure. Never show two numbers that are identical by construction.

**P1-4. Baseline is not a fair comparison.**
- Baseline ignores capacity (a baseline truck may carry more than it can hold).
- The only headline reduction is "optimized-confirmed vs static all-stops". `baseline_confirmed_distance_km` is computed but no percentage uses it, so demand-awareness savings and routing savings cannot be told apart.
**Fix:** build the baseline with the same capacity rules and the same KPI evaluator as the optimized plan. Return BOTH `reduction_vs_all_stops` (demand-awareness + optimization) and `reduction_vs_confirmed_fixed_order` (optimization only). Label them clearly in the UI.

**P1-5. OSRM failures are silent and can create free teleports.**
- If OSRM is unreachable, matrices and polylines silently fall back to straight-line estimates and the response does not say so.
- `int(raw_dist[i][j] or 0)` turns an unroutable pair (`null`) into distance 0, so the solver thinks the trip is free.
- Three matrix requests are made per optimize (active points, all points, and the confirmed set again, which is the same as the first). The public server is rate-limited.
**Fix:**
- Add `routing_source: "osrm" | "fallback"` (and per-feature flags) to the response and show a visible banner in the UI.
- Replace `null` entries individually with the haversine x 1.35 estimate, never with 0.
- Compute the matrix once for ALL points (depot + transfer + every checkpoint) and take sub-matrices.
- `OSRM_URL` from an environment variable, default `https://router.project-osrm.org`; set a 90-point cap; add a small in-memory cache keyed by coordinate lists.
- Add a duration factor setting (default 1.5) to turn car times into truck times.

**P1-6. Integer truncation corrupts loads.**
`int(demand_kg)`, `int(vehicle_capacity_kg)` and `int()` on matrices truncate (12.5 becomes 12).
**Fix:** scale to integer units (for example kg x 10), use `round()`, and convert back for display. This is the one intentional response change; keep the old field names, just with correct values.

**P1-7. Citizen stream change keeps the old demand.**
Changing a house from DRY (18 kg) to SANITARY leaves 18 kg (verified). The frontend also hard-codes `{WET:25, DRY:18, SANITARY:12}` in two places.
**Fix:** a single server-side config `KG_PER_STREAM`; when the stream changes and no explicit `demand_kg` is sent, recompute demand from the config. Expose `GET /api/config` and have the frontend read from it.

**P1-8. Proximity alerts are wrong.**
`/api/tracker/telemetry` alerts for ANY confirmed house within 5 minutes straight-line, including houses on other trucks' routes and houses already served (verified: truck V1 got alerts for H-101, H-102, H-104, which belong to V2). `current_stop_seq` is accepted but never used.
**Fix:**
- Track per-vehicle progress server-side (`reached_seq`, advanced when the vehicle is within about 40 m of the next stop of its OWN route).
- Alert only for the upcoming stops on that vehicle's route.
- ETA = remaining route legs, not straight line.
- Expire telemetry older than 15 seconds (mark the vehicle "offline").
- Clear telemetry when a new plan is generated.

**P1-9. Tracker animation is not a tracker.**
It advances one polyline vertex per 900 ms (speed depends on vertex density), loops forever with `% poly.length` (teleports back to start), posts telemetry sequentially, and `stopLiveTracker` leaves trucks and status on screen. It is also called "Live GPS" although it is a client-side simulation.
**Fix:** time-based interpolation along the path using cumulative haversine distance and a configurable speed; stop at the end ("route finished"); clear markers and status on stop; post telemetry in parallel; label it **"Simulated GPS"** unless the data comes from a driver device. Optionally add `driver.html` that posts the phone's real Geolocation to the same endpoint (HTTPS or localhost only; show that limitation in the UI).

**P1-10. Stale UI states.**
After "Clear All Pins" the KPI box still shows the old numbers (verified). It is only rewritten on the OPTIMAL branch. NO_DEMAND, INFEASIBLE, cleared state and errors must reset the KPI box and route list to a proper empty or error state.

**P1-11. No concurrency guard.**
Double-clicking Generate runs two solves mutating shared state.
**Fix:** `threading.Lock` (non-blocking) around optimize; return 409 `"An optimization is already running"`; always release in `finally`. Disable the button and show a spinner on the client.

### P2: things the README, synopsis and panel script claim but the code does not do

| # | Claim | Reality in code | Fix |
|---|---|---|---|
| P2-1 | CVRP with **intermediate renewal** (transfer station) | Trucks always return to the depot; no transfer station exists | Add a `TRANSFER` node (seeded, movable via API and map). Routes start at the depot and end at the transfer station. Add optional reload copies of the transfer node (2 per vehicle, zero-penalty disjunction) and model remaining capacity as "free space" so it resets only at a reload node. Add unloading time (default 10 min) and include it in the shift limit. |
| P2-2 | **Waste streams** influence assignment | `waste_stream` is stored but never used by the solver | Add 3 compartments (WET/DRY/SANITARY): one capacity dimension per stream. Default caps are a configurable split of `vehicle_capacity_kg` (for example 50/35/15 %). Allow optional explicit caps in `OptimizeRequest`. Report per-compartment utilization. |
| P2-3 | **Load-dependent fuel, multi-objective cost** | Fuel is `km x 0.276`; cost is `metres + 2 x seconds` (raw, mixed units) | Normalised weighted cost: distance, time (include service and unloading), fuel, CO2 with weights `w_dist, w_time, w_fuel, w_emis` (defaults 0.4/0.3/0.2/0.1, validated 0..1, not all zero). Report fuel using `0.276 x (1 + 0.15 x load/capacity)` per leg computed AFTER solving (arc costs cannot see live load; say so in a code comment and in the README). Apply the same evaluator to baseline and optimized. |
| P2-4 | **6:00 AM cutoff** | A manual toggle only. `/api/optimize` ignores it although its docstring says it "freezes demand snapshot" | Config `CUTOFF=06:00`, `APP_TZ=Asia/Kolkata`. A background task freezes automatically at the cutoff and copies confirmed stops into a `demand_snapshot`. In `citizen` mode `/api/optimize` uses the snapshot and returns 409 if not frozen. Keep the manual toggle as a demo control. KEEP the existing 403 for citizen edits after freeze. Add `tzdata` to requirements (Windows). |
| P2-5 | **Citizen interface + geotagging** | The "citizen app" is an admin dropdown that lets anyone change any household by guessable numeric id; no registration, no Geolocation API | Add `frontend/citizen.html`: register with name + pin-drop or `navigator.geolocation` (explain the HTTPS/localhost limit), receive a household code, then Yes/No + stream by code. Add `POST /api/households` (validated, snapped, in-area check) and `GET /api/households/{code}`. Keep the old admin dropdown as an "admin override". |
| P2-6 | **Persistence** | `database.py` is dead code (`USE_DATABASE=False`, never imported). State is lost on restart. The DB schema also disagrees with STATE (`service_time_sec` vs `service_time`). | Wire it in: load on startup, write-through on every mutation, save each plan to `optimization_runs`. `DB_PATH` from env. Idempotent migration in `init_db()` using `PRAGMA table_info` (SQLite has NO `ADD COLUMN IF NOT EXISTS`). New columns: `area TEXT`, `active INTEGER NOT NULL DEFAULT 1`, `created_at TEXT` (nullable, set in Python; SQLite rejects `DEFAULT CURRENT_TIMESTAMP` on ADD COLUMN). Convert `active` to bool in API responses. Reconcile the `service_time` field naming. |
| P2-7 | **PostGIS** (in the synopsis) | Project uses SQLite; no spatial database | Do NOT migrate. Add a clearly worded README note: "Prototype uses SQLite; PostGIS is the production path". The team will update the synopsis. If you must bridge, implement snapping and the area check in Python only. |

### P3: engineering hygiene
- **P3-1.** `frontend/app.js` and `style.css` are empty, but the README says logic was "extracted". Really extract the inline CSS and JS into `style.css` and `app.js`, or fix the README.
- **P3-2.** The frontend hard-codes `API = "http://127.0.0.1:8000/api"` and needs two servers. Mount `StaticFiles(directory="../frontend", html=True)` as the LAST route in `main.py`, use a relative `/api` base, and keep CORS. Update the README so it needs one command.
- **P3-3.** The page loads with "Add House Pin" mode ON, so any click creates a pin. Default to a neutral Pan mode.
- **P3-4.** `validate_html.py` is only a string grep. Replace with real tests (Section 7) and delete or repurpose it.
- **P3-5.** Fixed 3-column grid (330px / 1fr / 350px) breaks on small screens; no label/input association; low-contrast small text; `alert()` everywhere.
- **P3-6.** `POST /api/depot` takes query parameters. Add a JSON-body model; keep the query form working.
- **P3-7.** Seeded demo houses and the depot are not snapped to roads; snapping failures are silent. Return `snap_source` and `snap_distance_m` on create.
- **P3-8.** Add `/api/health`. Add `requirements-dev.txt` (pytest, httpx). Add `.gitignore` entries for test databases.

## 3. TARGET BEHAVIOUR FOR THE SOLVER (implement inside `optimizer.py`)

Keep the function names `optimize_collection_routes` and `compute_baseline_metrics` and the existing response fields. Add fields only.

- **Location ids:** 0 depot, 1 transfer station, 2.. stops (confirmed only).
- **Vehicles** start at the depot and end at the transfer station (final unload). The README must say routes end at the transfer station.
- **Capacity as free space** per compartment: cumul starts full, falls at each pickup, and may rise only at reload copies (slack allowed only there). Set the start cumul to full capacity.
- **Time dimension** = travel + service (3 min per stop) + unloading (10 min at the transfer station). End-of-route cumul <= shift - unloading time. Slack 0.
- **Cost:** normalised weighted arc cost (P2-3). Remove the arbitrary 600 s slack. Make solver time limit a request field (`time_limit_s`, 1..60, default 5).
- **Optional visits:** stops get a high drop penalty (reported as unserved); reload copies get penalty 0 and a small positive cost so the solver does not insert useless back-to-back reloads (strip consecutive duplicates when extracting).
- **Pinned OR-Tools is 9.11.4210.** `RoutingModel.ConsiderEmptyRouteCostsForVehicle` does NOT exist in this version. Do not call it. Empty routes are already ignored.
- **Response additions (per stop):** `kind` (`depot|stop|reload|transfer_end`), `leg_km`, `leg_min`, `eta_min` (non-decreasing along the route).
  **Response additions (plan):** `routing_source`, `unserved`, `status` (`OPTIMAL|PARTIAL|NO_DEMAND|INFEASIBLE`), `reduction_vs_all_stops`, `reduction_vs_confirmed_fixed_order`, per-compartment utilization, `stale` flag, `plan_id`, `created_at`.
- **Reference implementation (optional):** if a folder `reference/waste-route-demo` exists in the repo (the previously built tested project), port `routing.solve`, `routing.evaluate_route`, `routing.baseline_routes` from it instead of re-deriving. Adapt the data model (single `waste_stream` + `demand_kg` per stop, so each stop contributes to exactly one compartment). If the folder does not exist, implement from this description.

## 4. DASHBOARD UPGRADE (frontend)

Create `frontend/admin.html` (new dashboard, plus `admin.js`) and keep `index.html` working (Section 5, rule 4). Use vanilla JS and the existing Leaflet. Put all shared styling in `style.css` as CSS custom properties (one brand colour, slate neutrals, semantic colours, spacing and type scale). WCAG AA contrast. Respect `prefers-reduced-motion`.

1. **App shell:** top bar (product name, FROZEN/OPEN badge with cutoff countdown, routing-source badge, tracker state); summary cards; map as the main workspace; collapsible side panel with tabs **Stops / Plan / Routes / Tracker**. Mobile (<= 820 px): map first, bottom tab bar, panel as bottom sheet. No horizontal scroll at 360 px. Call `map.invalidateSize()` whenever the panel collapses or tabs change.
2. **Summary cards (real data only, units shown, loading/empty/error states):** confirmed pickups (with total), pending stops (planned but not yet reached per tracker), active vehicles (plan vs reporting), optimized distance (km) with routing source, estimated fuel and CO2 saved with the label "modelled estimate vs baseline, not a measurement". Show "-" plus the reason when no plan exists.
3. **Map and legend:** depot, transfer station, confirmed, excluded (NO), inactive, planned, served (tracker), unserved, vehicles. Markers must differ by shape or letter AND colour, with tooltips. Optimized routes are thick coloured lines with stop numbers; everything else secondary. Layer toggles and a "fit to data" button. Update layers incrementally keyed by id (no clear-and-redraw on every refresh); keep selection, filters and form state across refreshes.
4. **Manual checkpoint mode:** a prominent **Add checkpoint** toggle (`aria-pressed`, crosshair cursor, banner "Click the map to place a checkpoint. Esc to cancel"). A click drops a draft pin and opens an inline form (code optional, stream, kg prefilled from `/api/config`, area optional). Buttons: Save, Save and add another, Cancel. Select a stop (map or list) to see details; for manual stops allow **Edit**, **Drag to relocate** (saved with PATCH; revert and toast on failure), **Include/Exclude from next plan**, **Delete** (confirm dialog). Citizen-registered households are read-only here except the existing Yes/No override. "Source" = `citizen` when the stop has a household record or `code` registered through `/api/households`, otherwise `manual` (state your rule in code).
5. **Search and filters:** text search (code/name) + status, waste stream (multi), source, area. They filter list AND map. Show "Showing X of Y", Clear filters, empty state. Selecting a row pans the map.
6. **Plan tab:** validated form with units and helper text (vehicles 1..10, capacity kg, shift minutes, optional solver time and weights, compartment split). Inline errors; no request is sent if invalid. Spinner, "Optimizing... up to N s", button disabled; the old plan stays visible and is marked "previous plan" if the new request fails. Show the routing-source banner and the "plan is out of date" badge.
7. **Routes tab:** one collapsible card per vehicle (colour chip, stops, km, min, trips, utilization %, fuel, CO2), then the ordered stops with kind label ("Unload at transfer station" for reloads), stream chips with kg, leg km, ETA minutes, status. Two-way sync with the map (click row flies to stop and highlights; click map stop highlights the row). Per-vehicle show/hide and fit. KPI comparison tables (all-stops static, confirmed fixed order, optimized) and service coverage with the unserved list and reasons. **Export CSV** of the ordered stops (client-side, no dependency).
8. **Tracker tab:** Start/Stop simulated GPS (speed selector), per-vehicle progress ("heading to stop N of M"), alerts per Section 2 P1-8, state indicator `running / stopped / last update Xs ago`. There is no WebSocket in this repo. Use polling of `/api/state` (or a lightweight `/api/tracker/state`) every 1 to 2 s ONLY while the tracker runs.
9. **Feedback:** toasts in an `aria-live` region (errors persistent until closed), skeleton/loading/empty/error states for every data area, "Cannot reach the server" state with Retry. Replace every `alert()`/`confirm()` with a `<dialog>`; destructive actions (Clear all, Delete, Unfreeze) confirm and say exactly what is lost.
10. **Accessibility:** visible focus, labels bound to inputs, `aria-label` on icon buttons, tabs with roles and arrow keys, touch targets >= 44 px, nothing that only the map can do (all actions available from list and forms).

## 5. COMPATIBILITY RULES
1. Keep all existing endpoints and their current success responses (additive fields only): `/api/state`, `/api/checkpoints` (POST, DELETE one, DELETE all), `/api/depot`, `/api/checkpoints/{id}/confirm` (PATCH), `/api/cutoff/toggle`, `/api/optimize`, `/api/tracker/telemetry`.
2. Citizen edits after freeze keep returning **403** with the existing message.
3. New endpoints (all validated, all with tests): `GET /api/config`, `GET /api/health`, `PATCH /api/checkpoints/{id}`, `POST /api/households`, `GET /api/households/{code}`, `POST /api/transfer` (move transfer station), `GET /api/tracker/state`, `POST /api/tracker/reset`, `POST /api/cutoff/auto` (read-only status of the scheduler is enough).
4. `index.html` stays a working, untouched legacy page (do NOT replace its inline `<style>`, which would change its layout). Only apply the P0/P1 fixes to it (XSS escaping, error handling, relative API base, stale-state reset, "Simulated GPS" label). `admin.html` is the new primary dashboard; add a link between them.
5. `main.py` must keep `app.mount("/", StaticFiles(...))` as the LAST statement.

## 6. PHASES (run the app and tests after each; commit after each)
1. **Phase 1:** P0 fixes + validation + 404s + stale-plan handling + `api()` helper + XSS escaping + concurrency lock. Tests for every item.
2. **Phase 2:** P1 fixes: honest KPIs, coverage/unserved, fair baselines, OSRM honesty (`routing_source`, null handling, single matrix, cache, env URL), integer scaling, stream demand config, telemetry rewrite, tracker interpolation, empty/error UI states.
3. **Phase 3:** Solver completion (Section 3): transfer station, renewal, compartments, normalised weights, load-dependent fuel evaluation, timeline fields, cutoff scheduler + snapshot, persistence wiring + migration.
4. **Phase 4:** Citizen pages and new endpoints (households, config, PATCH, transfer, tracker state).
5. **Phase 5:** `admin.html` dashboard (Section 4) and README rewrite so it matches reality (single-command start, honest "limitations" section).
6. **Phase 6:** full test run, static checks, browser smoke tests, final report.

## 7. TESTS (required)
`backend/requirements-dev.txt`: `pytest`, `httpx`. Use FastAPI `TestClient`, `DB_PATH` pointing at a temp file, `USE_OSRM=0`-equivalent (patch `osrm_client`), and a fixture that resets in-memory STATE and the test DB before each test. Set env vars BEFORE importing `main` (or monkeypatch `database.DB_PATH`). PowerShell example:

```powershell
cd backend
$env:DB_PATH = "test_waste.db"
python -m pytest -v
```

Each verified bug needs a regression test (these all failed before the fix):
- `num_vehicles` 0/-1 and capacity -5 return 422 and the process survives; also call `optimize_collection_routes` directly with them and assert `ValueError`.
- Checkpoint validation: lat 999, negative/zero/huge demand, bad stream, bad/duplicate code return 422/409; auto-codes never collide.
- DELETE unknown id returns 404; deleting a stop clears or marks stale `latest_solution`.
- Oversized stop gives `PARTIAL` with it in `unserved`; the rest are routed.
- `service_coverage_pct` equals served/confirmed; utilization before differs from after in at least one scenario by construction of the baseline loads; both reduction percentages present.
- OSRM `null` matrix cell becomes a positive fallback distance, never 0; `routing_source` is present; matrix is fetched once per optimize.
- Changing stream without `demand_kg` recomputes demand from config.
- Telemetry: no alerts for stops of other vehicles or already-reached stops; stale telemetry is marked offline.
- Concurrency: a second concurrent optimize gets 409 and the lock is released after an error.
- Plan invariants: depot first, `transfer_end` last, per-compartment load never exceeds capacity between unloads, `eta_min` non-decreasing, every confirmed stop is either served or listed unserved.
- Cutoff: citizen edit after freeze = 403; `citizen` mode optimize before freeze = 409; the scheduler freezes at the cutoff (monkeypatch the clock).
- Persistence: restart simulation (re-init app state from DB) restores checkpoints; `init_db()` twice is idempotent and old rows get `active = true`.

UI (Playwright, dev-only, optional in CI): serve Leaflet locally if the CDN is blocked; use `state="attached"` when waiting for the Leaflet tile pane; ignore console lines for expected 4xx. Smoke flows: no page errors on `index.html` and `admin.html`; add/edit/exclude/delete a checkpoint; filters change list and markers; Generate shows a spinner and disables the button, then route list, polylines and cards appear; invalid inputs show inline errors and send nothing; XSS payload in a code is rendered as text; 390x844 viewport has no horizontal overflow; keyboard-only add and delete works.

Static checks: `python -m compileall backend`, `node --check` on every JS file, zero browser console errors on all pages.

## 8. FINAL REPORT (required)
Reply with: (1) what you fixed, mapped to the IDs above (P0-1 ... P3-8) and which you did NOT do and why; (2) API additions; (3) files created or changed; (4) the exact commands you ran and their real output summary, and anything you could not run; (5) remaining limitations. Expected honest limitations include: simulator is not real GPS unless a driver page is used; fuel in the solver uses an average-load coefficient while reported fuel is exact; public OSRM is rate-limited; SQLite not PostGIS; no authentication.

## 9. DO NOT
Do not add frameworks or build tooling; do not rewrite the project from scratch; do not hard-code metrics or fake routes; do not call `ConsiderEmptyRouteCostsForVehicle`; do not use `ADD COLUMN IF NOT EXISTS` on SQLite; do not leave `alert()`; do not break `index.html`; do not commit `*.db` files or secrets; do not delete or weaken tests.
