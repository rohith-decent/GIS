from typing import List, Dict
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from osrm_client import get_road_matrices, get_route_polyline
from routing import route_timeline

FUEL_RATE_L_PER_KM = 0.276
CO2_KG_PER_LITER = 2.68
FUEL_PRICE_INR = 95.0


def compute_baseline_metrics(all_points: List[Dict], active_points: List[Dict],
                             num_vehicles: int, vehicle_capacity: float) -> Dict:
    """
    Simulates conventional municipal fixed routes:
    1. All-Stops Fixed Route (visits every registered house regardless of Yes/No)
    2. Confirmed-Only Fixed Order (skips No houses, but uses unoptimized sequential order)
    """
    # Baseline 1: All registered points visited in fixed ID order
    dist_all, dur_all = get_road_matrices(all_points)
    total_dist_all_m = 0
    total_dur_all_s = 0

    households_all = [i for i in range(1, len(all_points))]
    chunk_size = max(1, (len(households_all) + num_vehicles - 1) // num_vehicles)
    for v in range(num_vehicles):
        chunk = households_all[v * chunk_size:(v + 1) * chunk_size]
        if not chunk:
            continue
        seq = [0] + chunk + [0]
        for k in range(len(seq) - 1):
            total_dist_all_m += dist_all[seq[k]][seq[k + 1]]
            total_dur_all_s += dur_all[seq[k]][seq[k + 1]]
        total_dur_all_s += sum(all_points[idx].get("service_time", 180) for idx in chunk)

    # Baseline 2: Only confirmed ("YES") points visited in fixed registration order
    dist_conf, dur_conf = get_road_matrices(active_points)
    total_dist_conf_m = 0
    total_dur_conf_s = 0
    households_conf = [i for i in range(1, len(active_points))]
    chunk_conf = max(1, (len(households_conf) + num_vehicles - 1) // num_vehicles)
    for v in range(num_vehicles):
        chunk = households_conf[v * chunk_conf:(v + 1) * chunk_conf]
        if not chunk:
            continue
        seq = [0] + chunk + [0]
        for k in range(len(seq) - 1):
            total_dist_conf_m += dist_conf[seq[k]][seq[k + 1]]
            total_dur_conf_s += dur_conf[seq[k]][seq[k + 1]]
        total_dur_conf_s += sum(active_points[idx].get("service_time", 180) for idx in chunk)

    total_waste = sum(p.get("demand_kg", 0) for p in active_points[1:])
    baseline_util = min(100.0, (total_waste / max(1.0, num_vehicles * vehicle_capacity)) * 100.0)

    return {
        "all_stops_distance_km": round(total_dist_all_m / 1000.0, 2),
        "all_stops_time_min": round(total_dur_all_s / 60.0, 1),
        "all_stops_fuel_l": round((total_dist_all_m / 1000.0) * FUEL_RATE_L_PER_KM, 2),
        "confirmed_fixed_distance_km": round(total_dist_conf_m / 1000.0, 2),
        "confirmed_fixed_time_min": round(total_dur_conf_s / 60.0, 1),
        "confirmed_fixed_fuel_l": round((total_dist_conf_m / 1000.0) * FUEL_RATE_L_PER_KM, 2),
        "baseline_utilization_pct": round(baseline_util, 1)
    }


def optimize_collection_routes(depot: Dict, checkpoints: List[Dict],
                               num_vehicles: int = 3,
                               vehicle_capacity_kg: float = 500.0,
                               max_shift_min: int = 480) -> Dict:
    """
    Runs Google OR-Tools CVRP on citizen-confirmed ('YES') checkpoints.
    Index 0 is always the Municipal Depot.
    """
    confirmed_stops = [c for c in checkpoints if c.get("confirmed_yes", True)]
    all_points = [depot] + checkpoints
    active_points = [depot] + confirmed_stops

    if not confirmed_stops:
        return {
            "status": "NO_DEMAND",
            "message": "No households confirmed waste for today. Zero truck dispatches required.",
            "routes": [],
            "metrics": {}
        }

    # Step 1: Compute asymmetric road-network matrices
    dist_matrix, dur_matrix = get_road_matrices(active_points)
    n = len(active_points)

    # Step 2: Initialize Google OR-Tools Routing Model
    manager = pywrapcp.RoutingIndexManager(n, num_vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)

    # Multi-objective cost callback: Distance (m) + Time weight
    def cost_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        distance_cost = dist_matrix[from_node][to_node]
        time_cost = dur_matrix[from_node][to_node] * 2  # Balanced multi-objective weighting
        return int(distance_cost + time_cost)

    transit_cb_idx = routing.RegisterTransitCallback(cost_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # Capacity Constraint
    demands = [0] + [int(p.get("demand_kg", 15)) for p in confirmed_stops]

    def demand_callback(from_index):
        return demands[manager.IndexToNode(from_index)]

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        [int(vehicle_capacity_kg)] * num_vehicles,
        True,
        "Capacity"
    )

    # Shift Duration Constraint
    service_times = [0] + [int(p.get("service_time", 180)) for p in confirmed_stops]

    def time_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return int(dur_matrix[from_node][to_node] + service_times[from_node])

    time_cb_idx = routing.RegisterTransitCallback(time_callback)
    routing.AddDimension(
        time_cb_idx,
        600,
        max_shift_min * 60,
        True,
        "Time"
    )

    # Search Parameters: Path Cheapest Arc + Guided Local Search
    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    search_params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search_params.time_limit.seconds = 5

    solution = routing.SolveWithParameters(search_params)
    if not solution:
        return {
            "status": "INFEASIBLE",
            "message": "Fleet capacity or shift duration exceeded. Increase vehicles or truck capacity.",
            "routes": [],
            "metrics": {}
        }

    # Context for route timeline computation (additive per-stop fields)
    index_by_code = {active_points[idx]["code"]: idx for idx in range(n)}
    service_times_by_code = {
        active_points[idx]["code"]: service_times[idx] for idx in range(n)
    }
    timeline_ctx = {
        "dist_matrix": dist_matrix,
        "dur_matrix": dur_matrix,
        "index_by_code": index_by_code,
        "service_times_by_code": service_times_by_code,
    }

    # Step 3: Extract Routes, Street Geometries & Per-Vehicle Stats
    colors = ["#2563eb", "#16a34a", "#dc2626", "#9333ea", "#ea580c", "#0891b2"]
    routes_output = []
    total_opt_dist_m = 0
    total_opt_dur_s = 0
    vehicles_used = 0
    total_waste_collected = 0.0

    for v in range(num_vehicles):
        index = routing.Start(v)
        node_indices = []
        route_dist_m = 0
        route_dur_s = 0
        route_load_kg = 0.0

        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            node_indices.append(node)
            next_index = solution.Value(routing.NextVar(index))
            next_node = manager.IndexToNode(next_index)
            route_dist_m += dist_matrix[node][next_node]
            route_dur_s += dur_matrix[node][next_node] + service_times[node]
            if node != 0:
                route_load_kg += demands[node]
            index = next_index

        node_indices.append(0)  # Return to Depot

        if len(node_indices) > 2:  # Active route with at least 1 stop
            vehicles_used += 1
            total_opt_dist_m += route_dist_m
            total_opt_dur_s += route_dur_s
            total_waste_collected += route_load_kg

            ordered_waypoints = [active_points[idx] for idx in node_indices]
            street_polyline = get_route_polyline(ordered_waypoints)
            route_dist_km = round(route_dist_m / 1000.0, 2)
            route_fuel_l = round(route_dist_km * FUEL_RATE_L_PER_KM, 2)

            routes_output.append({
                "vehicle_id": f"KA-05-V{v + 1}",
                "color": colors[v % len(colors)],
                "stops_count": len(node_indices) - 2,
                "stop_sequence": [
                    {
                        "seq": seq_idx,
                        "code": active_points[idx]["code"],
                        "lat": active_points[idx]["lat"],
                        "lon": active_points[idx]["lon"],
                        "waste_stream": active_points[idx].get("waste_stream", "DEPOT"),
                        "demand_kg": active_points[idx].get("demand_kg", 0)
                    }
                    for seq_idx, idx in enumerate(node_indices)
                ],
                # Additive per-stop timeline fields (leg_km, leg_min, eta_min)
                "stop_timeline": route_timeline(
                    {"stop_sequence": [
                        {
                            "seq": seq_idx,
                            "code": active_points[idx]["code"],
                            "lat": active_points[idx]["lat"],
                            "lon": active_points[idx]["lon"],
                        }
                        for seq_idx, idx in enumerate(node_indices)
                    ]},
                    timeline_ctx,
                ),
                "polyline": street_polyline,
                "distance_km": route_dist_km,
                "duration_min": round(route_dur_s / 60.0, 1),
                "fuel_l": route_fuel_l,
                "load_kg": round(route_load_kg, 1),
                "capacity_kg": vehicle_capacity_kg,
                "utilization_pct": round((route_load_kg / vehicle_capacity_kg) * 100.0, 1)
            })

    # Step 4: Baseline vs. Optimized KPI Audit
    baseline = compute_baseline_metrics(
        all_points, active_points, max(1, vehicles_used), vehicle_capacity_kg
    )

    opt_dist_km = round(total_opt_dist_m / 1000.0, 2)
    opt_time_min = round(total_opt_dur_s / 60.0, 1)
    opt_fuel_l = round(opt_dist_km * FUEL_RATE_L_PER_KM, 2)

    base_dist = max(0.01, baseline["all_stops_distance_km"])
    base_fuel = max(0.01, baseline["all_stops_fuel_l"])
    base_time = max(0.01, baseline["all_stops_time_min"])

    dist_saving_pct = round(((base_dist - opt_dist_km) / base_dist) * 100.0, 2)
    fuel_saving_pct = round(((base_fuel - opt_fuel_l) / base_fuel) * 100.0, 2)
    time_saving_pct = round(((base_time - opt_time_min) / base_time) * 100.0, 2)
    fuel_saved_l = round(max(0.0, base_fuel - opt_fuel_l), 2)
    co2_saved_kg = round(fuel_saved_l * CO2_KG_PER_LITER, 2)
    annual_inr_saved = round(fuel_saved_l * FUEL_PRICE_INR * 300, 0)

    avg_opt_util = round(
        (total_waste_collected / max(1.0, vehicles_used * vehicle_capacity_kg)) * 100.0, 1
    )

    return {
        "status": "OPTIMAL",
        "routes": routes_output,
        "metrics": {
            "total_registered_houses": len(checkpoints),
            "confirmed_yes_houses": len(confirmed_stops),
            "skipped_no_houses": len(checkpoints) - len(confirmed_stops),
            "service_coverage_pct": 100.0,
            "vehicles_dispatched": vehicles_used,
            "baseline_all_distance_km": baseline["all_stops_distance_km"],
            "baseline_confirmed_distance_km": baseline["confirmed_fixed_distance_km"],
            "optimized_distance_km": opt_dist_km,
            "distance_reduction_pct": dist_saving_pct,
            "baseline_time_min": baseline["all_stops_time_min"],
            "optimized_time_min": opt_time_min,
            "time_reduction_pct": time_saving_pct,
            "baseline_fuel_l": baseline["all_stops_fuel_l"],
            "optimized_fuel_l": opt_fuel_l,
            "fuel_reduction_pct": fuel_saving_pct,
            "co2_saved_daily_kg": co2_saved_kg,
            "annual_fuel_savings_inr": annual_inr_saved,
            "utilization_before_pct": baseline["baseline_utilization_pct"],
            "utilization_after_pct": avg_opt_util
        }
    }