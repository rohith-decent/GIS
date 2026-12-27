/**
 * admin.js — GIS Waste Operations Dashboard logic.
 *
 * Organized into sections:
 *   1. Map init & layer manager
 *   2. API / state
 *   3. Store & derivations
 *   4. Renderers (cards, stops list, routes, tracker)
 *   5. Optimizer form
 *   6. Checkpoint mode (add / edit / relocate / exclude / delete)
 *   7. Search & filters
 *   8. Dialogs & toasts
 *   9. Polling & connection state
 *   10. CSV export
 *   11. Initialization
 */

// ===========================================================================
// 1. MAP INIT & LAYER MANAGER
// ===========================================================================

const map = L.map("map", { zoomControl: true }).setView([13.1015, 77.5975], 15);

L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: "&copy; OpenStreetMap contributors",
  maxZoom: 19,
}).addTo(map);

const layerManager = new LayerManager(map);
let selectedMarker = null;
let selectedPolyline = null;
let isAddingCheckpoint = false;
let addCheckpointLatLng = null;
let draftMarker = null;

// Marker styles by status
const STATUS_STYLE = {
  confirmed: { color: "#15803d", radius: 8, letter: "✓" },
  pending:   { color: "#d97706", radius: 8, letter: "○" },
  planned:   { color: "#0284c7", radius: 8, letter: "●" },
  visited:   { color: "#475569", radius: 8, letter: "✔" },
  unserved:  { color: "#dc2626", radius: 8, letter: "✕" },
  excluded:  { color: "#64748b", radius: 8, letter: "–" },
};

const DEPOT_STYLE = { color: "#d97706", radius: 11, letter: "D" };
const VEHICLE_STYLE = { color: "#ffffff", radius: 9 };

// ===========================================================================
// 2. API / STATE
// ===========================================================================

let pollTimer = null;
let pollVisible = true;
let stalePlan = false;
let lastStateEtag = null;

async function loadState() {
  try {
    const data = await api("/state");
    store.state = data;
    store.facilities = data.facilities || { depot: data.depot, transfer: data.transfer || null };
    store.liveTelemetry = data.live_telemetry || {};
    if (data.latest_solution) {
      store.plan = normalizePlan(data.latest_solution);
    }
    stalePlan = Boolean(store.plan && store.plan.stale);
    store.error = null;
    updateTrackerConnection();
    showErrorBanner(null);
    renderAll();
  } catch (err) {
    store.error = err.detail || err.message;
    showErrorBanner(store.error);
    toast(store.error, "error", 6000);
  }
}

async function fetchPlan() {
  try {
    const data = await api("/plan/current");
    store.plan = data && data.plan ? normalizePlan(data.plan) : null;
    stalePlan = Boolean(store.plan && store.plan.stale);
    renderAll();
  } catch (err) {
    // Non-fatal: plan endpoint may not exist yet on older servers
    if (err.status !== 404) {
      console.warn("Plan fetch failed:", err.detail);
    }
  }
}

// ===========================================================================
// 3. STORE & DERIVATIONS (via common.js)
// ===========================================================================

function recompute() {
  if (!store.state) return;
  store.stops = computeStops(store.state, store.plan);
  store.filteredStopIds = new Set(
    filterStops(store.stops, store.filters).map((s) => s.id)
  );
  store.kpis = computeKPIs(store.state, store.plan, store.stops);
}

function getFilteredStops() {
  return store.stops.filter((s) => store.filteredStopIds.has(s.id));
}

function findStopById(id) {
  return store.stops.find((s) => s.id === id);
}

// ===========================================================================
// 4. RENDERERS
// ===========================================================================

function renderAll() {
  recompute();
  refreshAreaChips();
  renderTopBar();
  renderKPICards();
  renderPlanKPIs();
  renderStopList();
  renderMapMarkers();
  renderRoutesPanel();
  renderTrackerPanel();
  updateFilterSummary();
  updateStaleBadge();
  updateRoutingBanner();
  layerManager.invalidateSize();
}

function renderTopBar() {
  const s = store.state;
  if (!s) return;

  const targetDayEl = document.getElementById("targetDayChip");
  const frozenEl = document.getElementById("frozenBadge");
  const countdownEl = document.getElementById("countdown");
  const isLocked = s.target_locked === true || s.cutoff_frozen === true;

  if (targetDayEl) targetDayEl.textContent = `TARGET DAY: ${s.target_day || "—"}`;
  if (frozenEl) {
    frozenEl.textContent = isLocked ? "FROZEN" : "OPEN";
    frozenEl.className = `badge ${isLocked ? "badge-frozen" : "badge-open"}`;
  }
  if (countdownEl && s.seconds_to_cutoff != null && s.seconds_to_cutoff > 0) {
    const secs = Math.max(0, s.seconds_to_cutoff);
    const h = Math.floor(secs / 3600);
    const m = Math.floor((secs % 3600) / 60);
    countdownEl.textContent = `Cutoff in ${h}h ${String(m).padStart(2, "0")}m`;
  } else if (countdownEl) {
    countdownEl.textContent = isLocked ? "Cutoff passed" : `Cutoff ${s.cutoff || "06:00"}`;
  }

  // Routing source
  const routingEl = document.getElementById("routingBadge");
  const rs = store.plan ? store.plan.routing_source : s.routing_source;
  if (routingEl) {
    if (rs === "osrm") {
      routingEl.textContent = "ROUTING: OSRM (road network)";
      routingEl.className = "badge badge-routing";
    } else if (rs === "fallback") {
      routingEl.textContent = "ROUTING: fallback estimate";
      routingEl.className = "badge badge-routing";
    } else {
      routingEl.textContent = "ROUTING: —";
    }
  }

  // Connection indicator
  const connEl = document.getElementById("connBadge");
  if (connEl) {
    if (store.trackerConnected) {
      connEl.textContent = "LIVE";
      connEl.className = "badge badge-live";
    } else {
      connEl.textContent = "OFFLINE";
      connEl.className = "badge badge-reconnecting";
    }
  }
}

