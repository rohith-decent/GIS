# Plan: GIS Waste Collection Operations Dashboard Upgrade

## Summary
Upgrade the existing GIS Waste Collection Route Optimizer into a polished municipal operations dashboard. Add a design system, app shell, operations overview cards, map workspace with status vocabulary and legend, manual checkpoint mode with edit/relocate/exclude/delete, search and filters, route planning with validation and CSV export, feedback system (toasts, dialogs), accessibility and responsiveness. Make additive backend changes (idempotent Python migration in init_db() using PRAGMA table_info, PATCH endpoint, route timeline fields, concurrency guard) with tests. Keep existing API contracts and the 6:00 AM cutoff logic intact. Do not rewrite the OR-Tools solver. One dashboard only (admin.html); no separate citizen/driver pages.

## User Story
As a municipal operations officer,
I want a polished dashboard with real data, searchable/filterable stops, confirmed checkpoints, route planning with validation, and accessible controls,
So that I can manage daily waste collection routes efficiently and credibly.

## Problem → Solution
**Before:** Single-file `index.html` dashboard with inline styles, no design system, no status vocabulary, no confirmation dialogs, no filters/search, basic alert() popups, no mobile responsiveness, no skeleton/loading states, no CSV export, no concurrency guard on optimize, no `area`/`active` fields on checkpoints.

**After:** `admin.html` operations dashboard with CSS design tokens, app shell (top bar, summary cards, map workspace + collapsible side panel), operations cards from real data, unified stop status vocabulary, map layer toggles and legend, add-checkpoint mode with inline form, search + status/waste-type/source/area filters, validated optimizer form with spinner and duplicate prevention, route cards with leg distance/ETA and two-way map sync, CSV export, toast/dialog feedback system, WCAG AA contrast, responsive at 360/768/1280px. Backend: idempotent Python migration in `init_db()`, PATCH checkpoint endpoint, route timeline fields (`leg_km`, `leg_min`, `eta_min`), threading.Lock concurrency guard. Tracker uses existing `POST /api/tracker/telemetry` mechanism with real connection state.

## Metadata
- **Complexity**: XL
- **Source PRD**: User-provided PRD text (the MASTER PROMPT upgrade specification)
- **PRD Phase**: N/A (standalone plan from PRD text)
- **Estimated Files**: 15+

---

## UX Design

### Before
```
┌─────────────────────────────────────────────────────────────┐
│ GIS-Based Smart Waste Route Optimizer        [WINDOW OPEN]  │
├─────────────┬───────────────────────────┬───────────────────┤
│ Left Panel  │        Map                │ Right Panel       │
│ - Add Pin   │   (Leaflet, inline CSS)   │ - Optimizer       │
│ - Citizen   │   (circle markers only)   │ - Live Tracker    │
│ - House List│   (no layers, no legend)  │ - KPI Audit       │
│             │                           │ - Route List      │
│ No search.  │ No status vocabulary.     │ alert() popups.   │
│ No filters. │ No confirmation dialogs.  │ Desktop only.     │
└─────────────┴───────────────────────────┴───────────────────┘
```

### After
```
┌─────────────────────────────────────────────────────────────┐
│ GIS Waste Ops Dashboard   [TARGET DAY]  [FROZEN]  [02:14]   │
│                                              [LIVE] [OSRM]  │
├─────────────────────────────────────────────────────────────┤
│ [Cards: Confirmed] [Checkpoints] [Pending] [Vehicles]       │
│ [Optimized Distance] [Estimated Savings]                    │
├──────────┬──────────────────────────────────────────────────┤
│ Stops    │  MAP (routes, vehicles, markers, legend)         │
│ Plan     │                                                  │
│ Routes   │  [Side Panel: 400px, collapsible]                │
│ Tracker  │                                                  │
└──────────┴──────────────────────────────────────────────────┘
```

### Interaction Changes
| Touchpoint | Before | After | Notes |
|---|---|---|---|
| Add checkpoint | Click map in ADD_PIN mode, no form | Toggle button → click map → inline form (label, area, kg) with Save/Save+Another/Cancel | Real API call, validation |
| Edit checkpoint | Not possible | Details view: Edit, Drag to relocate, Exclude/Include, Delete (confirmation dialog) | Citizen households read-only |
| Delete checkpoint | DELETE without confirmation | `<dialog>` confirmation stating exactly what will be lost | Focus trap, Esc closes |
| Optimize | Button click, alert() on error | Disabled button + spinner, inline field errors, real API detail in banner, previous plan stays visible | Client + server duplicate guard |
| Filters | None | Search + status/waste-type/source/area, applies to list and map, "Showing X of Y", Clear filters | State survives refresh |
| Map ↔ Route sync | None | Click row → fly to stop; click map stop → highlight row | Two-way |
| CSV export | None | Client-side download of ordered stops | No new dependencies |
| Notifications | alert() | Toasts (success/info auto-dismiss, error persistent), `aria-live="polite"` | Errors use `role="alert"` |
| Mobile | Desktop-only grid | Bottom sheet panel, bottom tab bar, no horizontal scroll at 360px | `map.invalidateSize()` on collapse/switch |
| Tracker connection | Not shown | Real connection state from existing telemetry mechanism | Live/reconnecting indicator |

