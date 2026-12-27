import math
import os
import requests
from typing import List, Dict, Tuple

OSRM_BASE_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
USE_OSRM = os.environ.get("USE_OSRM", "1") != "0"
_matrix_cache = {}
last_routing_source = "fallback"


def osrm_enabled() -> bool:
    return USE_OSRM


def snap_to_nearest_road(lat: float, lon: float) -> Tuple[float, float, str, float]:
    """Snaps a manual map click coordinate to the nearest drivable OSM road segment."""
    if not USE_OSRM:
        return round(lat, 6), round(lon, 6), "fallback", 0.0
    try:
        url = f"{OSRM_BASE_URL}/nearest/v1/driving/{lon},{lat}?number=1"
        resp = requests.get(url, timeout=4)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("waypoints"):
                snapped_lon, snapped_lat = data["waypoints"][0]["location"]
                distance = haversine_meters(lat, lon, snapped_lat, snapped_lon)
                return round(snapped_lat, 6), round(snapped_lon, 6), "osrm", round(distance, 1)
    except Exception:
        pass
    return round(lat, 6), round(lon, 6), "fallback", 0.0


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_road_matrices(points: List[Dict]) -> Tuple[List[List[int]], List[List[int]]]:
    """
    Returns asymmetric distance_matrix (meters) and duration_matrix (seconds)
    over the real OpenStreetMap road network.
    """
    global last_routing_source
    n = len(points)
    if n < 2:
        return [[0]], [[0]]

    points = points[:90]
    n = len(points)
    key = (USE_OSRM, tuple((round(p["lat"], 6), round(p["lon"], 6)) for p in points))
    if key in _matrix_cache:
        dist_m, dur_m, cached_source = _matrix_cache[key]
        last_routing_source = cached_source
        return dist_m, dur_m

    coords_str = ";".join([f"{p['lon']},{p['lat']}" for p in points])
    if not USE_OSRM:
        last_routing_source = "fallback"
        dist_m, dur_m = _fallback_matrices(points)
        _matrix_cache[key] = (dist_m, dur_m, "fallback")
        return dist_m, dur_m
    try:
        url = f"{OSRM_BASE_URL}/table/v1/driving/{coords_str}?annotations=distance,duration"
        resp = requests.get(url, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("code") == "Ok":
                raw_dist = data["distances"]
                raw_dur = data["durations"]
                dist_matrix = []
                dur_matrix = []
                for i in range(n):
                    dist_row = []
                    dur_row = []
                    for j in range(n):
                        if i == j:
                            dist_row.append(0)
                            dur_row.append(0)
                        elif raw_dist[i][j] is None:
                            d = int(haversine_meters(points[i]["lat"], points[i]["lon"], points[j]["lat"], points[j]["lon"]) * 1.35)
                            dist_row.append(max(d, 50))
                            dur_row.append(max(int(d / ((20.0 * 1000.0) / 3600.0)), 10))
                        else:
                            dist_row.append(round(float(raw_dist[i][j])))
                            dur_row.append(round(float(raw_dur[i][j] or 0)))
                    dist_matrix.append(dist_row)
                    dur_matrix.append(dur_row)
                result = (dist_matrix, dur_matrix)
                _matrix_cache[key] = (dist_matrix, dur_matrix, "osrm")
                last_routing_source = "osrm"
                return result
    except Exception:
        pass

    # Fallback: Road-factor adjusted Haversine matrix (1.35x tortuosity)
    dist_m, dur_m = _fallback_matrices(points)
    last_routing_source = "fallback"
    _matrix_cache[key] = (dist_m, dur_m, "fallback")
    return dist_m, dur_m


def _fallback_matrices(points: List[Dict]) -> Tuple[List[List[int]], List[List[int]]]:
    n = len(points)
    dist_matrix = [[0] * n for _ in range(n)]
    dur_matrix = [[0] * n for _ in range(n)]
    avg_speed_mps = 20.0 * 1000.0 / 3600.0  # 20 km/h urban compactor speed
    for i in range(n):
        for j in range(n):
            if i != j:
                d = int(haversine_meters(points[i]["lat"], points[i]["lon"],
                                         points[j]["lat"], points[j]["lon"]) * 1.35)
                dist_matrix[i][j] = max(d, 50)
                dur_matrix[i][j] = max(int(d / avg_speed_mps), 10)
    return dist_matrix, dur_matrix


def get_route_polyline(ordered_points: List[Dict]) -> List[List[float]]:
    """Fetches actual turn-by-turn street geometry (GeoJSON coordinates) for Leaflet."""
    if len(ordered_points) < 2 or not USE_OSRM:
        return [[p["lat"], p["lon"]] for p in ordered_points]

    coords_str = ";".join([f"{p['lon']},{p['lat']}" for p in ordered_points])
    try:
        url = f"{OSRM_BASE_URL}/route/v1/driving/{coords_str}?overview=full&geometries=geojson"
        resp = requests.get(url, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("code") == "Ok" and data.get("routes"):
                coords = data["routes"][0]["geometry"]["coordinates"]
                # Convert [lon, lat] from GeoJSON to [lat, lon] for Leaflet
                return [[c[1], c[0]] for c in coords]
    except Exception:
        pass

    return [[p["lat"], p["lon"]] for p in ordered_points]