function renderKPICards() {
  const container = document.getElementById("kpiCards");
  if (!container) return;
  const k = store.kpis;
  if (!k || !k.confirmedPickups) return;
  const cards = [
    k.confirmedPickups,
    k.manualCheckpoints,
    k.pendingPickups,
    k.activeVehicles,
    k.optimizedDistance,
    k.estimatedSavings,
  ];
  container.innerHTML = cards.map((c) => {
    const value2 = c.value2 ? `<div class="stat-caption" style="margin-top:var(--space-1);">${esc(c.value2)}</div>` : "";
    const value3 = c.value3 ? `<div class="stat-caption" style="margin-top:var(--space-1);">${esc(c.value3)}</div>` : "";
    return `
      <div class="stat-card">
        <div class="stat-value">${esc(c.value)}</div>
        <div class="stat-label">${esc(c.unit)}</div>
        <div class="stat-caption">${esc(c.caption)}</div>
        ${value2}${value3}
      </div>
    `;
  }).join("");
}

function renderPlanKPIs() {
  const el = document.getElementById("planKPIs");
  if (!el) return;
  if (!store.plan || !store.plan.kpis || !store.plan.vehicles || store.plan.vehicles.length === 0) {
    el.innerHTML = "";
    return;
  }
  const m = store.plan.kpis;
  const unserved = store.plan.unserved || [];
  el.innerHTML = `
    <div class="card" style="margin-bottom:0;">
      <div class="sidebar-title">Last plan summary (${esc(store.plan.status || "OK")})</div>
      <div class="summary-grid" style="margin-bottom:var(--space-2);">
        <div class="stat-card" style="padding:var(--space-3);">
          <div class="stat-value" style="font-size:var(--text-lg);">${esc(m.distance_reduction_pct ?? 0)}%</div>
          <div class="stat-label">Distance saved</div>
          <div class="stat-caption">${esc(m.baseline_all_distance_km ?? 0)} → ${esc(m.optimized_distance_km ?? 0)} km</div>
        </div>
        <div class="stat-card" style="padding:var(--space-3);">
          <div class="stat-value" style="font-size:var(--text-lg);">${esc(m.fuel_reduction_pct ?? 0)}%</div>
          <div class="stat-label">Fuel saved</div>
          <div class="stat-caption">${esc(m.baseline_fuel_l ?? 0)} → ${esc(m.optimized_fuel_l ?? 0)} L</div>
        </div>
        <div class="stat-card" style="padding:var(--space-3);">
          <div class="stat-value" style="font-size:var(--text-lg);">${esc(m.co2_saved_daily_kg ?? 0)} kg</div>
          <div class="stat-label">Daily CO₂ saved</div>
          <div class="stat-caption">Est. modelled value</div>
        </div>
        <div class="stat-card" style="padding:var(--space-3);">
          <div class="stat-value" style="font-size:var(--text-lg);">${esc(m.service_coverage_pct ?? 0)}%</div>
          <div class="stat-label">Coverage</div>
          <div class="stat-caption">${esc(m.served_stops ?? 0)} / ${esc(m.confirmed_yes_houses ?? 0)} stops</div>
        </div>
      </div>
      ${unserved.length > 0 ? `<div class="form-error">Unserved (${unserved.length}): ${unserved.map((u) => esc(u.code) + " — " + esc(u.reason)).join("; ")}</div>` : ""}
    </div>
  `;
}

function renderStopList() {
  const listEl = document.getElementById("stopList");
  const emptyEl = document.getElementById("stopListEmpty");
  const shownEl = document.getElementById("stopsShown");
  const totalEl = document.getElementById("stopsTotal");

  const filtered = getFilteredStops();
  if (shownEl) shownEl.textContent = filtered.length;
  if (totalEl) totalEl.textContent = store.stops.length;

  if (filtered.length === 0) {
    if (listEl) listEl.innerHTML = "";
    if (emptyEl) emptyEl.style.display = "flex";
    return;
  }
  if (emptyEl) emptyEl.style.display = "none";

  listEl.innerHTML = filtered.map((s) => {
    const style = STATUS_STYLE[s.status] || STATUS_STYLE.excluded;
    const isPlanned = s.status === "planned" && s.planStop;
    return `
      <div class="stop-item ${s.id === store.selectedStopId ? "selected" : ""}"
           role="button" tabindex="0"
           aria-label="${esc(s.label)} (${esc(s.code)}), ${esc(s.status)}, ${esc(s.source)}"
           onclick="appSelectStop(${s.id})"
           onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault(); appSelectStop(${s.id});}">
        <div class="stop-marker" style="background:${style.color}; color:#fff;">${style.letter}</div>
        <div class="stop-info">
          <div class="stop-name">${esc(s.label)} <span class="status-badge status-${s.status}">${esc(s.status)}</span></div>
          <div class="stop-meta">${esc(s.code)} · ${esc(s.source)} ${s.area ? "· " + esc(s.area) : ""}</div>
        </div>
        ${isPlanned ? `<span class="form-hint">seq ${s.planStop.seq}</span>` : ""}
      </div>
    `;
  }).join("");
}

function renderMapMarkers() {
  // Clear only markers so active route polylines stay intact
  if (typeof layerManager.clearMarkers === "function") {
    layerManager.clearMarkers();
  } else {
    layerManager.clearAll();
  }

  const s = store.state;
  if (!s) return;

  // Depot
  if (s.depot) {
    const m = L.circleMarker([s.depot.lat, s.depot.lon], {
      radius: DEPOT_STYLE.radius,
      color: "#000",
      fillColor: DEPOT_STYLE.color,
      weight: 2,
      fillOpacity: 1,
    }).bindPopup(`<strong>Depot</strong><br>${esc(s.depot.code || "Depot")}`);
    layerManager.addMarker("depot", m, "households");
  }

  // Transfer Station
  if (s.transfer) {
    const m = L.circleMarker([s.transfer.lat, s.transfer.lon], {
      radius: 10,
      color: "#000",
      fillColor: "#64748b",
      weight: 2,
      fillOpacity: 1,
    }).bindPopup(`<strong>Transfer Station</strong><br>${esc(s.transfer.code || "Transfer")}`);
    layerManager.addMarker("transfer", m, "households");
  }

  // Filtered stops
  const filtered = getFilteredStops();
  for (const stop of filtered) {
    const style = STATUS_STYLE[stop.status] || STATUS_STYLE.excluded;
    const isSelected = stop.id === store.selectedStopId;
    const m = L.circleMarker([stop.lat, stop.lon], {
      radius: style.radius,
      color: isSelected ? "#fff" : "#000",
      weight: isSelected ? 3 : 1,
      fillColor: style.color,
      fillOpacity: isSelected ? 1 : 0.9,
    });
    const popup = `
      <strong>${esc(stop.label)}</strong> (${esc(stop.code)})<br>
      Status: <strong>${esc(stop.status)}</strong><br>
      Source: <strong>${esc(stop.source)}</strong><br>
      ${stop.wet_kg > 0 ? `Wet: ${esc(stop.wet_kg)} kg<br>` : ""}
      ${stop.dry_kg > 0 ? `Dry: ${esc(stop.dry_kg)} kg<br>` : ""}
      ${stop.san_kg > 0 ? `Sanitary: ${esc(stop.san_kg)} kg<br>` : ""}
      ${stop.area ? `Area: ${esc(stop.area)}<br>` : ""}
    `;
    m.bindPopup(popup);
    m.on("click", () => appSelectStop(stop.id));
    layerManager.addMarker(`stop-${stop.id}`, m, "checkpoints");
    if (isSelected) selectedMarker = m;
  }

  // Vehicle positions from live telemetry
  if (store.liveTelemetry) {
    for (const [vid, pos] of Object.entries(store.liveTelemetry)) {
      const truckIcon = L.divIcon({
        html: `<div class="truck-marker-pill">🚛 ${esc(vid)}</div>`,
        className: "",
      });
      const m = L.marker([pos.lat, pos.lon], { icon: truckIcon, title: `Vehicle ${vid}` })
        .bindPopup(`<strong>Vehicle ${esc(vid)}</strong><br>${pos.lat.toFixed(4)}, ${pos.lon.toFixed(4)}<br>Speed: ${esc(pos.speed_kmh ?? 0)} km/h`);
      layerManager.addMarker(`vehicle-${vid}`, m, "vehicles");
    }
  }
}

