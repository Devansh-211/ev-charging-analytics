from datetime import datetime
from pathlib import Path
from flask import Flask, jsonify, render_template, request
from db import get_db

app = Flask(__name__)

VIVA_QUERIES = [
    {
        "id": "q1",
        "title": "1. Station Load & Grid Utilization (SQL View + Aggregation)",
        "description": "Queries v_station_load_summary to compare max observed load against each station's grid capacity.",
        "sql": """SELECT station_name, city, grid_capacity_kw, total_sessions,
       total_energy_kwh, total_revenue, max_observed_load_kw,
       peak_grid_utilization_pct
FROM v_station_load_summary
ORDER BY total_energy_kwh DESC;""",
    },
    {
        "id": "q2",
        "title": "2. Top 5 High-Consumption EV Drivers (Subquery + Join + Aggregation)",
        "description": "Finds users whose total energy consumption exceeds the overall average user consumption.",
        "sql": """SELECT u.full_name, u.membership_tier,
       COUNT(cs.session_id) AS sessions,
       ROUND(SUM(cs.energy_kwh), 2) AS total_kwh,
       ROUND(SUM(cs.total_cost), 2) AS total_spent
FROM users u
JOIN vehicles v ON u.user_id = v.user_id
JOIN charging_sessions cs ON v.vehicle_id = cs.vehicle_id
GROUP BY u.user_id, u.full_name, u.membership_tier
HAVING SUM(cs.energy_kwh) > (
    SELECT AVG(user_total)
    FROM (
        SELECT SUM(cs2.energy_kwh) AS user_total
        FROM vehicles v2
        JOIN charging_sessions cs2 ON v2.vehicle_id = cs2.vehicle_id
        GROUP BY v2.user_id
    )
)
ORDER BY total_kwh DESC
LIMIT 5;""",
    },
    {
        "id": "q3",
        "title": "3. Hourly Load Profile (SQL View)",
        "description": "Aggregates charging sessions by hour of day to identify peak grid demand windows.",
        "sql": """SELECT hour_of_day, session_count, total_energy_kwh, avg_peak_load_kw, total_revenue
FROM v_hourly_demand_profile
ORDER BY hour_of_day ASC;""",
    },
    {
        "id": "q4",
        "title": "4. Connector Type Performance (Multi-Table Join + GROUP BY)",
        "description": "Compares energy delivered and average peak load across CCS2, CHAdeMO, Type 2, and GB/T chargers.",
        "sql": """SELECT c.connector_type,
       COUNT(cs.session_id) AS session_count,
       ROUND(SUM(cs.energy_kwh), 2) AS total_energy_kwh,
       ROUND(AVG(cs.peak_load_kw), 2) AS avg_peak_kw,
       ROUND(SUM(cs.total_cost), 2) AS total_revenue
FROM chargers c
LEFT JOIN charging_sessions cs ON c.charger_id = cs.charger_id
GROUP BY c.connector_type
ORDER BY total_energy_kwh DESC;""",
    },
]


