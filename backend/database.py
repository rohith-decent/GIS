import sqlite3
import json
import os

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "waste_optimization.db"))
USE_DATABASE = True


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

    # Idempotent migration: add `area` and `active` columns if missing.
    # SQLite has no ADD COLUMN IF NOT EXISTS, so check via PRAGMA table_info.
    cursor.execute("PRAGMA table_info(checkpoints)")
    existing_columns = {row[1] for row in cursor.fetchall()}
    if "area" not in existing_columns:
        cursor.execute("ALTER TABLE checkpoints ADD COLUMN area TEXT")
    if "active" not in existing_columns:
        cursor.execute("ALTER TABLE checkpoints ADD COLUMN active BOOLEAN NOT NULL DEFAULT TRUE")
    if "created_at" not in existing_columns:
        cursor.execute("ALTER TABLE checkpoints ADD COLUMN created_at TEXT")
    if "service_time" not in existing_columns and "service_time_sec" not in existing_columns:
        cursor.execute("ALTER TABLE checkpoints ADD COLUMN service_time INTEGER NOT NULL DEFAULT 180")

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
                    demand_kg=15.0, service_time_sec=180, area=None, active=True,
                    created_at=None):
    """Insert a new checkpoint record."""
    conn = get_connection()
    cursor = conn.cursor()
    if created_at is None:
        created_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat().replace("+00:00", "Z")
    cursor.execute("""
        INSERT INTO checkpoints (code, node_type, latitude, longitude, snapped_lat, snapped_lon,
                                 confirmed_yes, waste_stream, demand_kg, service_time_sec, area, active, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (code, node_type, latitude, longitude, snapped_lat, snapped_lon,
          1 if confirmed_yes else 0, waste_stream, demand_kg, service_time_sec,
          area, 1 if active else 0, created_at))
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


def get_checkpoint_by_id(checkpoint_id):
    """Fetch a single checkpoint by id, or None if not found."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM checkpoints WHERE id = ?", (checkpoint_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def update_checkpoint(checkpoint_id, **fields):
    """Update fields on a checkpoint by id. Returns True if a row was updated."""
    if not fields:
        return False
    allowed = {"code", "label", "lat", "lon", "wet_kg", "dry_kg", "san_kg",
               "area", "active", "confirmed_yes", "waste_stream", "demand_kg",
               "snapped_lat", "snapped_lon"}
    updates = []
    params = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        column = key
        if key == "lat":
            column = "latitude"
        elif key == "lon":
            column = "longitude"
        elif key == "label":
            column = "code"
        elif key in ("active", "confirmed_yes"):
            value = 1 if value else 0
        updates.append(f"{column} = ?")
        params.append(value)
    if not updates:
        return False
    params.append(checkpoint_id)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        f"UPDATE checkpoints SET {', '.join(updates)} WHERE id = ?",
        params,
    )
    rowcount = cursor.rowcount
    conn.commit()
    conn.close()
    return rowcount > 0


def update_checkpoint_by_code(code, **fields):
    """Update fields on a checkpoint matched by code. Returns True if updated."""
    if not fields:
        return False
    allowed = {"code", "label", "lat", "lon", "area", "active",
               "confirmed_yes", "waste_stream", "demand_kg",
               "snapped_lat", "snapped_lon"}
    updates = []
    params = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        column = key
        if key == "lat":
            column = "latitude"
        elif key == "lon":
            column = "longitude"
        elif key == "label":
            column = "code"
        elif key in ("active", "confirmed_yes"):
            value = 1 if value else 0
        updates.append(f"{column} = ?")
        params.append(value)
    if not updates:
        return False
    params.append(code)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        f"UPDATE checkpoints SET {', '.join(updates)} WHERE code = ?",
        params,
    )
    rowcount = cursor.rowcount
    conn.commit()
    conn.close()
    return rowcount > 0


def delete_checkpoint_by_code(code):
    """Delete a checkpoint by code. Returns True if a row was deleted."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM checkpoints WHERE code = ?", (code,))
    rowcount = cursor.rowcount
    conn.commit()
    conn.close()
    return rowcount > 0


def clear_household_checkpoints():
    """Delete all household checkpoints from the database."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM checkpoints WHERE node_type = 'HOUSEHOLD'")
    rowcount = cursor.rowcount
    conn.commit()
    conn.close()
    return rowcount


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