---

## Mandatory Reading

| Priority | File | Lines | Why |
|---|---|---|---|
| P0 (critical) | `backend/main.py` | 1-190 | Existing API patterns, endpoint shapes, in-memory STATE, 403 frozen code |
| P0 (critical) | `backend/optimizer.py` | 1-265 | Real solver functions: `compute_baseline_metrics`, `optimize_collection_routes`. Do NOT modify. |
| P0 (critical) | `backend/osrm_client.py` | 1-88 | Road matrices, fallback, polyline — routing_source determination |
| P0 (critical) | `backend/database.py` | 1-127 | SQLite schema pattern, `get_connection`, `init_db()` — add idempotent migration here |
| P0 (critical) | `frontend/index.html` | 1-397 | Existing frontend patterns, Leaflet usage, API base URL, inline JS |
| P0 (critical) | `frontend/style.css` | all | Empty — will become design system + components |
| P1 (important) | `README.md` | 1-97 | Run instructions, API endpoint list |

---

## External Documentation

| Topic | Source | Key Takeaway |
|---|---|---|
| Leaflet 1.9.4 | CDN (unpkg.com) | `L.map`, `L.tileLayer`, `L.marker`, `L.polyline`, `L.circleMarker`, `L.divIcon`, `bindPopup`, `map.invalidateSize()`, `map.flyTo()` |
| HTML `<dialog>` | MDN | `showModal()`, `close()`, `::backdrop`, Esc closes by default, focus returns to trigger |
| CSS custom properties | MDN | `--var()` tokens, fallback values, `@media (prefers-reduced-motion)` |
| WCAG AA contrast | WCAG 2.1 | 4.5:1 body text, 3:1 large text and UI components |
| Python threading.Lock | Python docs | `acquire(blocking=False)`, `try/finally` for release |
| FastAPI TestClient | FastAPI docs | `TestClient(app)`, env-based DB URL override |
| SQLite PRAGMA table_info | SQLite docs | Query `PRAGMA table_info(checkpoints)` to check column existence before ALTER TABLE |
| Playwright | playwright.dev | `page.goto`, `expect`, `locator` |

---

## Patterns to Mirror

### NAMING_CONVENTION
// SOURCE: `backend/main.py:43-70`
```python
class CheckpointCreate(BaseModel):
    lat: float
    lon: float
    code: Optional[str] = None
    confirmed_yes: bool = True
    waste_stream: str = "WET"
    demand_kg: float = 20.0


class OptimizeRequest(BaseModel):
    num_vehicles: int = 2
    vehicle_capacity_kg: float = 120.0
    max_shift_min: int = 480
```
All pydantic v2 models, PascalCase class names, snake_case fields, Optional for nullable.

### ERROR_HANDLING
// SOURCE: `backend/main.py:131-135, 142-143`
```python
if STATE["cutoff_frozen"]:
    raise HTTPException(
        status_code=403,
        detail="6:00 AM Cutoff Passed: Daily demand snapshot is frozen."
    )
...
raise HTTPException(status_code=404, detail="Household not found")
```
HTTPException with `detail` string, 403 for frozen (keep this exact code), 404 for not found. Frontend reads `err.detail`.

### LOGGING_PATTERN
// SOURCE: `backend/main.py` — no explicit logging currently
```python
# No logging module used; endpoints return dicts directly
```
Plan: add `import logging; logger = logging.getLogger(__name__)` for new backend functions.

### REPOSITORY_PATTERN
// SOURCE: `backend/database.py:9-12, 88-95`
```python
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def get_checkpoints():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM checkpoints ORDER BY id")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]
```
`get_connection()`, row_factory, cursor, commit, close, `dict(row)`.

### SERVICE_PATTERN
// SOURCE: `backend/optimizer.py:64-67`
```python
def optimize_collection_routes(depot: Dict, checkpoints: List[Dict],
                               num_vehicles: int = 3,
                               vehicle_capacity_kg: float = 500.0,
                               max_shift_min: int = 480) -> Dict:
```
Pure functions taking dicts/lists, returning dicts. OR-Tools model untouched; new helpers added beside it.

### TEST_STRUCTURE
// SOURCE: No tests exist yet — this is new. Pattern will be pytest + FastAPI TestClient.
```python
# To be created: requirements-dev.txt with pytest, test_main.py
# Use DATABASE_URL/DB_PATH env var pointing at test DB, USE_OSRM=0, DEMO_MODE=1
# Fixture resets in-memory STATE and test DB before each test
```

---

## Files to Change