function highlightMapMarker(marker) {
  if (selectedMarker) {
    selectedMarker.setStyle({ weight: 1, fillOpacity: 0.9 });
  }
  selectedMarker = marker;
  marker.setStyle({ weight: 3, fillOpacity: 1 });
  map.flyTo(marker.getLatLng(), 16, { duration: 1 });
}

function renderRoutesPanel() {
  const listEl = document.getElementById("routesList");
  const emptyEl = document.getElementById("routesEmpty");
  const csvEl = document.getElementById("csvExport");

  // Clear existing polylines only (markers rendered separately)
  for (const [routeId] of layerManager.polylines) {
    layerManager.removePolyline(routeId);
  }

  if (!store.plan || !store.plan.vehicles || store.plan.vehicles.length === 0) {
    if (listEl) listEl.innerHTML = "";
    if (emptyEl) emptyEl.style.display = "flex";
    if (csvEl) csvEl.style.display = "none";
    return;
  }
  if (emptyEl) emptyEl.style.display = "none";
  if (csvEl) csvEl.style.display = "block";

  let html = "";
  for (const v of store.plan.vehicles) {
    const tl = v.stop_timeline || [];
    const stops = v.stops || [];
    const stopsCount = stops.length;
    const color = v.color || "#0284c7";

    // Draw polyline and register with LayerManager
    if (v.polyline && v.polyline.length > 1) {
      const line = L.polyline(v.polyline, { color, weight: 5, opacity: 0.85 });
      line.bindPopup(`<strong>${esc(v.vehicle)}</strong><br>${stopsCount} stops<br>${esc(v.distance_km)} km`);
      layerManager.addPolyline(v.vehicle, line);
    }

    html += `
      <div class="route-card">
        <div class="route-header" onclick="appToggleRoute('${esc(v.vehicle)}')" role="button" tabindex="0">
          <span class="color-chip" style="background:${color}"></span>
          <h4>${esc(v.vehicle)}</h4>
          <div class="route-meta">
            ${stopsCount} stops · ${esc(v.distance_km)} km · ${esc(v.duration_min)} min · ${esc(v.utilization_pct)}% util
          </div>
        </div>
        <div class="route-stops">
          ${stops.map((stop, si) => {
            const leg = tl[si] || { leg_km: 0, leg_min: 0, eta_min: 0 };
            const kindLabel = stop.kind === "transfer_end" ? "Unload at transfer" :
                              stop.kind === "depot" ? "Start depot" :
                              stop.kind === "reload" ? "Reload" : "";
            const clickAttr = stop.id ? `onclick="appSelectStop(${stop.id})"` : "";
            return `
              <div class="route-stop" ${clickAttr} role="button" tabindex="0">
                <span class="stop-seq">${esc(stop.seq)}</span>
                <span class="stop-name">${esc(stop.label || stop.code)} ${kindLabel ? `<span class="form-hint">(${esc(kindLabel)})</span>` : ""}</span>
                <span class="stop-leg">${esc(leg.leg_km)} km · ${esc(leg.eta_min)} min ETA</span>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }
  const unserved = store.plan.unserved || [];
  if (unserved.length > 0) {
    html += `
      <div class="card" style="border-color:var(--danger);">
        <div class="sidebar-title" style="color:var(--danger);">Unserved stops (${unserved.length})</div>
        ${unserved.map((u) => `<div class="form-hint" style="color:var(--slate-200);"><b>${esc(u.code)}</b>: ${esc(u.reason)}</div>`).join("")}
      </div>
    `;
  }
  if (listEl) listEl.innerHTML = html;
}

function renderTrackerPanel() {
  const statusEl = document.getElementById("trackerStatus");
  const vehiclesEl = document.getElementById("trackerVehicles");

  if (!store.state) return;

  const isRunning = store.trackerConnected;
  if (statusEl) {
    statusEl.textContent = isRunning ? "Tracker live — positions updating." : "Tracker stopped. Start simulation to see live positions.";
  }

  if (vehiclesEl) {
    if (!store.plan || !store.plan.vehicles) {
      vehiclesEl.innerHTML = "<div class='form-hint'>No plan — generate a route first.</div>";
      return;
    }
    vehiclesEl.innerHTML = store.plan.vehicles.map((v) => {
      const pos = store.liveTelemetry[v.vehicle];
      const posText = pos ? `${pos.lat.toFixed(4)}, ${pos.lon.toFixed(4)}` : "—";
      return `<div class='form-hint'>${esc(v.vehicle)}: ${posText}</div>`;
    }).join("");
  }
}

function updateFilterSummary() {
  const el = document.getElementById("filterSummary");
  const f = store.filters;
  const active = [];
  if (f.search) active.push(`search: "${esc(f.search)}"`);
  if (f.status.length) active.push(`status: ${f.status.join(", ")}`);
  if (f.wasteType.length) active.push(`waste: ${f.wasteType.join(", ")}`);
  if (f.source.length) active.push(`source: ${f.source.join(", ")}`);
  if (f.area.length) active.push(`area: ${f.area.join(", ")}`);
  if (el) el.textContent = active.length ? `Active filters: ${active.join("; ")}` : "No filters";
}

