-- ============================================================================
-- EV Charging Station Usage & Load Analytics
-- 3NF Normalized Relational Schema + 4 Analytical Views (SQLite)
-- ============================================================================

PRAGMA foreign_keys = ON;

DROP VIEW IF EXISTS v_charger_utilization;
DROP VIEW IF EXISTS v_user_charging_history;
DROP VIEW IF EXISTS v_hourly_demand_profile;
DROP VIEW IF EXISTS v_station_load_summary;

DROP TABLE IF EXISTS charging_sessions;
DROP TABLE IF EXISTS vehicles;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS tariffs;
DROP TABLE IF EXISTS chargers;
DROP TABLE IF EXISTS stations;

-- 1. Stations (Master table for charging hubs)
CREATE TABLE stations (
    station_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT    NOT NULL,
    city             TEXT    NOT NULL,
    address          TEXT    NOT NULL,
    grid_capacity_kw REAL    NOT NULL CHECK (grid_capacity_kw > 0),
    operator_name    TEXT    NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Maintenance', 'Offline'))
);

-- 2. Chargers (Physical EVSE units belonging to a station)
CREATE TABLE chargers (
    charger_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id     INTEGER NOT NULL,
    connector_type TEXT    NOT NULL CHECK (connector_type IN ('CCS2', 'CHAdeMO', 'Type 2', 'GB/T')),
    max_power_kw   REAL    NOT NULL CHECK (max_power_kw > 0),
    status         TEXT    NOT NULL DEFAULT 'Available' CHECK (status IN ('Available', 'In Use', 'Faulted')),
    FOREIGN KEY (station_id) REFERENCES stations(station_id) ON DELETE CASCADE
);

-- 3. Tariffs (Pricing plans & peak-hour multipliers)
CREATE TABLE tariffs (
    tariff_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_name       TEXT    NOT NULL UNIQUE,
    rate_per_kwh    REAL    NOT NULL CHECK (rate_per_kwh > 0),
    peak_multiplier REAL    NOT NULL DEFAULT 1.25 CHECK (peak_multiplier >= 1.0),
    peak_start_hour INTEGER NOT NULL CHECK (peak_start_hour BETWEEN 0 AND 23),
    peak_end_hour   INTEGER NOT NULL CHECK (peak_end_hour BETWEEN 0 AND 23)
);

-- 4. Users (Registered EV drivers)
CREATE TABLE users (
    user_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name       TEXT    NOT NULL,
    email           TEXT    NOT NULL UNIQUE,
    phone           TEXT    NOT NULL,
    membership_tier TEXT    NOT NULL DEFAULT 'Standard' CHECK (membership_tier IN ('Standard', 'Plus', 'Fleet')),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 5. Vehicles (EVs owned by users; 1 user -> N vehicles)
CREATE TABLE vehicles (
    vehicle_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id              INTEGER NOT NULL,
    make                 TEXT    NOT NULL,
    model                TEXT    NOT NULL,
    battery_capacity_kwh REAL    NOT NULL CHECK (battery_capacity_kwh > 0),
    license_plate        TEXT    NOT NULL UNIQUE,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- 6. Charging Sessions (Transactional fact table)
CREATE TABLE charging_sessions (
    session_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    charger_id     INTEGER NOT NULL,
    vehicle_id     INTEGER NOT NULL,
    tariff_id      INTEGER NOT NULL,
    start_time     TEXT    NOT NULL,
    end_time       TEXT    NOT NULL,
    energy_kwh     REAL    NOT NULL CHECK (energy_kwh >= 0),
    peak_load_kw   REAL    NOT NULL CHECK (peak_load_kw >= 0),
    total_cost     REAL    NOT NULL CHECK (total_cost >= 0),
    payment_status TEXT    NOT NULL DEFAULT 'Paid' CHECK (payment_status IN ('Paid', 'Pending', 'Failed')),
    FOREIGN KEY (charger_id) REFERENCES chargers(charger_id) ON DELETE CASCADE,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
    FOREIGN KEY (tariff_id)  REFERENCES tariffs(tariff_id)  ON DELETE RESTRICT
);

-- ============================================================================
-- 4 Analytical SQL Views
-- ============================================================================

-- View 1: Station Load & Revenue Summary
CREATE VIEW v_station_load_summary AS
SELECT
    s.station_id,
    s.name AS station_name,
    s.city,
    s.grid_capacity_kw,
    COUNT(cs.session_id) AS total_sessions,
    ROUND(COALESCE(SUM(cs.energy_kwh), 0), 2) AS total_energy_kwh,
    ROUND(COALESCE(SUM(cs.total_cost), 0), 2) AS total_revenue,
    ROUND(COALESCE(MAX(cs.peak_load_kw), 0), 2) AS max_observed_load_kw,
    ROUND(COALESCE(MAX(cs.peak_load_kw), 0) * 100.0 / s.grid_capacity_kw, 1) AS peak_grid_utilization_pct
FROM stations s
LEFT JOIN chargers c ON s.station_id = c.station_id
LEFT JOIN charging_sessions cs ON c.charger_id = cs.charger_id
GROUP BY s.station_id, s.name, s.city, s.grid_capacity_kw;

-- View 2: Hourly Demand Profile
CREATE VIEW v_hourly_demand_profile AS
SELECT
    CAST(strftime('%H', start_time) AS INTEGER) AS hour_of_day,
    COUNT(session_id) AS session_count,
    ROUND(SUM(energy_kwh), 2) AS total_energy_kwh,
    ROUND(AVG(peak_load_kw), 2) AS avg_peak_load_kw,
    ROUND(SUM(total_cost), 2) AS total_revenue
FROM charging_sessions
GROUP BY hour_of_day
ORDER BY hour_of_day;

-- View 3: Complete User Charging History
CREATE VIEW v_user_charging_history AS
SELECT
    u.user_id,
    u.full_name,
    u.membership_tier,
    v.make || ' ' || v.model AS vehicle_name,
    v.license_plate,
    s.name AS station_name,
    c.connector_type,
    t.plan_name AS tariff_plan,
    cs.session_id,
    cs.start_time,
    cs.end_time,
    cs.energy_kwh,
    cs.peak_load_kw,
    cs.total_cost,
    cs.payment_status
FROM charging_sessions cs
JOIN vehicles v ON cs.vehicle_id = v.vehicle_id
JOIN users u ON v.user_id = u.user_id
JOIN chargers c ON cs.charger_id = c.charger_id
JOIN stations s ON c.station_id = s.station_id
JOIN tariffs t ON cs.tariff_id = t.tariff_id;

-- View 4: Charger Utilization & Duration Metrics
CREATE VIEW v_charger_utilization AS
SELECT
    c.charger_id,
    s.name AS station_name,
    c.connector_type,
    c.max_power_kw,
    c.status,
    COUNT(cs.session_id) AS total_sessions,
    ROUND(COALESCE(SUM(cs.energy_kwh), 0), 2) AS total_energy_kwh,
    ROUND(COALESCE(AVG((julianday(cs.end_time) - julianday(cs.start_time)) * 1440.0), 0), 1) AS avg_duration_mins
FROM chargers c
JOIN stations s ON c.station_id = s.station_id
LEFT JOIN charging_sessions cs ON c.charger_id = cs.charger_id
GROUP BY c.charger_id, s.name, c.connector_type, c.max_power_kw, c.status;