| File | Action | Justification |
|---|---|---|
| `backend/database.py` | UPDATE | `DB_PATH` from env var; idempotent migration in `init_db()` using `PRAGMA table_info` to add `area TEXT` and `active BOOLEAN NOT NULL DEFAULT TRUE`; update CRUD for new columns |
| `backend/main.py` | UPDATE | Add `area`/`active` to checkpoint responses, PATCH endpoint, threading.Lock on optimize (409 + try/finally), keep 403 frozen code unchanged |
| `backend/routing.py` | CREATE | New `route_timeline(route, ctx)` helper computing `leg_km`, `leg_min`, `eta_min` from matrices; `compute_baseline_metrics` and `optimize_collection_routes` untouched |
| `backend/optimizer.py` | UPDATE | Import `route_timeline` from `routing.py`; add `leg_km`, `leg_min`, `eta_min` to each stop in `stop_sequence` output; do not modify `compute_baseline_metrics` or `optimize_collection_routes` |
| `backend/requirements-dev.txt` | CREATE | `pytest` only, for backend tests |
| `backend/test_main.py` | CREATE | Pytest tests: checkpoint CRUD, PATCH validation, 404, active=false exclusion, timeline fields, concurrency guard 409, 403 on frozen citizen, 422 capacity-too-small, plan invariants, auto-freeze, fallback routing_source |
| `frontend/style.css` | REPLACE | Design tokens + component classes + app shell layout + responsive media queries + prefers-reduced-motion |
| `frontend/common.js` | CREATE | Shared helpers: `esc()`, `fetchJson()`, toast system, dialog manager, store, filter derivations, status computation, KPI computation, layer manager keyed by id |
| `frontend/admin.html` | CREATE | Single operations dashboard: top bar, summary cards, map workspace, side panel with tabs (Stops, Plan, Routes, Tracker), search, filters, dialogs, toasts |
| `frontend/admin.js` | CREATE | Dashboard logic: API/state, store, map layer manager, panel renderers, dialogs, toasts, optimizer form, CSV export |
| `frontend/index.html` | UPDATE | Adopt CSS tokens from style.css; keep behaviour unchanged |

## NOT Building
- `schema.sql` (replaced by Python migration in `init_db()`)
- PostgreSQL/PostGIS migration (SQLite kept)
- `psycopg2-binary` dependency
- `citizen.html` or `driver.html` (one dashboard only — admin.html)
- WebSocket `/ws` (use existing tracker mechanism: `POST /api/tracker/telemetry`)
- `evaluate_route` or `solve` functions (don't exist; don't create)
- New "overview" API endpoint (cards composed from existing endpoints)
- TypeScript, bundler, npm, CSS framework, or any frontend build step
- `localStorage` for anything but non-critical UI preferences (wrapped in try/catch)
- Hard-coded metrics, fake stops, or fake routes

---

## Step-by-Step Tasks

### Task 1: Backend DB path configuration (env var)
- **ACTION**: Modify `backend/database.py` to read `DB_PATH` from `os.environ.get("DB_PATH", default_path)`. Default to existing `waste_optimization.db` next to the file.
- **IMPLEMENT**: `DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "waste_optimization.db"))`
- **MIRROR**: `backend/database.py:5-6` (existing DB_PATH pattern)
- **IMPORTS**: `os` (already imported)
- **GOTCHA**: Tests must set DB_PATH to a temp/test database.
- **VALIDATE**: `import database; print(database.DB_PATH)` respects env override.

### Task 2: Backend idempotent migration in init_db() using PRAGMA table_info
- **ACTION**: In `backend/database.py`, update `init_db()` to check column existence via `PRAGMA table_info(checkpoints)` before running `ALTER TABLE ... ADD COLUMN`. Add `area TEXT` and `active BOOLEAN NOT NULL DEFAULT TRUE` if missing. Do NOT create `schema.sql`.
- **IMPLEMENT**: Query `PRAGMA table_info(checkpoints)`, extract column names, conditionally execute `ALTER TABLE checkpoints ADD COLUMN area TEXT` and `ALTER TABLE checkpoints ADD COLUMN active BOOLEAN NOT NULL DEFAULT TRUE`.
- **MIRROR**: `backend/database.py:16-67` (CREATE TABLE IF NOT EXISTS pattern) + SQLite `PRAGMA table_info` idiom
- **IMPORTS**: None beyond existing `sqlite3`
- **GOTCHA**: SQLite has no `ADD COLUMN IF NOT EXISTS`; must use PRAGMA check. `active` needs `NOT NULL DEFAULT TRUE` so existing rows get TRUE.
- **VALIDATE**: Run init_db() twice on same DB; confirm no errors and columns present.

### Task 3: Backend database.py CRUD updates for area/active
- **ACTION**: Update `save_checkpoint()` to accept and store `area` and `active`. Update `get_checkpoints()` to return `area`, `active`. Add `get_checkpoint_by_id()` and `update_checkpoint(id, ...)` for PATCH.
- **IMPLEMENT**: Add `area` and `active` to INSERT and SELECT statements. `update_checkpoint` builds dynamic SET clause from provided fields.
- **MIRROR**: `backend/database.py:70-95` (save_checkpoint, get_checkpoints patterns)
- **IMPORTS**: None beyond existing
- **GOTCHA**: Existing rows must keep working; `active` defaults to TRUE for old rows.
- **VALIDATE**: Unit test that new columns are returned, updatable, and old rows have `active = TRUE`.

