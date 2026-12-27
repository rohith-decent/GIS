from typing import List, Dict

SERVICE_TIME_STOP_SEC = 180       # 3 min per stop
SERVICE_TIME_TRANSFER_SEC = 600   # 10 min unloading at the transfer station


def route_timeline(route: Dict, ctx: Dict) -> List[Dict]:
    """
    Compute per-stop leg distance (km), leg duration (min), and cumulative ETA (min)
    for a route, using the existing road-network matrices.

    Args:
        route: A route dict whose stops are under ``stops`` or ``stop_sequence``.
               Each stop must carry ``code`` (to look up its matrix index) and
               ``seq`` (for ordering).
        ctx: Context dict with:
            - dist_matrix: List[List[int]]  distance in meters
            - dur_matrix:  List[List[int]]  duration in seconds
            - index_by_code: Dict[str, int] mapping stop code -> matrix index
            - service_times_by_code: Dict[str, int] service time seconds per code
              (depot and regular stops use SERVICE_TIME_STOP_SEC;
               the transfer station uses SERVICE_TIME_TRANSFER_SEC)

    Returns:
        List of dicts, one per stop in route order, each with:
            code, leg_km, leg_min, eta_min.
        The first stop (depot) has leg_km=0, leg_min=0, eta_min=0.
        eta_min is non-decreasing along the route.
    """
    stops_key = "stops" if "stops" in route else "stop_sequence"
    stops = sorted(route.get(stops_key, []), key=lambda s: s.get("seq", 0))

    dist_matrix = ctx["dist_matrix"]
    dur_matrix = ctx["dur_matrix"]
    index_by_code = ctx["index_by_code"]
    service_times = ctx["service_times_by_code"]

    timeline: List[Dict] = []
    eta_min = 0.0
    prev_idx = None

    for stop in stops:
        code = stop.get("code")
        idx = index_by_code.get(code)

        entry: Dict = {
            "code": code,
            "leg_km": 0.0,
            "leg_min": 0.0,
            "eta_min": round(eta_min, 1),
        }

        if prev_idx is not None and idx is not None:
            leg_m = dist_matrix[prev_idx][idx]
            leg_s = dur_matrix[prev_idx][idx]
            prev_code = timeline[-1]["code"] if timeline else None
            svc_s = service_times.get(prev_code, SERVICE_TIME_STOP_SEC)
            entry["leg_km"] = round(leg_m / 1000.0, 3)
            entry["leg_min"] = round((leg_s + svc_s) / 60.0, 1)
            eta_min += entry["leg_min"]
            entry["eta_min"] = round(eta_min, 1)

        timeline.append(entry)
        prev_idx = idx

    return timeline