@app.route("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------------------
# Reference / Master Data Endpoints
# ---------------------------------------------------------------------------
@app.route("/api/stations", methods=["GET"])
def get_stations():
    conn = get_db()
    rows = conn.execute("SELECT * FROM stations ORDER BY station_id").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/chargers", methods=["GET"])
def get_chargers():
    conn = get_db()
    rows = conn.execute(
        """
        SELECT c.*, s.name AS station_name, s.city
        FROM chargers c
        JOIN stations s ON c.station_id = s.station_id
        ORDER BY c.charger_id
        """
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/vehicles", methods=["GET"])
def get_vehicles():
    conn = get_db()
    rows = conn.execute(
        """
        SELECT v.*, u.full_name AS owner_name
        FROM vehicles v
        JOIN users u ON v.user_id = u.user_id
        ORDER BY v.vehicle_id
        """
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/tariffs", methods=["GET"])
def get_tariffs():
    conn = get_db()
    rows = conn.execute("SELECT * FROM tariffs ORDER BY tariff_id").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# ---------------------------------------------------------------------------
# CRUD Endpoints for Charging Sessions
# ---------------------------------------------------------------------------
@app.route("/api/sessions", methods=["GET"])
def list_sessions():
    limit = request.args.get("limit", default=50, type=int)
    conn = get_db()
    rows = conn.execute(
        """
        SELECT * FROM v_user_charging_history
        ORDER BY start_time DESC, session_id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/sessions", methods=["POST"])
def create_session():
    data = request.get_json(force=True)
    required = ["charger_id", "vehicle_id", "tariff_id", "energy_kwh", "peak_load_kw"]
    for field in required:
        if field not in data:
            return jsonify({"error": f"Missing required field: {field}"}), 400

    conn = get_db()
    tariff = conn.execute(
        "SELECT rate_per_kwh, peak_multiplier, peak_start_hour, peak_end_hour FROM tariffs WHERE tariff_id = ?",
        (data["tariff_id"],),
    ).fetchone()
    if not tariff:
        conn.close()
        return jsonify({"error": "Invalid tariff_id"}), 400

    now = datetime.now()
    start_time = data.get("start_time") or now.strftime("%Y-%m-%d %H:%M:%S")
    end_time = data.get("end_time") or now.strftime("%Y-%m-%d %H:%M:%S")
    hour = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S").hour
    is_peak = tariff["peak_start_hour"] <= hour <= tariff["peak_end_hour"]
    effective_rate = tariff["rate_per_kwh"] * (tariff["peak_multiplier"] if is_peak else 1.0)
    energy_kwh = float(data["energy_kwh"])
    total_cost = round(energy_kwh * effective_rate, 2)
    payment_status = data.get("payment_status", "Paid")

    try:
        cur = conn.execute(
            """
            INSERT INTO charging_sessions (
                charger_id, vehicle_id, tariff_id, start_time, end_time,
                energy_kwh, peak_load_kw, total_cost, payment_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(data["charger_id"]),
                int(data["vehicle_id"]),
                int(data["tariff_id"]),
                start_time,
                end_time,
                energy_kwh,
                float(data["peak_load_kw"]),
                total_cost,
                payment_status,
            ),
        )
        conn.commit()
        session_id = cur.lastrowid
        created = conn.execute(
            "SELECT * FROM v_user_charging_history WHERE session_id = ?", (session_id,)
        ).fetchone()
        conn.close()
        return jsonify(dict(created)), 201
    except Exception as exc:
        conn.close()
        return jsonify({"error": str(exc)}), 400


@app.route("/api/sessions/<int:session_id>", methods=["PATCH"])
def update_session_status(session_id):
    data = request.get_json(force=True)
    new_status = data.get("payment_status")
    if new_status not in ("Paid", "Pending", "Failed"):
        return jsonify({"error": "payment_status must be Paid, Pending, or Failed"}), 400

    conn = get_db()
    cur = conn.execute(
        "UPDATE charging_sessions SET payment_status = ? WHERE session_id = ?",
        (new_status, session_id),
    )
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        return jsonify({"error": "Session not found"}), 404
    return jsonify({"session_id": session_id, "payment_status": new_status})


@app.route("/api/sessions/<int:session_id>", methods=["DELETE"])
def delete_session(session_id):
    conn = get_db()
    cur = conn.execute("DELETE FROM charging_sessions WHERE session_id = ?", (session_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        return jsonify({"error": "Session not found"}), 404
    return jsonify({"deleted": session_id})


# ---------------------------------------------------------------------------
# Analytical Endpoints (Joins, Subqueries, Aggregations, Views)
# ---------------------------------------------------------------------------
@app.route("/api/analytics/overview", methods=["GET"])
def analytics_overview():
    conn = get_db()
    kpis = conn.execute(
        """
        SELECT
            COUNT(*) AS total_sessions,
            ROUND(COALESCE(SUM(energy_kwh), 0), 2) AS total_energy_kwh,
            ROUND(COALESCE(SUM(total_cost), 0), 2) AS total_revenue,
            ROUND(COALESCE(MAX(peak_load_kw), 0), 2) AS max_peak_load_kw,
            ROUND(COALESCE(AVG(energy_kwh), 0), 2) AS avg_energy_per_session
        FROM charging_sessions
        """
    ).fetchone()
    active_stations = conn.execute(
        "SELECT COUNT(*) AS cnt FROM stations WHERE status = 'Active'"
    ).fetchone()["cnt"]
    conn.close()
    res = dict(kpis)
    res["active_stations"] = active_stations
    return jsonify(res)


@app.route("/api/analytics/hourly-load", methods=["GET"])
def analytics_hourly_load():
    conn = get_db()
    rows = conn.execute("SELECT * FROM v_hourly_demand_profile").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/analytics/station-utilization", methods=["GET"])
def analytics_station_utilization():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM v_station_load_summary ORDER BY total_energy_kwh DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/analytics/top-users", methods=["GET"])
def analytics_top_users():
    conn = get_db()
    rows = conn.execute(VIVA_QUERIES[1]["sql"]).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/analytics/connector-breakdown", methods=["GET"])
def analytics_connector_breakdown():
    conn = get_db()
    rows = conn.execute(VIVA_QUERIES[3]["sql"]).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# ---------------------------------------------------------------------------
# Viva Demonstration Endpoint (Schema + Live Query Execution)
# ---------------------------------------------------------------------------
@app.route("/api/viva/sql", methods=["GET"])
def viva_sql():
    schema_text = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    conn = get_db()
    executed = []
    for q in VIVA_QUERIES:
        rows = conn.execute(q["sql"]).fetchall()
        executed.append({
            "id": q["id"],
            "title": q["title"],
            "description": q["description"],
            "sql": q["sql"],
            "results": [dict(r) for r in rows],
        })
    conn.close()
    return jsonify({"schema_sql": schema_text, "queries": executed})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