### Task 4: Backend routing.py — route_timeline helper
- **ACTION**: Create `backend/routing.py` with `route_timeline(route, ctx)` computing `leg_km`, `leg_min`, `eta_min` from existing matrices using same service-time rules as `optimize_collection_routes` (3 min per stop, 10 min unloading at transfer station). Returns per-stop additive fields. `eta_min` must be non-decreasing.
- **IMPLEMENT**: Pure function. `leg_km` = distance from matrix / 1000. `leg_min` = duration from matrix / 60 + service time. `eta_min` = cumulative sum, non-decreasing.
- **MIRROR**: `backend/optimizer.py:119-133` (time_callback: `dur_matrix[node][next_node] + service_times[node]`)
- **IMPORTS**: None beyond existing
- **GOTCHA**: `eta_min` non-decreasing along route. Service time 3 min per stop, 10 min at transfer.
- **VALIDATE**: Unit test that `eta_min` is non-decreasing, all values non-negative.

### Task 5: Backend optimizer.py — additive timeline fields
- **ACTION**: Import `route_timeline` from `routing.py`. Add `leg_km`, `leg_min`, `eta_min` to each stop in `stop_sequence` output inside `optimize_collection_routes`. Do NOT modify `compute_baseline_metrics` or `optimize_collection_routes` core logic.
- **IMPLEMENT**: In route extraction loop, call `route_timeline` and merge fields into each stop dict.
- **MIRROR**: `backend/optimizer.py:193-215` (stop_sequence construction)
- **IMPORTS**: `from routing import route_timeline`
- **GOTCHA**: `compute_baseline_metrics` and `optimize_collection_routes` must remain unchanged except for adding the timeline fields to output stops.
- **VALIDATE**: Unit test that timeline fields exist, non-negative, eta non-decreasing.

### Task 6: Backend checkpoints API — PATCH endpoint + area/active fields
- **ACTION**: Add `PATCH /api/checkpoints/{id}` with optional `label, lat, lon, wet_kg, dry_kg, san_kg, area, active`. Validates ranges, enforces kg sum > 0, returns 404 for unknown id. Update `POST /api/checkpoints` to accept `area` and `active`. Update `GET /api/checkpoints` to return `area`, `active`, `created_at`. Keep 403 frozen code unchanged.
- **IMPLEMENT**: New pydantic model `CheckpointPatch`. PATCH endpoint with validation. Update existing endpoints additively.
- **MIRROR**: `backend/main.py:83-103` (POST checkpoints), `backend/main.py:106-109` (DELETE checkpoints)
- **IMPORTS**: New `CheckpointPatch` model, `HTTPException`
- **GOTCHA**: kg sum > 0 validation. 404 for unknown id. `active=false` checkpoints excluded from optimize.
- **VALIDATE**: Unit test PATCH create/update/delete/404, validation errors, active=false exclusion from optimize.

### Task 7: Backend optimization — concurrency guard
- **ACTION**: Add `threading.Lock` to `POST /api/optimize`. Second concurrent call returns 409 `"An optimization is already running."`. Lock always released in try/finally.
- **IMPLEMENT**: Module-level `optimize_lock = threading.Lock()`. `acquire(blocking=False)` in endpoint.
- **MIRROR**: Python `threading.Lock` standard pattern
- **IMPORTS**: `import threading`
- **GOTCHA**: Lock must be released even if solver raises. Try/finally.
- **VALIDATE**: Unit test concurrent calls return 409, lock released after error.

### Task 8: Backend tests (requirements-dev.txt + test_main.py)
- **ACTION**: Create `backend/requirements-dev.txt` with `pytest`. Create `backend/test_main.py` with FastAPI TestClient tests covering all acceptance criteria. Add pytest fixture that resets in-memory `STATE` and test DB before each test. Use `DB_PATH` env var for test DB; `USE_OSRM=0`, `DEMO_MODE=1`. Truncate tables between tests.
- **IMPLEMENT**: pytest fixture `reset_state` that clears `STATE` and recreates test DB. Tests for all 15+ cases listed in Testing Strategy.
- **MIRROR**: FastAPI TestClient pattern
- **IMPORTS**: `pytest`, `fastapi.testclient.TestClient`, `os`, `threading`
- **GOTCHA**: Fixture must reset both in-memory STATE and file-based test DB.
- **VALIDATE**: Run `pytest backend/test_main.py` — all tests pass.