function updateStaleBadge() {
  const el = document.getElementById("staleBadge");
  if (!el) return;
  if (stalePlan) {
    el.classList.add("visible");
  } else {
    el.classList.remove("visible");
  }
}

function updateRoutingBanner() {
  const el = document.getElementById("routingBanner");
  const textEl = document.getElementById("routingBannerText");
  if (!el) return;
  const rs = store.plan ? store.plan.routing_source : null;
  if (rs === "osrm") {
    el.style.display = "flex";
    el.className = "routing-banner osrm";
    if (textEl) textEl.textContent = "Routing: road network (OSRM)";
  } else if (rs === "fallback") {
    el.style.display = "flex";
    el.className = "routing-banner fallback";
    if (textEl) textEl.textContent = "Routing: straight-line estimate, distances are approximate";
  } else {
    el.style.display = "none";
  }
}

function showErrorBanner(message) {
  const el = document.getElementById("errorBanner");
  if (!el) return;
  if (message) {
    el.querySelector("span").textContent = `⚠ ${message}`;
    el.classList.add("visible");
  } else {
    el.classList.remove("visible");
  }
}

// ===========================================================================
// 5. OPTIMIZER FORM
// ===========================================================================

let optFormDefaults = {
  vehicles: 2,
  shift: 8,
  wetCap: 200,
  dryCap: 150,
  sanCap: 100,
  timeLimit: 5,
};

function initOptimizerForm() {
  const formEls = {
    vehicles: document.getElementById("optVehicles"),
    shift: document.getElementById("optShift"),
    wetCap: document.getElementById("optWetCap"),
    dryCap: document.getElementById("optDryCap"),
    sanCap: document.getElementById("optSanCap"),
    timeLimit: document.getElementById("optTimeLimit"),
    generate: document.getElementById("optGenerate"),
    reset: document.getElementById("optResetDefaults"),
    spinner: document.getElementById("optSpinner"),
    errors: document.getElementById("optErrors"),
  };

  // Set defaults
  formEls.vehicles.value = optFormDefaults.vehicles;
  formEls.shift.value = optFormDefaults.shift;
  formEls.wetCap.value = optFormDefaults.wetCap;
  formEls.dryCap.value = optFormDefaults.dryCap;
  formEls.sanCap.value = optFormDefaults.sanCap;
  formEls.timeLimit.value = optFormDefaults.timeLimit;

  formEls.reset.addEventListener("click", () => {
    formEls.vehicles.value = optFormDefaults.vehicles;
    formEls.shift.value = optFormDefaults.shift;
    formEls.wetCap.value = optFormDefaults.wetCap;
    formEls.dryCap.value = optFormDefaults.dryCap;
    formEls.sanCap.value = optFormDefaults.sanCap;
    formEls.timeLimit.value = optFormDefaults.timeLimit;
    formEls.errors.style.display = "none";
    formEls.errors.textContent = "";
  });

  formEls.generate.addEventListener("click", async () => {
    const errors = [];
    const vehicles = parseInt(formEls.vehicles.value, 10);
    const shift = parseFloat(formEls.shift.value);
    const wetCap = parseFloat(formEls.wetCap.value);
    const dryCap = parseFloat(formEls.dryCap.value);
    const sanCap = parseFloat(formEls.sanCap.value);
    const timeLimit = parseFloat(formEls.timeLimit.value);

    if (!Number.isInteger(vehicles) || vehicles < 1 || vehicles > 10) errors.push("Vehicles must be an integer 1–10.");
    if (isNaN(shift) || shift < 0.5 || shift > 16) errors.push("Shift hours must be 0.5–16.");
    if (isNaN(wetCap) || wetCap <= 0) errors.push("Wet capacity must be > 0.");
    if (isNaN(dryCap) || dryCap <= 0) errors.push("Dry capacity must be > 0.");
    if (isNaN(sanCap) || sanCap <= 0) errors.push("Sanitary capacity must be > 0.");
    if (!Number.isInteger(timeLimit) || timeLimit < 1 || timeLimit > 60) errors.push("Solver time must be an integer 1–60.");

    const weights = [1.0, 1.0, 1.0, 1.0]; // default equal weights
    const hasWeight = weights.some((w) => w > 0);
    if (!hasWeight) errors.push("At least one objective weight must be > 0.");

    if (errors.length) {
      formEls.errors.textContent = errors.join(" ");
      formEls.errors.style.display = "block";
      toast("Validation failed — see inline errors.", "error", 4000);
      return;
    }
    formEls.errors.style.display = "none";

    // Check if tracker running
    if (store.trackerConnected) {
      // The user will be informed; server stops simulation on optimize
    }

    // Client-side duplicate block
    if (store.optimizing) {
      toast("An optimization is already running.", "error", 4000);
      return;
    }

    store.optimizing = true;
    formEls.generate.disabled = true;
    formEls.generate.textContent = "Optimizing…";
    formEls.spinner.style.display = "block";
    toast(`Optimizing… up to ${timeLimit} s`, "info", 4000);

    // Mark previous plan as previous before overwriting
    store.previousPlan = store.plan;
    const totalCapacity = Math.round((wetCap + dryCap + sanCap) * 10) / 10;

    try {
      stopTrackerSim();
      const res = await api("/optimize", {
        method: "POST",
        body: JSON.stringify({
          num_vehicles: vehicles,
          vehicle_capacity_kg: totalCapacity,
          max_shift_min: Math.round(shift * 60),
          time_limit_s: timeLimit,
          compartment_caps: { WET: wetCap, DRY: dryCap, SANITARY: sanCap },
          w_dist: 0.4,
          w_time: 0.3,
          w_fuel: 0.2,
          w_emis: 0.1,
        }),
      });
      store.plan = normalizePlan(res);
      store.previousPlan = null;
      store.optimizing = false;
      formEls.generate.disabled = false;
      formEls.generate.textContent = "Generate route";
      formEls.spinner.style.display = "none";
      if (res.status === "OPTIMAL" || res.status === "PARTIAL") {
        toast(res.status === "PARTIAL" ? "Partial plan generated (some stops unserved)." : "Route generated successfully.", res.status === "PARTIAL" ? "info" : "success", 3500);
        const routesTab = document.getElementById("tab-routes");
        if (routesTab) routesTab.click();
      } else {
        toast(res.message || `Optimization status: ${res.status}`, "error", 6000);
      }
      await loadState();
    } catch (err) {
      store.optimizing = false;
      formEls.generate.disabled = false;
      formEls.generate.textContent = "Generate route";
      formEls.spinner.style.display = "none";
      // Restore previous plan so it stays visible
      store.plan = store.previousPlan;
      store.previousPlan = null;
      const msg = err.detail || err.message || "Optimization failed.";
      formEls.errors.textContent = msg;
      formEls.errors.style.display = "block";
      toast(msg, "error", 6000);
      renderRoutesPanel();
    }
  });
}

