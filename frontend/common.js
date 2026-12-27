/**
 * common.js — Shared helpers for the GIS Waste Operations Dashboard.
 *
 * Plain script (no modules, no bundler). Stable function names.
 * Small pure functions. No global variable soup.
 * Every dynamic string inserted into HTML passes through esc().
 */

// ---------------------------------------------------------------------------
// esc() — HTML escaping (prevents XSS from user-generated text)
// ---------------------------------------------------------------------------

/**
 * Escape a string for safe insertion into HTML via innerHTML / textContent.
 * @param {string} unsafe - The raw string to escape.
 * @returns {string} The escaped string.
 */
function esc(unsafe) {
  if (unsafe == null) return "";
  return String(unsafe)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

// Expose globally for inline HTML handlers
window.esc = esc;

// ---------------------------------------------------------------------------
// fetchJson() — Fetch wrapper that extracts API error `detail`
// ---------------------------------------------------------------------------

/**
 * Fetch JSON from the API, throwing an error with the server's `detail`
 * message when the response is not OK.
 * @param {string} url - Full URL to fetch.
 * @param {object} opts - Fetch options (method, headers, body).
 * @returns {Promise<object>} Parsed JSON body.
 * @throws {object} {status, detail} when response is not OK.
 */
async function fetchJson(url, opts = {}) {
  const headers = { "Content-Type": "application/json", ...opts.headers };
  const res = await fetch(url, { ...opts, headers });
  if (res.status === 204) return null;

  let body = null;
  let detail = `HTTP ${res.status}`;
  try {
    body = await res.json();
    if (body && typeof body === "object") {
      let d = body.detail || body.message || detail;
      if (Array.isArray(d)) {
        d = d.map((item) => item.msg || JSON.stringify(item)).join("; ");
      }
      detail = String(d);
    }
  } catch (_) {
    detail = res.statusText || detail;
  }

  if (!res.ok) {
    const err = new Error(detail);
    err.status = res.status;
    err.detail = detail;
    throw err;
  }
  return body;
}

const API_BASE =
  (window.location.port === "5500" || window.location.protocol === "file:")
    ? "http://127.0.0.1:8000/api"
    : "/api";
window.API_BASE = API_BASE;

/**
 * Call a relative API path.
 * @param {string} path - Relative path, e.g. "/api/checkpoints".
 * @param {object} opts - Fetch options.
 * @returns {Promise<object>}
 */
async function api(path, opts = {}) {
  return fetchJson(`${API_BASE}${path}`, opts);
}

window.fetchJson = fetchJson;
window.api = api;

// ---------------------------------------------------------------------------
// Toast system — aria-live="polite", errors use role="alert"
// ---------------------------------------------------------------------------

let toastContainer = null;

function ensureToastContainer() {
  if (toastContainer) return toastContainer;
  const el = document.createElement("div");
  el.id = "toast-container";
  el.setAttribute("aria-live", "polite");
  el.setAttribute("aria-atomic", "true");
  el.className = "toast-container";
  document.body.appendChild(el);
  toastContainer = el;
  return el;
}

function typeIcon(type) {
  switch (type) {
    case "success": return "✓";
    case "error":   return "✕";
    case "info":    return "ℹ";
    default:        return "ℹ";
  }
}

/**
 * Show a toast notification.
 * @param {string} message - Toast text (will be escaped).
 * @param {string} type - "success" | "error" | "info".
 * @param {number} durationMs - Auto-dismiss ms (0 = persistent).
 * @returns {HTMLElement} The toast element.
 */
function toast(message, type = "info", durationMs = 4000) {
  const container = ensureToastContainer();
  const el = document.createElement("div");
  el.className = `toast toast-${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.innerHTML = `<span class="toast-icon">${typeIcon(type)}</span><span>${esc(message)}</span>`;
  container.appendChild(el);

  if (durationMs > 0) {
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 300);
    }, durationMs);
  }
  return el;
}

window.toast = toast;

// ---------------------------------------------------------------------------
// Dialog manager — <dialog> focus trap, Esc closes, focus returns to trigger
// ---------------------------------------------------------------------------

/**
 * Open a modal dialog. Traps focus inside, closes on Esc, returns focus to
 * the trigger element when closed.
 * @param {HTMLDialogElement} dialogEl - The <dialog> element.
 * @param {HTMLElement} triggerEl - The element that triggered the dialog.
 * @param {Function} onClose - Optional callback after dialog closes.
 * @returns {Object} { close }
 */
function openDialog(dialogEl, triggerEl = null, onClose = null) {
  if (!dialogEl) return;
  const previousFocus = document.activeElement;
  const focusable = dialogEl.querySelector(
    "button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"
  );
  const firstFocusable = focusable || dialogEl;

  dialogEl.showModal();

  const trap = (e) => {
    if (!dialogEl.contains(e.target)) {
      e.preventDefault();
      firstFocusable.focus();
    }
  };
  document.addEventListener("focus", trap, true);

  const onKey = (e) => {
    if (e.key === "Escape") closeDialog(dialogEl, triggerEl || previousFocus, onClose);
  };
  dialogEl.addEventListener("keydown", onKey);

  const cleanup = () => {
    document.removeEventListener("focus", trap, true);
    dialogEl.removeEventListener("keydown", onKey);
    if (triggerEl) triggerEl.focus();
    else if (previousFocus) previousFocus.focus();
    if (onClose) onClose();
  };
  dialogEl.addEventListener("close", cleanup, { once: true });

  firstFocusable.focus();
  return { close: () => closeDialog(dialogEl, triggerEl || previousFocus, onClose) };
}

function closeDialog(dialogEl, returnFocusEl = null, onClose = null) {
  if (!dialogEl || !dialogEl.open) return;
  dialogEl.close();
  if (returnFocusEl) returnFocusEl.focus();
  if (onClose) onClose();
}

/**
 * Confirm dialog: destructive action visually distinct.
 * @param {string} message - Confirmation message (escaped).
 * @param {Function} onConfirm - Callback when user confirms.
 * @param {Object} opts - {confirmLabel, cancelLabel, triggerEl, destructive}
 */
function confirmDialog(message, onConfirm, opts = {}) {
  const {
    confirmLabel = "Delete",
    cancelLabel = "Cancel",
    triggerEl = null,
    destructive = true,
  } = opts;

  const existing = document.getElementById("confirm-dialog");
  if (existing) existing.remove();

  const dlg = document.createElement("dialog");
  dlg.id = "confirm-dialog";
  dlg.innerHTML = `
    <div class="dialog-header">
      <h2>Confirm action</h2>
      <button class="dialog-close" aria-label="Close">×</button>
    </div>
    <div class="dialog-body">${esc(message)}</div>
    <div class="dialog-footer">
      <button class="btn btn-ghost" id="confirm-cancel">${esc(cancelLabel)}</button>
      <button class="btn ${destructive ? "btn-danger" : "btn-primary"}" id="confirm-ok">${esc(confirmLabel)}</button>
    </div>
  `;
  document.body.appendChild(dlg);

  const okBtn = dlg.querySelector("#confirm-ok");
  const cancelBtn = dlg.querySelector("#confirm-cancel");
  const closeBtn = dlg.querySelector(".dialog-close");

  const cleanup = () => {
    okBtn.removeEventListener("click", onOk);
    cancelBtn.removeEventListener("click", onCancel);
    closeBtn.removeEventListener("click", onClose2);
    if (dlg.parentNode) dlg.remove();
  };

  const onOk = () => {
    closeDialog(dlg, triggerEl, () => {
      cleanup();
      if (onConfirm) onConfirm();
    });
  };
  const onCancel = () => {
    closeDialog(dlg, triggerEl, cleanup);
  };
  const onClose2 = () => {
    closeDialog(dlg, triggerEl, cleanup);
  };

  okBtn.addEventListener("click", onOk);
  cancelBtn.addEventListener("click", onCancel);
  closeBtn.addEventListener("click", onClose2);

  openDialog(dlg, triggerEl);
}

window.openDialog = openDialog;
window.closeDialog = closeDialog;
window.confirmDialog = confirmDialog;

// ---------------------------------------------------------------------------
// Store — stops, filters, plan state
// ---------------------------------------------------------------------------

/**
 * Application store. All derived state is computed from this.
 */
const store = {
  state: null,
  plan: null,
  previousPlan: null,
  checkpoints: [],
  facilities: { depot: null, transfer: null },
  liveTelemetry: {},
  trackerConnected: false,

  filters: {
    search: "",
    status: [],
    wasteType: [],
    source: [],
    area: [],
  },
  selectedStopId: null,
  selectedVehicleId: null,
  optimizing: false,
  error: null,
  mapLayers: {
    households: true,
    checkpoints: true,
    routes: true,
    vehicles: true,
  },
  lastUsedCheckpoint: { label: "", area: "", wet_kg: "", dry_kg: "", san_kg: "" },

  stops: [],
  filteredStopIds: new Set(),
  kpis: {},
};

window.store = store;

/**
 * Normalise a backend optimization result into the unified plan shape used
 * by the dashboard.
 * @param {object|null} rawPlan
 * @returns {object|null}
 */
function normalizePlan(rawPlan) {
  if (!rawPlan) return null;
  const routes = rawPlan.vehicles || rawPlan.routes || [];
  const kpis = rawPlan.kpis || rawPlan.metrics || {};
  const vehicles = routes.map((r) => {
    const stops = r.stops || r.stop_sequence || [];
    return {
      vehicle: r.vehicle || r.vehicle_id || "VEHICLE",
      color: r.color || "#0284c7",
      stops_count: r.stops_count != null ? r.stops_count : stops.filter((s) => s.kind === "stop").length,
      stops,
      stop_timeline: r.stop_timeline || stops,
      polyline: r.polyline || [],
      distance_km: r.distance_km != null ? r.distance_km : 0,
      duration_min: r.duration_min != null ? r.duration_min : 0,
      fuel_l: r.fuel_l != null ? r.fuel_l : 0,
      co2_kg: r.co2_kg != null ? r.co2_kg : 0,
      load_kg: r.load_kg != null ? r.load_kg : 0,
      capacity_kg: r.capacity_kg != null ? r.capacity_kg : 0,
      utilization_pct: r.utilization_pct != null ? r.utilization_pct : 0,
    };
  });
  return {
    ...rawPlan,
    vehicles,
    kpis,
    routing_source: rawPlan.routing_source || null,
    unserved: rawPlan.unserved || [],
    stale: Boolean(rawPlan.stale),
  };
}

window.normalizePlan = normalizePlan;

/**
 * Normalise raw API checkpoints into unified stop items with the standard
 * status vocabulary.
 * @param {object} apiState - Full GET /api/state response.
 * @param {object} plan - Current plan (for Planned / Visited / Unserved).
 * @returns {Array} Normalised stop items.
 */
function computeStops(apiState, plan = null) {
  if (!apiState) return [];

  const checkpoints = apiState.checkpoints || [];
  const planStops = new Map();  // code -> {vehicle, seq, kind, routeId}
  const unservedCodes = new Set();

  if (plan && plan.vehicles) {
    for (const v of plan.vehicles) {
      for (const s of (v.stops || [])) {
        if (s.kind === "stop" || s.kind === "reload" || s.kind === "transfer_end") {
          planStops.set(s.code || s.label, {
            vehicle: v.vehicle,
            seq: s.seq,
            kind: s.kind,
            routeId: v.vehicle,
          });
        }
      }
    }
  }
  if (plan && plan.unserved) {
    for (const u of plan.unserved) {
      unservedCodes.add(u.code || u.label || u.source);
    }
  }

  const isFrozen = apiState.target_locked === true || apiState.cutoff_frozen === true;
  const reachedAll = new Set();
  for (const pos of Object.values(store.liveTelemetry || {})) {
    if (pos && Array.isArray(pos.reached_codes)) {
      for (const c of pos.reached_codes) reachedAll.add(c);
    }
  }

  return checkpoints.map((cp) => {
    const code = cp.code || String(cp.id);
    const isManual = cp.source === "manual";
    const active = cp.active !== false;
    const confirmedYes = cp.confirmed_yes != null ? Boolean(cp.confirmed_yes) : (cp.put_out != null ? Boolean(cp.put_out) : null);
    const stream = String(cp.waste_stream || "WET").toUpperCase();
    const demandKg = Number(cp.demand_kg || 0);
    const hasSplit = cp.wet_kg != null || cp.dry_kg != null || cp.san_kg != null;
    const wet = hasSplit ? Number(cp.wet_kg || 0) : (stream === "WET" ? demandKg : 0);
    const dry = hasSplit ? Number(cp.dry_kg || 0) : (stream === "DRY" ? demandKg : 0);
    const san = hasSplit ? Number(cp.san_kg || 0) : (stream === "SANITARY" ? demandKg : 0);

    // Status derivation (unified vocabulary)
    let status;
    if (!active) {
      status = "excluded";
    } else if (confirmedYes === false) {
      status = "excluded";
    } else if (confirmedYes === true) {
      status = "confirmed";
    } else {
      status = "pending";
    }

    if (planStops.has(code)) {
      status = "planned";
    }
    if (unservedCodes.has(code)) {
      status = "unserved";
    }
    if (reachedAll.has(code)) {
      status = "visited";
    }

    const planStop = planStops.get(code);
    const wasteTypes = [];
    if (wet > 0) wasteTypes.push("wet");
    if (dry > 0) wasteTypes.push("dry");
    if (san > 0) wasteTypes.push("sanitary");

    return {
      id: cp.id,
      code,
      label: cp.label || cp.name || code,
      lat: cp.lat,
      lon: cp.lon,
      rawLat: cp.raw_lat,
      rawLon: cp.raw_lon,
      source: isManual ? "manual" : "citizen",
      status,
      wet_kg: wet,
      dry_kg: dry,
      san_kg: san,
      area: cp.area || "",
      createdAt: cp.created_at || "",
      confirmedYes,
      wasteStream: stream,
      snapDistanceM: cp.snap_distance_m || 0,
      planStop,
      wasteTypes,
      isFrozen,
    };
  });
}

window.computeStops = computeStops;

/**
 * Apply filters + search to the stop list.
 * @param {Array} stops - Normalised stops.
 * @param {object} filters - Current filter state.
 * @returns {Array} Filtered stops.
 */
function filterStops(stops, filters) {
  const search = (filters.search || "").toLowerCase().trim();
  const statusSet = new Set(filters.status || []);
  const wasteSet = new Set(filters.wasteType || []);
  const sourceSet = new Set(filters.source || []);
  const areaSet = new Set(filters.area || []);

  return stops.filter((s) => {
    if (search && !s.code.toLowerCase().includes(search) && !s.label.toLowerCase().includes(search)) {
      return false;
    }
    if (statusSet.size && !statusSet.has(s.status)) return false;
    if (sourceSet.size && !sourceSet.has(s.source)) return false;
    if (areaSet.size && s.area && !areaSet.has(s.area)) return false;
    if (wasteSet.size) {
      if (!wasteSet.some((w) => s.wasteTypes.includes(w))) return false;
    }
    return true;
  });
}

window.filterStops = filterStops;

/**
 * Get distinct area values from stops.
 * @param {Array} stops
 * @returns {Array<string>}
 */
function getDistinctAreas(stops) {
  const areas = new Set();
  for (const s of stops) {
    if (s.area) areas.add(s.area);
  }
  return [...areas].sort();
}

window.getDistinctAreas = getDistinctAreas;

/**
 * Compute KPI cards from state + plan.
 * @param {object} apiState - GET /api/state
 * @param {object} plan - Current plan
 * @param {Array} stops - Normalised stops
 * @returns {object} KPI card data
 */
function computeKPIs(apiState, plan, stops) {
  const plannedCount = stops.filter((s) => s.status === "planned").length;
  const pendingCount = stops.filter((s) => s.status === "pending").length;
  const visitedCount = stops.filter((s) => s.status === "visited").length;
  const manualTotal = stops.filter((s) => s.source === "manual").length;
  const manualActive = stops.filter((s) => s.source === "manual" && s.status !== "excluded").length;

  let vehiclesInPlan = 0;
  let liveVehicles = 0;
  if (plan && plan.vehicles) {
    vehiclesInPlan = plan.vehicles.length;
    for (const v of plan.vehicles) {
      if (store.liveTelemetry[v.vehicle]) liveVehicles++;
    }
  }

  let optimizedKm = null;
  let optimizedTime = null;
  let routingSource = null;
  let baselineFuel = null;
  let optimizedFuel = null;
  let reductionPct = null;
  let co2Saved = null;
  let baselineAllFuel = null;
  let reductionAllPct = null;

  if (plan && plan.kpis) {
    optimizedKm = plan.kpis.optimized_distance_km ?? null;
    optimizedTime = plan.kpis.optimized_time_min ?? null;
    routingSource = plan.routing_source ?? null;
    baselineFuel = plan.kpis.baseline_fuel_l ?? null;
    optimizedFuel = plan.kpis.optimized_fuel_l ?? null;
    reductionPct = plan.kpis.fuel_reduction_pct ?? null;
    co2Saved = plan.kpis.co2_saved_daily_kg ?? null;
    baselineAllFuel = plan.kpis.baseline_all_fuel_l ?? plan.kpis.baseline_fuel_l ?? null;
    reductionAllPct = plan.kpis.reduction_vs_all_stops ?? plan.kpis.reduction_vs_all_households ?? null;
  }

  const yesCount = stops.filter((s) => s.status === "confirmed" || s.status === "planned" || s.status === "visited").length;

  return {
    confirmedPickups: {
      value: yesCount,
      unit: "pickups",
      caption: `Target day · ${(apiState && (apiState.target_locked || apiState.cutoff_frozen)) ? "FROZEN" : "OPEN"}`,
    },
    manualCheckpoints: {
      value: `${manualActive} / ${manualTotal}`,
      unit: "checkpoints",
      caption: "Active / total manual checkpoints",
    },
    pendingPickups: {
      value: plannedCount > 0 ? plannedCount : (visitedCount > 0 ? 0 : "-"),
      unit: "stops",
      caption: plannedCount > 0 ? "Awaiting vehicle arrival" : plan ? "All planned stops visited" : "No plan yet",
    },
    activeVehicles: {
      value: `${liveVehicles} / ${vehiclesInPlan}`,
      unit: "vehicles",
      caption: liveVehicles > 0 ? "Live positions reporting" : "No live positions",
    },
    optimizedDistance: {
      value: optimizedKm != null ? `${optimizedKm} km` : "-",
      unit: "km",
      caption: optimizedTime != null ? `Plan time: ${optimizedTime} min · ${routingSource || "—"}` : "No route data",
    },
    estimatedSavings: {
      value: (optimizedFuel != null && baselineFuel != null)
        ? `${Math.max(0, baselineFuel - optimizedFuel).toFixed(2)} L`
        : "-",
      unit: "L saved",
      caption: (reductionPct != null ? `${reductionPct}% vs baseline · modelled` : "No baseline data"),
      value2: co2Saved != null ? `${co2Saved} kg CO₂ saved` : null,
      value3: (reductionAllPct != null)
        ? `${reductionAllPct}% distance vs all-stops`
        : null,
    },
  };
}

window.computeKPIs = computeKPIs;

// ---------------------------------------------------------------------------
// Map layer manager — keyed by id, incremental updates
// ---------------------------------------------------------------------------

/**
 * Manages Leaflet layers keyed by stable IDs. Updates incrementally rather
 * than clearing and redrawing on every refresh.
 */
class LayerManager {
  constructor(map) {
    this.map = map;
    this.markers = new Map();   // id -> {marker, layerName}
    this.polylines = new Map(); // routeId -> L.Polyline
    this.layers = {
      households: L.layerGroup().addTo(map),
      checkpoints: L.layerGroup().addTo(map),
      routes: L.layerGroup().addTo(map),
      vehicles: L.layerGroup().addTo(map),
    };
  }

  setLayerVisibility(name, visible) {
    const layer = this.layers[name];
    if (!layer) return;
    if (visible) this.map.addLayer(layer);
    else this.map.removeLayer(layer);
  }

  addMarker(id, marker, layerName = "checkpoints") {
    this.removeMarker(id);
    this.markers.set(id, { marker, layerName });
    const group = this.layers[layerName];
    if (group) marker.addTo(group);
  }

  removeMarker(id) {
    const entry = this.markers.get(id);
    if (entry) {
      const group = this.layers[entry.layerName];
      if (group) group.removeLayer(entry.marker);
      this.markers.delete(id);
    }
  }

  updateMarker(id, marker, layerName = "checkpoints") {
    this.removeMarker(id);
    this.addMarker(id, marker, layerName);
  }

  addPolyline(routeId, polyline) {
    this.removePolyline(routeId);
    this.polylines.set(routeId, polyline);
    this.layers.routes.addLayer(polyline);
  }

  removePolyline(routeId) {
    const line = this.polylines.get(routeId);
    if (line) {
      this.layers.routes.removeLayer(line);
      this.polylines.delete(routeId);
    }
  }

  clearMarkers() {
    for (const [, entry] of this.markers) {
      const group = this.layers[entry.layerName];
      if (group) group.removeLayer(entry.marker);
    }
    this.markers.clear();
  }

  clearAll() {
    this.clearMarkers();
    for (const [, line] of this.polylines) {
      this.layers.routes.removeLayer(line);
    }
    this.polylines.clear();
  }

  fitToData() {
    const group = L.featureGroup(
      [...this.markers.values()].map((e) => e.marker)
    );
    if (group.getLayers().length > 0) {
      this.map.fitBounds(group.getBounds().pad(0.1));
    }
  }

  invalidateSize() {
    setTimeout(() => this.map.invalidateSize(), 50);
  }
}

window.LayerManager = LayerManager;

// ---------------------------------------------------------------------------
// localStorage helper (non-critical preferences only, try/catch wrapped)
// ---------------------------------------------------------------------------

function loadPref(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw != null ? JSON.parse(raw) : fallback;
  } catch (_) {
    return fallback;
  }
}

function savePref(key, value) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch (_) {
    // Ignore quota/private-mode errors — preferences are non-critical.
  }
}

window.loadPref = loadPref;
window.savePref = savePref;