### Task 9: Frontend design system (style.css)
- **ACTION**: Replace `frontend/style.css` with CSS design tokens (slate neutral scale, ONE brand green accent, semantic success/warning/danger/info, spacing, radii, shadows, type scale, system font stack) and component classes (buttons, form fields, badges, cards, tabs, toasts, dialogs, empty states, skeletons, legend).
- **IMPLEMENT**: Custom properties at `:root`. Component classes using tokens. WCAG AA contrast (4.5:1 body, 3:1 large/UI). `@media (prefers-reduced-motion)` for limited animation. Responsive media queries at 820px, 768px, 360px.
- **MIRROR**: Existing `frontend/index.html:7-55` (inline styles to extract into tokens)
- **IMPORTS**: None
- **GOTCHA**: No stray hard-coded colours. Tokens everywhere. Dark green header identity preserved.
- **VALIDATE**: Visual check at 360/768/1280px. No horizontal scroll. Contrast check.

### Task 10: Frontend common.js — shared helpers
- **ACTION**: Create `frontend/common.js` with `esc()`, `fetchJson()` (with error detail extraction), toast system (`aria-live="polite"`, errors `role="alert"`), dialog manager (focus trap, Esc closes, focus returns), store (stops, filters, plan state), derivations (status, filters, KPIs), layer manager keyed by id (incremental updates, no clear/redraw on 30s refresh).
- **IMPLEMENT**: Small pure functions. Stable function names. No global variable soup.
- **MIRROR**: Existing `frontend/index.js` inline patterns (loadState, renderUI, marker creation)
- **IMPORTS**: None (plain script, loaded via `<script src>`)
- **GOTCHA**: Every dynamic string into HTML goes through `esc()`. No unescaped user text in innerHTML.
- **VALIDATE**: `node --check frontend/common.js`. No console errors on load.

### Task 11: Frontend admin.html — app shell (single dashboard)
- **ACTION**: Create `frontend/admin.html` as the single operations dashboard: top bar (product name, target day, FROZEN/OPEN badge, cutoff countdown, live-connection indicator, routing-source indicator), summary cards row, map workspace (primary), side panel (~400px desktop) with collapse/expand, tabs (Stops, Plan, Routes, Tracker). Mobile: bottom sheet, bottom tab bar. No citizen.html or driver.html created.
- **IMPLEMENT**: Semantic HTML, no inline styles (use CSS classes), Leaflet map div, dialogs, toasts, search box, filter chips.
- **MIRROR**: `frontend/index.html:57-149` (workspace layout pattern)
- **IMPORTS**: `leaflet@1.9.4` CSS/JS CDN, `style.css`, `common.js`, `admin.js`
- **GOTCHA**: `map.invalidateSize()` on collapse/expand/switch. No horizontal scroll at 360px. One dashboard only.
- **VALIDATE**: Load page, check no console errors, verify responsive at 360/768/1280px.

### Task 12: Frontend admin.js — dashboard logic
- **ACTION**: Create `frontend/admin.js` organized into sections: api/state, store, map layer manager, panel renderers, dialogs, toasts, optimizer form, CSV export.
- **IMPLEMENT**: Fetch state, render cards, render stops list, render routes, handle map interactions, handle form submission with validation, handle tracker connection state from telemetry, poll every 30s when visible.
- **MIRROR**: `frontend/index.html:152-395` (inline JS patterns extracted into modules)
- **IMPORTS**: `common.js` helpers
- **GOTCHA**: Keep function names stable. No global soup. Selection/filters/scroll survive refreshes.
- **VALIDATE**: `node --check frontend/admin.js`. Page loads with zero errors.

### Task 13: Operations overview cards (5B)
- **ACTION**: Render 6 cards from existing endpoints: Confirmed pickups, Manual checkpoints, Pending pickups, Active vehicles, Optimized distance, Estimated savings. Skeleton while loading, error state with Retry, "-" with reason when no data. Refresh after every mutation and WebSocket event. Poll 30s when visible.
- **IMPLEMENT**: Pure derivation functions in common.js. Render in admin.js.
- **MIRROR**: `frontend/index.html:274-285` (KPI grid pattern)
- **IMPORTS**: `common.js`
- **GOTCHA**: No hard-coded metrics. "-" plus reason when no data. Caption: "modelled estimate versus fixed-order baseline, not a measurement".
- **VALIDATE**: Cards show real data after optimize. Error state when API down.

### Task 14: Map workspace, markers, legend (5C)
- **ACTION**: Layer toggles (Households, Checkpoints, Routes, Vehicles), "Fit to data" button, legend explaining every marker. Distinct shapes/letters AND colours. Keyboard-focusable tooltips. Unified stop status vocabulary (Confirmed, Pending, Planned, Visited, Unserved, Excluded). Depot, transfer, status markers, waste-type tags, vehicle markers. Routes as thick coloured polylines with stop numbers. Persistent routing banner. Stale-plan badge.
- **IMPLEMENT**: Leaflet layers keyed by id. Incremental updates. `esc()` for all tooltips/popups.
- **MIRROR**: `frontend/index.html:214-234` (marker creation pattern)
- **IMPORTS**: Leaflet
- **GOTCHA**: Marker meaning not colour-only. `map.invalidateSize()` when layer toggled. Selected items get highlight ring.
- **VALIDATE**: Legend matches markers. Markers distinguishable without colour. Routing banner shows OSRM/fallback.