// ===========================================================================
// 6. CHECKPOINT MODE (ADD / EDIT / RELOCATE / EXCLUDE / DELETE)
// ===========================================================================

let addCheckpointMode = false;

function initAddCheckpointMode() {
  const toggle = document.getElementById("addCheckpointToggle");
  const banner = document.getElementById("addCheckpointBanner");
  const cancelBtn = document.getElementById("cancelAddCheckpoint");
  const mapContainer = document.getElementById("map");

  if (!toggle) return;

  toggle.addEventListener("click", () => {
    addCheckpointMode = !addCheckpointMode;
    toggle.setAttribute("aria-pressed", String(addCheckpointMode));
    toggle.classList.toggle("active", addCheckpointMode);
    mapContainer.style.cursor = addCheckpointMode ? "crosshair" : "";
    if (banner) banner.classList.toggle("visible", addCheckpointMode);
    if (draftMarker) {
      map.removeLayer(draftMarker);
      draftMarker = null;
    }
    addCheckpointLatLng = null;
    if (!addCheckpointMode) {
      map.closePopup();
    }
    // Invalidate size in case toggle changed layout
    layerManager.invalidateSize();
  });

  if (cancelBtn) {
    cancelBtn.addEventListener("click", () => {
      addCheckpointMode = false;
      toggle.setAttribute("aria-pressed", "false");
      toggle.classList.remove("active");
      mapContainer.style.cursor = "";
      if (banner) banner.classList.remove("visible");
      if (draftMarker) {
        map.removeLayer(draftMarker);
        draftMarker = null;
      }
      addCheckpointLatLng = null;
    });
  }

  // Escape cancels add-checkpoint mode
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && addCheckpointMode) {
      cancelBtn.click();
    }
  });

  map.on("click", (e) => {
    if (!addCheckpointMode) return;
    addCheckpointLatLng = e.latlng;
    if (draftMarker) map.removeLayer(draftMarker);
    draftMarker = L.marker(e.latlng).addTo(map);
    openAddCheckpointDialog(e.latlng.lat, e.latlng.lng);
  });
}

function openAddCheckpointDialog(lat, lon) {
  const dlg = document.getElementById("addCheckpointDialog");
  if (!dlg) return;

  // Prefill from last-used values
  const lu = store.lastUsedCheckpoint || {};
  document.getElementById("acLabel").value = lu.label || "";
  document.getElementById("acCode").value = "";
  document.getElementById("acLat").value = lat;
  document.getElementById("acLon").value = lon;
  document.getElementById("acArea").value = lu.area || "";
  document.getElementById("acWet").value = lu.wet_kg || "";
  document.getElementById("acDry").value = lu.dry_kg || "";
  document.getElementById("acSan").value = lu.san_kg || "";
  document.getElementById("acError").style.display = "none";

  const saveBtn = document.getElementById("acBtnSave");
  const saveAnotherBtn = document.getElementById("acBtnSaveAnother");
  const cancelBtn = document.getElementById("acBtnCancel");
  const closeXBtn = dlg.querySelector(".dialog-close");

  const cleanup = () => {
    saveBtn.removeEventListener("click", onSave);
    saveAnotherBtn.removeEventListener("click", onSaveAnother);
    cancelBtn.removeEventListener("click", onCancel);
    if (closeXBtn) closeXBtn.removeEventListener("click", onCancel);
  };

  const buildPayload = () => {
    const wet = parseFloat(document.getElementById("acWet").value || 0);
    const dry = parseFloat(document.getElementById("acDry").value || 0);
    const san = parseFloat(document.getElementById("acSan").value || 0);
    if ((wet + dry + san) <= 0) {
      document.getElementById("acError").textContent = "At least one kg value must be greater than 0.";
      document.getElementById("acError").style.display = "block";
      return null;
    }
    return {
      payload: {
        lat: parseFloat(document.getElementById("acLat").value),
        lon: parseFloat(document.getElementById("acLon").value),
        code: document.getElementById("acCode").value.trim() || undefined,
        area: document.getElementById("acArea").value.trim() || undefined,
        active: true,
        demand_kg: wet + dry + san,
        waste_stream: wet >= dry && wet >= san ? "WET" : dry >= san ? "DRY" : "SANITARY",
      },
      wet, dry, san,
    };
  };

  const onSave = async () => {
    const built = buildPayload();
    if (!built) return;
    try {
      await api("/checkpoints", { method: "POST", body: JSON.stringify(built.payload) });
      store.lastUsedCheckpoint = {
        label: document.getElementById("acLabel").value,
        area: built.payload.area || "",
        wet_kg: built.wet || "",
        dry_kg: built.dry || "",
        san_kg: built.san || "",
      };
      cleanup();
      closeDialog(dlg, null, () => {
        addCheckpointLatLng = null;
        if (draftMarker) { map.removeLayer(draftMarker); draftMarker = null; }
        loadState();
        toast("Checkpoint added.", "success", 3000);
      });
    } catch (err) {
      const msg = err.detail || err.message || "Failed to add checkpoint.";
      document.getElementById("acError").textContent = msg;
      document.getElementById("acError").style.display = "block";
      toast(msg, "error", 6000);
    }
  };

  const onSaveAnother = async () => {
    const built = buildPayload();
    if (!built) return;
    try {
      await api("/checkpoints", { method: "POST", body: JSON.stringify(built.payload) });
      toast("Checkpoint added. Click map to place another.", "success", 2500);
      cleanup();
      closeDialog(dlg, null, () => {
        addCheckpointLatLng = null;
        if (draftMarker) { map.removeLayer(draftMarker); draftMarker = null; }
        loadState();
      });
    } catch (err) {
      const msg = err.detail || err.message || "Failed to add checkpoint.";
      document.getElementById("acError").textContent = msg;
      document.getElementById("acError").style.display = "block";
      toast(msg, "error", 6000);
    }
  };

  const onCancel = () => {
    cleanup();
    closeDialog(dlg, null, () => {
      addCheckpointMode = false;
      const toggle = document.getElementById("addCheckpointToggle");
      if (toggle) {
        toggle.setAttribute("aria-pressed", "false");
        toggle.classList.remove("active");
      }
      document.getElementById("map").style.cursor = "";
      if (bannerEl()) bannerEl().classList.remove("visible");
      if (draftMarker) { map.removeLayer(draftMarker); draftMarker = null; }
      addCheckpointLatLng = null;
    });
  };

  saveBtn.addEventListener("click", onSave);
  saveAnotherBtn.addEventListener("click", onSaveAnother);
  cancelBtn.addEventListener("click", onCancel);
  if (closeXBtn) closeXBtn.addEventListener("click", onCancel);

  openDialog(dlg, null, cleanup);
}

