import sqlite3
import json
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "waste_optimization.db")
USE_DATABASE = False  # Set to True to enable persistence; main.py uses in-memory STATE by default


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables matching the blueprint schema (adapted for SQLite)."""
    conn = get_connection()
    cursor = conn.cursor()

    # 1. Checkpoints (Households, Depot, Transfer Station)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code VARCHAR(30) UNIQUE NOT NULL,
            node_type VARCHAR(20) NOT NULL CHECK (node_type IN ('DEPOT', 'TRANSFER', 'HOUSEHOLD')),
            latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            snapped_lat DOUBLE PRECISION,
            snapped_lon DOUBLE PRECISION,
            confirmed_yes BOOLEAN DEFAULT 1,
            waste_stream VARCHAR(20) DEFAULT 'WET',
            demand_kg DOUBLE PRECISION DEFAULT 15.0,
            service_time_sec INT DEFAULT 180
        )
    """)

    # 2. Fleet Vehicles
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plate_no VARCHAR(20) UNIQUE NOT NULL,
            capacity_kg DOUBLE PRECISION NOT NULL,
            fuel_rate_l_per_km DOUBLE PRECISION DEFAULT 0.276,
            max_shift_sec INT DEFAULT 28800
        )
    """)

    # 3. Optimization Runs (Baseline vs Optimized Audit)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS optimization_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            total_confirmed_stops INT,
            baseline_distance_km DOUBLE PRECISION,
            optimized_distance_km DOUBLE PRECISION,
            baseline_time_min DOUBLE PRECISION,
            optimized_time_min DOUBLE PRECISION,
            baseline_fuel_l DOUBLE PRECISION,
            optimized_fuel_l DOUBLE PRECISION,
            co2_saved_kg DOUBLE PRECISION,
            utilization_before_pct DOUBLE PRECISION,
            utilization_after_pct DOUBLE PRECISION
        )
    """)

    conn.commit()
    conn.close()


def save_checkpoint(code, node_type, latitude, longitude, snapped_lat=None,
                    snapped_lon=None, confirmed_yes=True, waste_stream="WET",
                    demand_kg=15.0, service_time_sec=180):
    """Insert a new checkpoint record."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO checkpoints (code, node_type, latitude, longitude, snapped_lat, snapped_lon,
                                 confirmed_yes, waste_stream, demand_kg, service_time_sec)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (code, node_type, latitude, longitude, snapped_lat, snapped_lon,
          1 if confirmed_yes else 0, waste_stream, demand_kg, service_time_sec))
    conn.commit()
    cid = cursor.lastrowid
    conn.close()
    return cid


def get_checkpoints():
    """Fetch all checkpoints as a list of dicts."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM checkpoints ORDER BY id")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_optimization_run(total_confirmed_stops, baseline_distance_km,
                          optimized_distance_km, baseline_time_min, optimized_time_min,
                          baseline_fuel_l, optimized_fuel_l, co2_saved_kg,
                          utilization_before_pct, utilization_after_pct):
    """Insert a new optimization run record."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO optimization_runs
        (total_confirmed_stops, baseline_distance_km, optimized_distance_km,
         baseline_time_min, optimized_time_min, baseline_fuel_l, optimized_fuel_l,
         co2_saved_kg, utilization_before_pct, utilization_after_pct)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (total_confirmed_stops, baseline_distance_km, optimized_distance_km,
          baseline_time_min, optimized_time_min, baseline_fuel_l, optimized_fuel_l,
          co2_saved_kg, utilization_before_pct, utilization_after_pct))
    conn.commit()
    rid = cursor.lastrowid
    conn.close()
    return rid


def get_optimization_runs():
    """Fetch all optimization runs, newest first."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM optimization_runs ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]