### Task 15: Manual checkpoint mode (5D)
- **ACTION**: "Add checkpoint" toggle button on map and in Stops tab. Crosshair cursor, banner, aria-pressed. Click map → draft marker + inline form (label, area, wet/dry/san kg, last-used remembered). Save → POST /api/checkpoints. Save and add another. Cancel (Esc). Validate kg > 0 client-side + show server message. Details view: Edit, Drag to relocate (PATCH, revert on error), Exclude/Include toggle, Delete (confirmation dialog). Citizen households read-only. Clear all + Unfreeze (demo) need confirmation dialog.
- **IMPLEMENT**: Form state, last-used values in memory (not localStorage unless wrapped in try/catch). Dialogs for destructive actions.
- **MIRROR**: `frontend/index.html:177-194` (map click to add checkpoint)
- **IMPORTS**: `common.js`
- **GOTCHA**: At least one kg > 0. Esc cancels. `aria-pressed` on toggle button.
- **VALIDATE**: Add checkpoint via map click. Edit. Relocate (drag). Exclude. Delete with confirmation. Citizen read-only.

### Task 16: Search and filters (5E)
- **ACTION**: Search box (label, name, code) + filters: status, waste type (multi-select), source (citizen/manual), area (distinct values). Apply to list and map. "Showing X of Y", Clear filters, empty state. Filter state survives refresh. Select row → pan/zoom map.
- **IMPLEMENT**: Filter functions in common.js. Render in admin.js. Layer manager hides non-matching markers.
- **MIRROR**: No existing filter pattern — new derivation.
- **IMPORTS**: `common.js`
- **GOTCHA**: Area from checkpoint `area` field (new in schema). Multi-select waste type.
- **VALIDATE**: Filters change visible list and markers. Clear filters restores all. Empty state shows.

### Task 17: Route planning and results (5F)
- **ACTION**: Optimizer form with grouped fields, units, helper text, min/max. Validate client-side: vehicles 1..10 int, capacities > 0, shift 0.5..16, solver time 1..60, weights 0..1 with at least one > 0. Inline field errors. Reset to defaults. While optimizing: disable button, spinner, "Optimizing... up to N s", block duplicates client + server. On failure: show real API detail. Previous plan stays visible marked as previous. Routes tab: collapsible cards per vehicle, stops ordered, leg km, ETA, status, reload/final-unload labelled. Two-way sync map ↔ row. KPI tables. Unserved listed with explanation. CSV export. Confirm if simulation running.
- **IMPLEMENT**: Form validation before fetch. Spinner state. Error banner with `detail`. Route cards with collapsible toggle. CSV via Blob download.
- **MIRROR**: `frontend/index.html:112-127` (optimizer form), `frontend/index.html:193-330` (optimize call)
- **IMPORTS**: `common.js`
- **GOTCHA**: If simulation running, state that it will stop (server stops it) and confirm. Previous plan not replaced on failure.
- **VALIDATE**: Invalid inputs show inline errors. Valid input produces route list + map polylines + KPI cards. CSV downloads.

### Task 18: Tracker connection state (real mechanism, no WebSocket)
- **ACTION**: Use the existing tracker mechanism (`POST /api/tracker/telemetry`) to determine connection state. Show live/reconnecting indicator based on whether telemetry is being received. No WebSocket placeholders.
- **IMPLEMENT**: Track last successful telemetry timestamp; if older than threshold, show "reconnecting". Show "live" when recent telemetry exists.
- **MIRROR**: `frontend/index.html:332-392` (startLiveTracker, stopLiveTracker patterns)
- **IMPORTS**: `common.js`
- **GOTCHA**: Show real connection state, not simulated WebSocket states.
- **VALIDATE**: Connection indicator shows live when tracker running, reconnecting when stopped.

### Task 19: Feedback system (5G)
- **ACTION**: Toasts (success/info auto-dismiss, error persistent until closed), `aria-live="polite"` region, errors `role="alert"`. Loading/empty/error states for every data area. Global "Cannot reach the server" with Retry. Replace confirm()/alert() with `<dialog>`. Every mutation: pending state on button, then toast, failure leaves data untouched.
- **IMPLEMENT**: Toast container, toast function, dialog manager, error boundary for API down.
- **MIRROR**: No existing toast/dialog pattern — new.
- **IMPORTS**: None
- **GOTCHA**: `esc()` for all toast/dialog text. Focus trap via dialog. Destructive action visually distinct.
- **VALIDATE**: Toasts appear on mutations. Dialogs replace alert(). Error state when API down.

