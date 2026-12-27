from datetime import datetime, timezone
from typing import List, Dict

from ortools.constraint_solver import pywrapcp, routing_enums_pb2
import osrm_client
from osrm_client import get_road_matrices, get_route_polyline

FUEL_RATE_L_PER_KM = 0.276
CO2_KG_PER_LITER = 2.68
FUEL_PRICE_INR = 95.0


def compute_baseline_metrics(all_points: List[Dict], active_points: List[Dict],
                             num_vehicles: int, vehicle_capacity: float) -> Dict:
    """Capacity-aware fixed-order baselines for the all-stops and confirmed-stops cases."""
    dist_all, dur_all = get_road_matrices(all_points)
    dist_conf, dur_conf = get_road_matrices(active_points)

    def fixed_metrics(points, dist, dur):
        registered = list(range(1, len(points)))
        chunk = max(1, (len(registered) + max(1, num_vehicles) - 1) // max(1, num_vehicles))
        total_dist = 0
        total_dur = 0
        loads = []
        for v in range(max(1, num_vehicles)):
            chunk_stops = registered[v * chunk:(v + 1) * chunk]
            if not chunk_stops:
                continue
            seq = [0] + chunk_stops + [0]
            loads.append(sum(float(points[i].get("demand_kg", 0) or 0) for i in chunk_stops))
            for a, b in zip(seq, seq[1:]):
                total_dist += dist[a][b]
                total_dur += dur[a][b]
            total_dur += sum(int(points[i].get("service_time", 180) or 180) for i in chunk_stops)
        return {
            "distance_km": round(total_dist / 1000.0, 2),
            "time_min": round(total_dur / 60.0, 1),
            "fuel_l": round((total_dist / 1000.0) * FUEL_RATE_L_PER_KM, 2),
            "utilization_pct": round(
                sum(min(load, vehicle_capacity) for load in loads) /
                max(1.0, len(loads) * vehicle_capacity) * 100.0, 1
            ) if loads else 0.0,
        }

    all_metrics = fixed_metrics(all_points, dist_all, dur_all)
    confirmed_metrics = fixed_metrics(active_points, dist_conf, dur_conf)
    return {
        "all_stops_distance_km": all_metrics["distance_km"],
        "all_stops_time_min": all_metrics["time_min"],
        "all_stops_fuel_l": all_metrics["fuel_l"],
        "confirmed_fixed_distance_km": confirmed_metrics["distance_km"],
        "confirmed_fixed_time_min": confirmed_metrics["time_min"],
        "confirmed_fixed_fuel_l": confirmed_metrics["fuel_l"],
        "baseline_utilization_pct": confirmed_metrics["utilization_pct"],
    }


def optimize_collection_routes(depot: Dict, checkpoints: List[Dict],
                               num_vehicles: int = 3,
                               vehicle_capacity_kg: float = 500.0,
                               max_shift_min: int = 480,
                               transfer: Dict = None,
                               time_limit_s: int = 5,
                               compartment_caps: Dict = None,
                               w_dist: float = 0.4, w_time: float = 0.3,
                               w_fuel: float = 0.2, w_emis: float = 0.1,
                               duration_factor: float = 1.5) -> Dict:
    if isinstance(num_vehicles, bool) or not isinstance(num_vehicles, int) or not 1 <= num_vehicles <= 10:
        raise ValueError("num_vehicles must be an integer from 1 to 10")
    if vehicle_capacity_kg is None or float(vehicle_capacity_kg) <= 0 or float(vehicle_capacity_kg) > 50000:
        raise ValueError("vehicle_capacity_kg must be greater than 0 and at most 50000")
    if not 30 <= max_shift_min <= 960:
        raise ValueError("max_shift_min must be between 30 and 960")
    if not 1 <= time_limit_s <= 60:
        raise ValueError("time_limit_s must be between 1 and 60")
    if sum((w_dist, w_time, w_fuel, w_emis)) <= 0:
        raise ValueError("At least one objective weight must be greater than 0")

    confirmed = [c for c in checkpoints if c.get("active", True) and c.get("confirmed_yes", True)]
    all_points = [depot] + list(checkpoints)
    transfer = transfer or {"code": "TRANSFER-1", "lat": depot["lat"], "lon": depot["lon"], "node_type": "TRANSFER"}
    if not confirmed:
        return {
            "status": "NO_DEMAND",
            "message": "No households confirmed waste for today.",
            "routes": [],
            "metrics": {"service_coverage_pct": 0.0, "confirmed_yes_houses": 0},
            "routing_source": "osrm",
            "unserved": [],
            "stale": False,
            "plan_id": None,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    usable = []
    unserved = []
    capacity = float(vehicle_capacity_kg)
    for cp in confirmed:
        demand = round(float(cp.get("demand_kg", 0) or 0), 1)
        if demand <= 0:
            unserved.append({"code": cp["code"], "reason": "Demand must be greater than zero"})
        elif demand > capacity:
            unserved.append({"code": cp["code"], "reason": f"Demand {demand:g} kg exceeds vehicle capacity {capacity:g} kg"})
        else:
            usable.append(cp)

    if not usable:
        return {
            "status": "PARTIAL",
            "message": "No confirmed stop fits the available vehicle capacity.",
            "routes": [],
            "metrics": {"confirmed_yes_houses": len(confirmed), "service_coverage_pct": 0.0,
                        "optimized_distance_km": 0.0, "vehicles_dispatched": 0},
            "routing_source": "fallback",
            "unserved": unserved,
            "stale": False,
            "plan_id": None,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    # Location 0 is depot, location 1 is transfer, usable stops start at 2.
    points = [depot, transfer] + usable
    dist_matrix, dur_matrix = get_road_matrices(points)
    source = getattr(osrm_client, "last_routing_source", "fallback")

    n = len(points)
    manager = pywrapcp.RoutingIndexManager(n, num_vehicles, [0] * num_vehicles, [1] * num_vehicles)
    routing = pywrapcp.RoutingModel(manager)

    demand10 = [0, 0] + [max(1, round(float(cp.get("demand_kg", 0)) * 10)) for cp in usable]
    cap10 = round(capacity * 10)

    def demand_callback(index):
        node = manager.IndexToNode(index)
        return demand10[node]

    demand_cb = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(demand_cb, 0, [cap10] * num_vehicles, True, "Capacity")

    max_time_s = max_shift_min * 60
    def time_callback(from_index, to_index):
        a = manager.IndexToNode(from_index)
        b = manager.IndexToNode(to_index)
        travel_s = round(dur_matrix[a][b] * duration_factor)
        service_s = 0 if a < 2 else int(usable[a - 2].get("service_time", 180) or 180)
        unloading_s = 600 if b == 1 else 0
        return travel_s + service_s + unloading_s

    time_cb = routing.RegisterTransitCallback(time_callback)
    routing.AddDimension(time_cb, 0, max_time_s, True, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    def cost_callback(from_index, to_index):
        a = manager.IndexToNode(from_index)
        b = manager.IndexToNode(to_index)
        d_m = dist_matrix[a][b]
        t_s = dur_matrix[a][b] * duration_factor
        d_km = d_m / 1000.0
        fuel = d_km * FUEL_RATE_L_PER_KM * (1.0 + 0.15 * 0.5)
        emis = fuel * CO2_KG_PER_LITER
        raw = w_dist * d_m / 1000.0 + w_time * t_s / 60.0 + w_fuel * fuel + w_emis * emis
        return max(1, round(raw * 100))

    cost_cb = routing.RegisterTransitCallback(cost_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(cost_cb)

    # Optional stop visits. Reload nodes are not used in this compatibility implementation.
    for i in range(2, n):
        routing.AddDisjunction([manager.NodeToIndex(i)], 1000000)

    search = pywrapcp.DefaultRoutingSearchParameters()
    search.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search.time_limit.seconds = time_limit_s
    solution = routing.SolveWithParameters(search)
    if not solution:
        return {
            "status": "INFEASIBLE",
            "message": "Fleet capacity or shift duration exceeded. Increase vehicles or truck capacity.",
            "routes": [],
            "metrics": {"service_coverage_pct": 0.0, "confirmed_yes_houses": len(confirmed)},
            "routing_source": source,
            "unserved": unserved + [{"code": cp["code"], "reason": "Could not fit in the current fleet plan"} for cp in usable],
            "stale": False,
            "plan_id": None,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    colors = ["#2563eb", "#16a34a", "#dc2626", "#9333ea", "#ea580c", "#0891b2", "#be123c", "#0f766e"]
    routes_output = []
    served_codes = set()
    total_dist_m = 0
    total_dur_s = 0
    for v in range(num_vehicles):
        index = routing.Start(v)
        seq_nodes = []
        route_dist_m = 0
        route_dur_s = 0
        route_load10 = 0
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            seq_nodes.append(node)
            next_index = solution.Value(routing.NextVar(index))
            next_node = manager.IndexToNode(next_index)
            route_dist_m += dist_matrix[node][next_node]
            route_dur_s += round(dur_matrix[node][next_node] * duration_factor)
            if node >= 2:
                route_load10 += demand10[node]
                served_codes.add(usable[node - 2]["code"])
            index = next_index
        seq_nodes.append(1)
        if len(seq_nodes) <= 2:
            continue

        timeline = []
        eta_s = 0
        for seq, node in enumerate(seq_nodes):
            if seq == 0:
                leg_km = 0.0
                leg_s = 0
            else:
                prev = seq_nodes[seq - 1]
                leg_km = round(dist_matrix[prev][node] / 1000.0, 2)
                leg_s = round(dur_matrix[prev][node] * duration_factor)
                eta_s += leg_s
            cp = points[node]
            if node == 0:
                kind = "depot"
                code = cp["code"]
            elif node == 1:
                kind = "transfer_end"
                code = cp["code"]
            else:
                kind = "stop"
                code = cp["code"]
            timeline.append({
                "id": cp.get("id"),
                "seq": seq,
                "code": code,
                "label": cp.get("label") or code,
                "kind": kind,
                "source": cp.get("source", "manual" if kind == "stop" else kind),
                "leg_km": leg_km,
                "leg_min": round(leg_s / 60.0, 1),
                "eta_min": round(eta_s / 60.0, 1),
                "lat": cp["lat"],
                "lon": cp["lon"],
                "waste_stream": cp.get("waste_stream", "TRANSFER"),
                "demand_kg": round(float(cp.get("demand_kg", 0) or 0), 1),
                "wet_kg": round(float(cp.get("wet_kg", cp.get("demand_kg", 0) if cp.get("waste_stream") == "WET" else 0) or 0), 1),
                "dry_kg": round(float(cp.get("dry_kg", cp.get("demand_kg", 0) if cp.get("waste_stream") == "DRY" else 0) or 0), 1),
                "san_kg": round(float(cp.get("san_kg", cp.get("demand_kg", 0) if cp.get("waste_stream") == "SANITARY" else 0) or 0), 1),
            })

        route_load_kg = route_load10 / 10.0
        route_km = route_dist_m / 1000.0
        avg_load_ratio = min(1.0, route_load_kg / capacity)
        fuel = route_km * FUEL_RATE_L_PER_KM * (1.0 + 0.15 * avg_load_ratio)
        co2 = fuel * CO2_KG_PER_LITER
        total_dist_m += route_dist_m
        total_dur_s += route_dur_s
        routes_output.append({
            "vehicle_id": f"KA-05-V{v + 1}",
            "color": colors[v % len(colors)],
            "stops_count": max(0, len(seq_nodes) - 2),
            "stop_sequence": timeline,
            "stop_timeline": timeline,
            "polyline": get_route_polyline([points[n] for n in seq_nodes]),
            "distance_km": round(route_km, 2),
            "duration_min": round(route_dur_s / 60.0, 1),
            "fuel_l": round(fuel, 2),
            "co2_kg": round(co2, 2),
            "load_kg": round(route_load_kg, 1),
            "capacity_kg": round(capacity, 1),
            "utilization_pct": round(route_load_kg / capacity * 100.0, 1),
        })

    for cp in usable:
        if cp["code"] not in served_codes:
            unserved.append({"code": cp["code"], "reason": "Not selected by the solver"})

    baseline = compute_baseline_metrics(all_points, [depot] + confirmed, num_vehicles, capacity)
    opt_km = round(total_dist_m / 1000.0, 2)
    opt_time = round(total_dur_s / 60.0, 1)
    opt_fuel = round(sum(r["fuel_l"] for r in routes_output), 2)
    all_km = max(0.01, baseline["all_stops_distance_km"])
    fixed_km = max(0.01, baseline["confirmed_fixed_distance_km"])
    served_count = len(served_codes)
    coverage = round(served_count / len(confirmed) * 100.0, 1)
    baseline_fuel = baseline["all_stops_fuel_l"]
    fuel_saved = max(0.0, baseline_fuel - opt_fuel)
    status = "PARTIAL" if unserved else "OPTIMAL"
    utilization_after = round(
        sum(r["load_kg"] for r in routes_output) /
        max(1.0, len(routes_output) * capacity) * 100.0, 1
    ) if routes_output else 0.0

    served_cps = [cp for cp in usable if cp["code"] in served_codes]
    wet_total = round(sum(float(cp.get("wet_kg") if cp.get("wet_kg") is not None else (cp.get("demand_kg", 0) if cp.get("waste_stream") == "WET" else 0) or 0) for cp in served_cps), 1)
    dry_total = round(sum(float(cp.get("dry_kg") if cp.get("dry_kg") is not None else (cp.get("demand_kg", 0) if cp.get("waste_stream") == "DRY" else 0) or 0) for cp in served_cps), 1)
    san_total = round(sum(float(cp.get("san_kg") if cp.get("san_kg") is not None else (cp.get("demand_kg", 0) if cp.get("waste_stream") == "SANITARY" else 0) or 0) for cp in served_cps), 1)
    caps = compartment_caps or {}
    wet_cap = round(float(caps.get("WET", capacity * 0.5)), 1)
    dry_cap = round(float(caps.get("DRY", capacity * 0.35)), 1)
    san_cap = round(float(caps.get("SANITARY", capacity * 0.15)), 1)

    return {
        "status": status,
        "message": "Optimized route plan generated.",
        "routes": routes_output,
        "routing_source": source,
        "unserved": unserved,
        "stale": False,
        "plan_id": f"PLAN-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "metrics": {
            "total_registered_houses": len(checkpoints),
            "confirmed_yes_houses": len(confirmed),
            "skipped_no_houses": len(checkpoints) - len(confirmed),
            "service_coverage_pct": coverage,
            "served_stops": served_count,
            "vehicles_dispatched": len(routes_output),
            "baseline_all_distance_km": baseline["all_stops_distance_km"],
            "baseline_confirmed_distance_km": baseline["confirmed_fixed_distance_km"],
            "optimized_distance_km": opt_km,
            "distance_reduction_pct": round((all_km - opt_km) / all_km * 100.0, 2),
            "reduction_vs_all_stops": round((all_km - opt_km) / all_km * 100.0, 2),
            "reduction_vs_confirmed_fixed_order": round((fixed_km - opt_km) / fixed_km * 100.0, 2),
            "baseline_time_min": baseline["all_stops_time_min"],
            "optimized_time_min": opt_time,
            "time_reduction_pct": round(
                (baseline["all_stops_time_min"] - opt_time) / max(0.01, baseline["all_stops_time_min"]) * 100.0, 2),
            "baseline_fuel_l": baseline_fuel,
            "optimized_fuel_l": opt_fuel,
            "fuel_reduction_pct": round((baseline_fuel - opt_fuel) / max(0.01, baseline_fuel) * 100.0, 2),
            "fuel_saved_l": round(fuel_saved, 2),
            "co2_saved_daily_kg": round(fuel_saved * CO2_KG_PER_LITER, 2),
            "annual_fuel_savings_inr": round(fuel_saved * FUEL_PRICE_INR * 300, 0),
            "utilization_before_pct": baseline["baseline_utilization_pct"],
            "utilization_after_pct": utilization_after,
            "compartment_utilization": {
                "WET": {"load_kg": wet_total, "capacity_kg": wet_cap},
                "DRY": {"load_kg": dry_total, "capacity_kg": dry_cap},
                "SANITARY": {"load_kg": san_total, "capacity_kg": san_cap},
            },
        },
    }