function bannerEl() {
  return document.getElementById("addCheckpointBanner");
}

// ----- Edit / details dialog -----

let editingCheckpointId = null;
let editingIsCitizen = false;
let originalMarkerStyle = null;

function appSelectStop(id) {
  store.selectedStopId = id;
  renderStopList();
  renderMapMarkers();

  const stop = findStopById(id);
  if (!stop) return;

  // Fly map to stop
  map.flyTo([stop.lat, stop.lon], 16, { duration: 1 });

  // Open details dialog
  openCheckpointDialog(stop);
}

function openCheckpointDialog(stop) {
  editingCheckpointId = stop.id;
  editingIsCitizen = stop.source === "citizen";

  const dlg = document.getElementById("checkpointDialog");
  const title = document.getElementById("checkpointDialogTitle");
  const labelEl = document.getElementById("dlgLabel");
  const codeEl = document.getElementById("dlgCode");
  const latEl = document.getElementById("dlgLat");
  const lonEl = document.getElementById("dlgLon");
  const areaEl = document.getElementById("dlgArea");
  const wetEl = document.getElementById("dlgWet");
  const dryEl = document.getElementById("dlgDry");
  const sanEl = document.getElementById("dlgSan");
  const statusEl = document.getElementById("dlgStatus");
  const sourceEl = document.getElementById("dlgSource");
  const createdEl = document.getElementById("dlgCreated");
  const hintEl = document.getElementById("dlgReadOnlyHint");
  const closeBtn = document.getElementById("dlgBtnCancel");
  const closeXBtn = dlg.querySelector(".dialog-close");
  const editBtn = document.getElementById("dlgBtnEdit");
  const dragBtn = document.getElementById("dlgBtnDrag");
  const excludeBtn = document.getElementById("dlgBtnExclude");
  const deleteBtn = document.getElementById("dlgBtnDelete");

  title.textContent = `Checkpoint — ${stop.code}`;
  labelEl.value = stop.label || "";
  codeEl.value = stop.code || "";
  latEl.value = stop.lat;
  lonEl.value = stop.lon;
  areaEl.value = stop.area || "";
  wetEl.value = stop.wet_kg;
  dryEl.value = stop.dry_kg;
  sanEl.value = stop.san_kg;
  statusEl.textContent = stop.status;
  statusEl.className = `status-badge status-${stop.status}`;
  sourceEl.textContent = stop.source;
  createdEl.textContent = stop.createdAt || "—";

  if (closeBtn) closeBtn.onclick = () => closeDialog(dlg);
  if (closeXBtn) closeXBtn.onclick = () => closeDialog(dlg);

  if (editingIsCitizen) {
    hintEl.style.display = "block";
    labelEl.disabled = true;
    latEl.disabled = true;
    lonEl.disabled = true;
    areaEl.disabled = true;
    wetEl.disabled = true;
    dryEl.disabled = true;
    sanEl.disabled = true;
    editBtn.disabled = true;
    dragBtn.disabled = true;
    excludeBtn.disabled = true;
  } else {
    hintEl.style.display = "none";
    labelEl.disabled = false;
    latEl.disabled = false;
    lonEl.disabled = false;
    areaEl.disabled = false;
    wetEl.disabled = false;
    dryEl.disabled = false;
    sanEl.disabled = false;
    editBtn.disabled = false;
    dragBtn.disabled = false;
    excludeBtn.disabled = false;
    excludeBtn.textContent = stop.status === "excluded" ? "Include" : "Exclude";
    excludeBtn.className = `btn btn-${stop.status === "excluded" ? "success" : "secondary"} btn-sm`;
  }

  deleteBtn.onclick = () => {
    if (editingIsCitizen) {
      toast("Citizen households are read-only.", "info", 3000);
      return;
    }
    const msg = `Delete checkpoint "${stop.label}" (${stop.code})? This will remove it from the map and future plans.`;
    confirmDialog(msg, () => {
      api(`/checkpoints/${stop.id}`, { method: "DELETE" }).then(() => {
        closeDialog(dlg, null, () => {
          store.selectedStopId = null;
          loadState();
          toast("Checkpoint deleted.", "success", 3000);
        });
      }).catch((err) => {
        toast(err.detail || err.message || "Delete failed.", "error", 6000);
      });
    }, { triggerEl: deleteBtn, destructive: true, confirmLabel: "Delete", cancelLabel: "Cancel" });
  };

  editBtn.onclick = () => {
    if (editingIsCitizen) return;
    const updates = {};
    if (labelEl.value.trim() && labelEl.value.trim() !== stop.label) updates.label = labelEl.value.trim();
    if (areaEl.value.trim() !== stop.area) updates.area = areaEl.value.trim();
    const newLat = parseFloat(latEl.value);
    const newLon = parseFloat(lonEl.value);
    if (!Number.isNaN(newLat) && newLat !== stop.lat) updates.lat = newLat;
    if (!Number.isNaN(newLon) && newLon !== stop.lon) updates.lon = newLon;
    const wet = parseFloat(wetEl.value || 0);
    const dry = parseFloat(dryEl.value || 0);
    const san = parseFloat(sanEl.value || 0);
    if ((wet + dry + san) <= 0) {
      toast("At least one kg value must be greater than 0.", "error", 4000);
      return;
    }
    updates.wet_kg = wet;
    updates.dry_kg = dry;
    updates.san_kg = san;

    api(`/checkpoints/${stop.id}`, {
      method: "PATCH",
      body: JSON.stringify(updates),
    }).then(() => {
      closeDialog(dlg, null, () => {
        loadState();
        toast("Checkpoint updated.", "success", 3000);
      });
    }).catch((err) => {
      toast(err.detail || err.message || "Update failed.", "error", 6000);
    });
  };

  dragBtn.onclick = () => {
    if (editingIsCitizen) return;
    closeDialog(dlg);
    toast(`Drag the pin to relocate ${stop.code}.`, "info", 4000);
    const m = L.marker([stop.lat, stop.lon], { draggable: true }).addTo(map);
    m.bindPopup(`Drag to relocate <b>${esc(stop.code)}</b>`).openPopup();
    m.on("dragend", async (e) => {
      const newPos = e.target.getLatLng();
      try {
        await api(`/checkpoints/${stop.id}`, {
          method: "PATCH",
          body: JSON.stringify({ lat: newPos.lat, lon: newPos.lng }),
        });
        map.removeLayer(m);
        await loadState();
        toast("Checkpoint relocated.", "success", 3000);
      } catch (err) {
        m.setLatLng([stop.lat, stop.lon]);
        toast("Relocation failed — reverted.", "error", 5000);
      }
    });
  };

  excludeBtn.onclick = () => {
    if (editingIsCitizen) return;
    const willExclude = stop.status !== "excluded";
    const msg = willExclude
      ? `Exclude "${stop.label}" (${stop.code}) from the next plan?`
      : `Include "${stop.label}" (${stop.code}) in the next plan?`;
    confirmDialog(msg, () => {
      api(`/checkpoints/${stop.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !willExclude }),
      }).then(() => {
        closeDialog(dlg, null, () => {
          loadState();
          toast(willExclude ? "Checkpoint excluded." : "Checkpoint included.", "success", 3000);
        });
      }).catch((err) => {
        toast(err.detail || err.message || "Failed to update exclusion.", "error", 6000);
      });
    }, { triggerEl: excludeBtn, destructive: willExclude, confirmLabel: willExclude ? "Exclude" : "Include" });
  };

  openDialog(dlg, null, () => {
    editingCheckpointId = null;
    editingIsCitizen = false;
  });
}

// ===========================================================================
// 7. SEARCH & FILTERS
// ===========================================================================

function initSearchAndFilters() {
  const searchEl = document.getElementById("searchInput");
  const areaContainer = document.getElementById("areaChipContainer");
  const clearBtn = document.getElementById("clearFilters");
  const applyBtn = document.getElementById("applyFilters");
  const clearFromEmpty = document.getElementById("clearFiltersFromEmpty");

  // Status chips
  document.querySelectorAll(".status-chip").forEach((btn) => {
    btn.addEventListener("click", () => toggleChip(btn, "status"));
  });
  // Waste chips
  document.querySelectorAll(".waste-chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => toggleChip(btn, "wasteType"));
  });
  // Source chips
  document.querySelectorAll(".source-chip").forEach((btn) => {
    btn.addEventListener("click", () => toggleChip(btn, "source"));
  });

  if (searchEl) {
    searchEl.addEventListener("input", () => {
      store.filters.search = searchEl.value;
      recompute();
      renderStopList();
      renderMapMarkers();
      updateFilterSummary();
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", clearAllFilters);
  }
  if (applyBtn) {
    applyBtn.addEventListener("click", () => {
      recompute();
      renderStopList();
      renderMapMarkers();
      updateFilterSummary();
      toast("Filters applied.", "info", 2000);
    });
  }
  if (clearFromEmpty) {
    clearFromEmpty.addEventListener("click", clearAllFilters);
  }
}

function refreshAreaChips() {
  const areaContainer = document.getElementById("areaChipContainer");
  if (!areaContainer) return;
  const areas = getDistinctAreas(store.stops);
  const selected = new Set(store.filters.area || []);
  areaContainer.innerHTML = areas.length
    ? areas.map((a) => {
        const active = selected.has(a);
        return `<button type="button" class="chip-btn area-chip${active ? " active" : ""}" data-area="${esc(a)}" aria-pressed="${active}">${esc(a)}</button>`;
      }).join("")
    : `<span class="form-hint">No areas set</span>`;
  areaContainer.querySelectorAll(".area-chip").forEach((btn) => {
    btn.addEventListener("click", () => toggleChip(btn, "area"));
  });
}

function toggleChip(btn, filterKey) {
  const pressed = btn.getAttribute("aria-pressed") === "true";
  const newPressed = !pressed;
  btn.setAttribute("aria-pressed", String(newPressed));
  btn.classList.toggle("active", newPressed);

  const val = btn.dataset.status || btn.dataset.waste || btn.dataset.source || btn.dataset.area;
  const arr = store.filters[filterKey];
  if (newPressed) {
    if (!arr.includes(val)) arr.push(val);
  } else {
    const idx = arr.indexOf(val);
    if (idx >= 0) arr.splice(idx, 1);
  }

  recompute();
  renderStopList();
  renderMapMarkers();
  updateFilterSummary();
}

function clearAllFilters() {
  store.filters = { search: "", status: [], wasteType: [], source: [], area: [] };
  document.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.setAttribute("aria-pressed", "false");
    btn.classList.remove("active");
  });
  const searchEl = document.getElementById("searchInput");
  if (searchEl) searchEl.value = "";
  recompute();
  renderStopList();
  renderMapMarkers();
  updateFilterSummary();
  toast("Filters cleared.", "info", 2000);
}

// ===========================================================================
// 8. ROUTE TOGGLE, MAP OVERLAYS & LIVE TRACKER SIMULATOR
// ===========================================================================

function appToggleRoute(vehicleId) {
  const line = layerManager.polylines.get(vehicleId);
  if (!line) return;
  if (layerManager.layers.routes.hasLayer(line)) {
    layerManager.layers.routes.removeLayer(line);
  } else {
    layerManager.layers.routes.addLayer(line);
  }
}

function initMapOverlayControls() {
  const bindings = [
    ["layerHouseholds", "households"],
    ["layerCheckpoints", "checkpoints"],
    ["layerRoutes", "routes"],
    ["layerVehicles", "vehicles"],
  ];
  for (const [id, layerName] of bindings) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.addEventListener("click", () => {
      const next = !store.mapLayers[layerName];
      store.mapLayers[layerName] = next;
      btn.classList.toggle("active", next);
      btn.setAttribute("aria-pressed", String(next));
      layerManager.setLayerVisibility(layerName, next);
    });
  }
  const fitBtn = document.getElementById("fitToData");
  if (fitBtn) {
    fitBtn.addEventListener("click", () => layerManager.fitToData());
  }
}

let trackerSimInterval = null;

function startTrackerSim() {
  if (!store.plan || !store.plan.vehicles || store.plan.vehicles.length === 0) {
    toast("Generate a route plan before starting the tracker.", "error", 4000);
    return;
  }
  stopTrackerSim();
  const routes = store.plan.vehicles;
  const pointers = routes.map(() => 0);
  store.trackerConnected = true;
  renderTopBar();
  renderTrackerPanel();

  trackerSimInterval = setInterval(async () => {
    const alerts = [];
    for (let i = 0; i < routes.length; i++) {
      const r = routes[i];
      if (!r.polyline || r.polyline.length === 0) continue;
      const idx = pointers[i];
      const [lat, lon] = r.polyline[idx];
      try {
        const tData = await api("/tracker/telemetry", {
          method: "POST",
          body: JSON.stringify({ vehicle_id: r.vehicle, lat, lon, speed_kmh: 22.0 }),
        });
        store.liveTelemetry[r.vehicle] = tData;
        if (Array.isArray(tData.proximity_alerts)) {
          alerts.push(...tData.proximity_alerts);
        }
      } catch (_) {}
      pointers[i] = Math.min(idx + 1, r.polyline.length - 1);
    }
    const alertsEl = document.getElementById("trackerAlerts");
    if (alertsEl) {
      alertsEl.innerHTML = alerts.slice(0, 3).map((a) =>
        `<div class="alert-box">🔔 <b>${esc(a.house_code)}:</b> ${esc(a.alert)}</div>`
      ).join("");
    }
    recompute();
    renderKPICards();
    renderMapMarkers();
    renderRoutesPanel();
    renderTrackerPanel();
    renderStopList();
  }, 1000);
}

function stopTrackerSim() {
  if (trackerSimInterval) {
    clearInterval(trackerSimInterval);
    trackerSimInterval = null;
  }
  store.trackerConnected = false;
  const alertsEl = document.getElementById("trackerAlerts");
  if (alertsEl) alertsEl.innerHTML = "";
  renderTopBar();
  renderTrackerPanel();
}

function initTrackerControls() {
  const startBtn = document.getElementById("trackerStart");
  const stopBtn = document.getElementById("trackerStop");
  if (startBtn) startBtn.addEventListener("click", startTrackerSim);
  if (stopBtn) stopBtn.addEventListener("click", stopTrackerSim);
}

// ===========================================================================
// 9. POLLING & CONNECTION STATE
// ===========================================================================

function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(() => {
    if (!pollVisible) return;
    loadState();
  }, 30000);
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

// Tracker connection state from telemetry freshness
function updateTrackerConnection() {
  const now = Date.now();
  let connected = false;
  if (store.state && store.state.live_telemetry) {
    for (const [, pos] of Object.entries(store.state.live_telemetry)) {
      // Consider connected if any telemetry within last 60 s
      if (pos && Date.now() - pos.ts < 60000) {
        connected = true;
        break;
      }
    }
  }
  store.trackerConnected = connected;
  renderTopBar();
}

document.addEventListener("visibilitychange", () => {
  pollVisible = !document.hidden;
  if (pollVisible) loadState();
});

// ===========================================================================
// 10. CSV EXPORT
// ===========================================================================

function csvCell(value) {
  const s = String(value ?? "");
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

const exportCsvBtn = document.getElementById("btnExportCSV");
if (exportCsvBtn) exportCsvBtn.addEventListener("click", () => {
  if (!store.plan || !store.plan.vehicles) {
    toast("No plan to export.", "error", 3000);
    return;
  }
  let rows = ["vehicle,order,label,source,wet_kg,dry_kg,san_kg,leg_km,eta_min"];
  for (const v of store.plan.vehicles) {
    const tl = v.stop_timeline || [];
    for (let i = 0; i < v.stops.length; i++) {
      const s = v.stops[i];
      const leg = tl[i] || { leg_km: 0, eta_min: 0 };
      rows.push([
        csvCell(v.vehicle),
        csvCell(s.seq),
        csvCell(s.label || s.code),
        csvCell(s.source || ""),
        csvCell(s.wet_kg || 0),
        csvCell(s.dry_kg || 0),
        csvCell(s.san_kg || 0),
        csvCell(leg.leg_km || 0),
        csvCell(leg.eta_min || 0),
      ].join(","));
    }
  }
  const csv = rows.join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `waste-route-plan-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  toast("Plan exported to CSV.", "success", 3000);
});

// ===========================================================================
// 11. INITIALIZATION
// ===========================================================================

function init() {
  initOptimizerForm();
  initAddCheckpointMode();
  initSearchAndFilters();
  initMapOverlayControls();
  initTrackerControls();

  // Top bar collapse toggle
  const collapseToggle = document.getElementById("collapseToggle");
  const sidebar = document.getElementById("sidebar");
  const sidebarInner = document.getElementById("sidebarInner");
  if (collapseToggle && sidebar) {
    collapseToggle.addEventListener("click", () => {
      const isOpen = !sidebar.classList.contains("collapsed");
      sidebar.classList.toggle("collapsed");
      collapseToggle.setAttribute("aria-pressed", String(!isOpen));
      // After collapse/expand, invalidate map size
      setTimeout(() => layerManager.invalidateSize(), 250);
    });
  }

  // Tab switching
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");

      const tab = btn.id.replace("tab-", "panel-");
      document.querySelectorAll(".tab-panel").forEach((p) => {
        p.style.display = "none";
      });
      const panel = document.getElementById(tab);
      if (panel) panel.style.display = "block";

      // Mobile bottom tab bar sync
      document.querySelectorAll(".bottom-tab-btn").forEach((b) => {
        b.classList.remove("active");
        if (b.dataset.tab === btn.dataset.tab) b.classList.add("active");
      });

      layerManager.invalidateSize();
    });
  });

  // Mobile bottom tab bar
  document.querySelectorAll(".bottom-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tabId = `tab-${btn.dataset.tab}`;
      document.getElementById(tabId).click();
    });
  });

  // Error banner retry
  const retryBtn = document.getElementById("retryBtn");
  if (retryBtn) {
    retryBtn.addEventListener("click", () => {
      store.error = null;
      showErrorBanner(null);
      loadState();
    });
  }

  // Error banner auto-hide when state recovers
  const origLoadState = loadState;
  loadState = async () => {
    await origLoadState();
    if (!store.error) showErrorBanner(null);
  };

  // Start
  loadState();
  fetchPlan();
  startPolling();

  // Initial render after map is ready
  map.whenReady(() => {
    layerManager.invalidateSize();
  });
}

// Start when DOM is ready
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