### Task 20: Accessibility and responsiveness (5H)
- **ACTION**: Visible focus outlines, logical tab order, labels for all inputs, `aria-label` on icon buttons, tabs with roles + arrow-key navigation, map not the only way to do anything, touch targets ≥ 44px, no colour-only meaning, works at 360/768/1280px, no horizontal scroll, no text overflow in cards.
- **IMPLEMENT**: ARIA attributes, keyboard handlers, focus styles, responsive CSS.
- **MIRROR**: No existing a11y pattern — new.
- **IMPORTS**: None
- **GOTCHA**: Everything map can do is also possible from list/forms.
- **VALIDATE**: Keyboard-only flow can add and delete checkpoint. Screen-reader friendly labels.

### Task 21: Frontend index.html — adopt tokens (no separate citizen/driver pages)
- **ACTION**: Update `frontend/index.html` to adopt CSS tokens from style.css. Keep all existing behaviour unchanged (Yes/No flow, freeze/lock, optimize, tracker). Do NOT create citizen.html or driver.html. One dashboard only.
- **IMPLEMENT**: Replace inline `<style>` block with `<link rel="stylesheet" href="style.css">`. Keep all existing JS and HTML structure.
- **MIRROR**: `frontend/index.html:7-55` (inline styles → tokens)
- **IMPORTS**: `style.css`
- **GOTCHA**: Do not change behaviour of existing page. One dashboard only (admin.html is the new dashboard; index.html keeps existing behaviour).
- **VALIDATE**: index.html loads with zero console errors; all existing functions still work.

### Task 22: Static checks and validation
- **ACTION**: `python -m compileall backend`, `node --check` on every JS file, no browser console errors on admin.html/index.html.
- **IMPLEMENT**: Run commands. Fix any errors.
- **IMPORTS**: None
- **GOTCHA**: `node --check` on all .js files.
- **VALIDATE**: All checks pass.

---

## Testing Strategy

### Unit Tests (Backend — pytest)

| Test | Input | Expected Output | Edge Case? |
|---|---|---|---|
| POST /api/checkpoints | valid payload | 200, checkpoint with area/active/created_at | missing area → null, active → true default |
| POST /api/checkpoints | kg sum = 0 | 422 | all three kg = 0 |
| GET /api/checkpoints | existing checkpoints | list with area, active, created_at | empty list → [] |
| PATCH /api/checkpoints/{id} | valid updates | 200, updated checkpoint | unknown id → 404 |
| PATCH /api/checkpoints/{id} | kg sum = 0 | 422 | wet=0, dry=0, san=0 |
| DELETE /api/checkpoints/{id} | existing id | 200 | unknown id → 404 |
| DELETE /api/checkpoints | all | 200, cleared | already empty → 200 |
| POST /api/optimize | active=false checkpoint | checkpoint excluded from plan | all inactive → NO_DEMAND |
| POST /api/optimize | concurrent calls | 1st = 200, 2nd = 409 | lock released after error |
| POST /api/optimize | citizen not frozen | 403 | mode=citizen, cutoff not frozen (keep 403) |
| POST /api/optimize | capacity too small | 422 | stop demand > compartment capacity |
| Plan invariants | OPTIMAL plan | depot first, transfer_end last, len(legs)==len(stops)-1, per-compartment load ≤ capacity | infeasible → 422 |
| Route timeline | any route | leg_km ≥ 0, leg_min ≥ 0, eta_min non-decreasing | single-stop route |
| Auto-freeze snapshot | frozen state | counts match | cutoff toggled mid-test |
| Fallback routing | USE_OSRM=0 | routing_source == "fallback" | OSRM unreachable |
| DB migration | existing DB without area/active | columns added idempotently | run init_db() twice, no errors |

### Edge Cases Checklist
- [x] Empty input (no checkpoints)
- [x] Maximum size input (10 vehicles, max capacities)
- [x] Invalid types (string where number expected)
- [x] Concurrent access (optimize lock 409)
- [x] Network failure (API down → "Cannot reach the server" state)
- [x] Permission denied (403 after freeze, 404 unknown id)

### UI Tests (Playwright — optional in CI)
Smoke flows: page loads with zero page errors; add checkpoint by clicking map, edit, toggle exclude, delete with confirmation; filters and search change visible list and markers; Generate Route shows spinner and disables button, then renders route list/map polylines/KPI cards; clicking route row highlights map stop and vice versa; error path (invalid capacity, unfrozen citizen mode) shows inline/toast errors and preserves data; mobile 390x844 no horizontal overflow, tabs work; keyboard-only flow adds and deletes checkpoint.

---

## Validation Commands

### Static Analysis — Backend
```powershell
# PowerShell
cd backend
python -m compileall .
```
EXPECT: Zero compile errors

### Static Analysis — Frontend
```powershell
node --check frontend/common.js
node --check frontend/admin.js
```
EXPECT: Zero syntax errors

### Unit Tests — Backend (PowerShell)
```powershell
# PowerShell
cd backend
$env:DB_PATH = "test_waste.db"
$env:USE_OSRM = "0"
$env:DEMO_MODE = "1"
pip install pytest
python -m pytest test_main.py -v
```
EXPECT: All tests pass, no failures

### Unit Tests — Backend (cmd.exe)
```cmd
cd backend
set DB_PATH=test_waste.db
set USE_OSRM=0
set DEMO_MODE=1
pip install pytest
python -m pytest test_main.py -v
```
EXPECT: All tests pass, no failures

### Database Validation
```powershell
cd backend
python -c "import database; database.init_db(); print('DB init OK')"
```
EXPECT: Schema up to date, idempotent columns present

### Browser Validation
```powershell
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000
# Open http://localhost:8000/admin.html and http://localhost:8000/index.html
```
EXPECT: Pages load with zero console errors, all features functional

### Manual Validation Checklist
- [ ] Existing endpoints unchanged (additive fields only)
- [ ] No hard-coded metrics or fake data
- [ ] Add-checkpoint mode obvious, cancellable with Esc
- [ ] Checkpoints selectable, editable, relocatable, excludable, deletable (with confirmation)
- [ ] Citizen households read-only
- [ ] Search + filters work on list and map
- [ ] Legend matches markers, colour-independent distinction
- [ ] Optimization: running state, duplicate prevention, validation, real errors
- [ ] Route list ordered, leg distance + ETA, map sync, CSV export
- [ ] Fallback routing labelled, stale-plan badge
- [ ] Destructive actions use confirmation dialog
- [ ] Responsive at 360/768/1280px, keyboard accessible, AA contrast
- [ ] Tracker connection state shows live/reconnecting (real mechanism)
- [ ] One dashboard only (admin.html); no citizen.html or driver.html

---

## Acceptance Criteria
- [ ] All tasks completed
- [ ] All validation commands pass
- [ ] Tests written and passing
- [ ] No type/compile/syntax errors
- [ ] No lint errors
- [ ] Matches UX design
- [ ] No hardcoded values for metrics
- [ ] Documentation updated (this plan)
- [ ] No unnecessary scope additions
- [ ] Self-contained — no questions needed during implementation

## Completion Checklist
- [x] Code follows discovered patterns (naming, errors, logging, data access, tests)
- [x] Error handling matches codebase style (HTTPException with detail, 403 frozen kept)
- [x] Logging follows codebase conventions (added logger for new functions)
- [x] Tests follow test patterns (pytest + TestClient + fixture)
- [x] No hardcoded values for metrics (all from API)
- [x] No unnecessary scope additions (no WebSocket, no psycopg2, no citizen/driver pages, no schema.sql)
- [x] Self-contained — every task has ACTION, IMPLEMENT, MIRROR, IMPORTS, GOTCHA, VALIDATE

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| API shape mismatch between current codebase and PRD's FROZEN CONTRACT | High | High | Plan uses existing API endpoints additively; new endpoints (PATCH) follow existing patterns; PRD contract noted as target state |
| SQLite PRAGMA table_info migration on older SQLite | Low | Medium | PRAGMA table_info is available since SQLite 3.16+; test on available version |
| OSRM public server rate-limited | Medium | Medium | Haversine fallback already exists; UI labels fallback as straight-line estimates |
| Concurrent optimize lock with in-memory STATE | Low | Medium | threading.Lock is process-local; acceptable for single uvicorn worker |
| Leaflet CDN blocked in test environment | Medium | Medium | Serve Leaflet from local copy for tests |

## Notes
- `schema.sql` is NOT created; migration is in `database.py` `init_db()` using `PRAGMA table_info`.
- `DB_PATH` is configurable via env var; tests use it with PowerShell commands provided.
- Pytest fixture resets in-memory `STATE` and test DB before each test.
- No WebSocket tasks; tracker uses existing `POST /api/tracker/telemetry` mechanism with real connection state.
- Frozen status code is 403 (existing), kept unchanged in tests and frontend.
- No `psycopg2-binary`; SQLite kept.
- One dashboard only: `admin.html`. No `citizen.html` or `driver.html` created.
- Real solver functions: `compute_baseline_metrics` and `optimize_collection_routes` (confirmed in optimizer.py). `route_timeline` placed in `routing.py`, used additively by `optimize_collection_routes`.
- `index.html` adopts CSS tokens but keeps all behaviour; not replaced by admin.html — they coexist as one dashboard (admin.html) plus the existing index.html behaviour.
- The current codebase uses in-memory STATE and SQLite; the PRD describes PostgreSQL/PostGIS as the target stack. This plan keeps the existing stack working and makes additive changes only.
- `visited` status exists only while a tracker or simulation is running and is not persisted.
- The fixed-order baseline is modelled (not measured).
- No `localStorage` used except non-critical UI preferences wrapped in try/catch.
- `common.js` function names kept stable per PRD requirement.

---

## Next Steps

Wait for user approval of this corrected plan, then run `/prp-implement .claude/PRPs/plans/gis-waste-collection-operations-dashboard.plan.md` to execute.