import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "ev_charging.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def seed_database(db_path=DB_PATH):
    random.seed(42)
    db_path = Path(db_path)

    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")

    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # 1. Stations (6 rows)
    stations = [
        ("VoltHub Indiranagar", "Bengaluru", "100 Feet Rd, Indiranagar", 500.0, "VoltGrid India", "Active"),
        ("ChargePoint CyberCity", "Gurugram", "DLF CyberHub, Phase 2", 650.0, "ChargePoint Ops", "Active"),
        ("EVFast Bandra Kurla", "Mumbai", "G Block BKC, Bandra East", 750.0, "EVFast Networks", "Active"),
        ("GreenSpark Koregaon", "Pune", "North Main Rd, Koregaon Park", 400.0, "GreenSpark Energy", "Active"),
        ("AmperePlaza Connaught", "New Delhi", "Outer Circle, Connaught Place", 550.0, "AmpereGrid", "Active"),
        ("WattZone Banjara Hills", "Hyderabad", "Road No. 12, Banjara Hills", 450.0, "WattZone Power", "Maintenance"),
    ]
    conn.executemany(
        """
        INSERT INTO stations (name, city, address, grid_capacity_kw, operator_name, status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        stations,
    )

    # 2. Chargers (18 rows: 3 per station)
    connector_configs = [
        ("CCS2", 150.0),
        ("CCS2", 60.0),
        ("CHAdeMO", 50.0),
        ("Type 2", 22.0),
        ("GB/T", 60.0),
    ]
    chargers = []
    for station_id in range(1, 7):
        for idx in range(3):
            conn_type, max_kw = connector_configs[(station_id + idx) % len(connector_configs)]
            status = "Faulted" if (station_id == 6 and idx == 2) else random.choice(["Available", "Available", "In Use"])
            chargers.append((station_id, conn_type, max_kw, status))

    conn.executemany(
        """
        INSERT INTO chargers (station_id, connector_type, max_power_kw, status)
        VALUES (?, ?, ?, ?)
        """,
        chargers,
    )

    # 3. Tariffs (4 rows)
    tariffs = [
        ("Standard Pay-As-You-Go", 18.0, 1.25, 18, 22),
        ("EV Plus Saver", 14.5, 1.15, 18, 22),
        ("Commercial Fleet", 12.0, 1.10, 17, 21),
        ("Night Owl Off-Peak", 10.5, 1.00, 0, 5),
    ]
    conn.executemany(
        """
        INSERT INTO tariffs (plan_name, rate_per_kwh, peak_multiplier, peak_start_hour, peak_end_hour)
        VALUES (?, ?, ?, ?, ?)
        """,
        tariffs,
    )

    # 4. Users (30 rows)
    first_names = [
        "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
        "Ananya", "Diya", "Saanvi", "Aadhya", "Kiara", "Pari", "Myra", "Riya", "Navya", "Meera",
        "Rohan", "Kabir", "Dev", "Karan", "Neha", "Pooja", "Sneha", "Vikram", "Nikhil", "Tanvi",
    ]
    last_names = [
        "Sharma", "Verma", "Patel", "Reddy", "Nair", "Mehta", "Gupta", "Iyer", "Joshi", "Malhotra",
    ]
    tiers = ["Standard", "Plus", "Fleet"]
    users = []
    for i in range(30):
        fn = first_names[i]
        ln = last_names[i % len(last_names)]
        full_name = f"{fn} {ln}"
        email = f"{fn.lower()}.{ln.lower()}{i+1}@evmail.in"
        phone = f"+91-98{random.randint(10000000, 99999999)}"
        tier = random.choices(tiers, weights=[0.5, 0.35, 0.15])[0]
        created_at = (datetime.now() - timedelta(days=random.randint(10, 365))).strftime("%Y-%m-%d %H:%M:%S")
        users.append((full_name, email, phone, tier, created_at))

    conn.executemany(
        """
        INSERT INTO users (full_name, email, phone, membership_tier, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        users,
    )

    # 5. Vehicles (35 rows)
    ev_models = [
        ("Tata", "Nexon EV Max", 40.5),
        ("MG", "ZS EV", 50.3),
        ("Hyundai", "Ioniq 5", 72.6),
        ("Kia", "EV6", 77.4),
        ("BYD", "Atto 3", 60.48),
        ("Mahindra", "XUV400", 39.4),
        ("Volvo", "XC40 Recharge", 78.0),
        ("BMW", "i4", 83.9),
    ]
    state_codes = ["KA", "DL", "MH", "HR", "TS"]
    vehicles = []
    for i in range(35):
        user_id = (i % 30) + 1
        make, model, cap = random.choice(ev_models)
        plate = f"{random.choice(state_codes)}{random.randint(10,99)}EV{1000 + i}"
        vehicles.append((user_id, make, model, cap, plate))

    conn.executemany(
        """
        INSERT INTO vehicles (user_id, make, model, battery_capacity_kwh, license_plate)
        VALUES (?, ?, ?, ?, ?)
        """,
        vehicles,
    )

    # 6. Charging Sessions (120 rows -> total 213 rows across all 6 tables)
    # Fetch charger max_power_kw and tariff rates for realistic calculations
    charger_rows = conn.execute("SELECT charger_id, max_power_kw FROM chargers").fetchall()
    tariff_rows = conn.execute(
        "SELECT tariff_id, rate_per_kwh, peak_multiplier, peak_start_hour, peak_end_hour FROM tariffs"
    ).fetchall()
    vehicle_rows = conn.execute("SELECT vehicle_id, battery_capacity_kwh FROM vehicles").fetchall()

    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    sessions = []
    for _ in range(120):
        charger_id, max_power_kw = random.choice(charger_rows)
        vehicle_id, battery_cap = random.choice(vehicle_rows)
        tariff_id, rate, peak_mult, p_start, p_end = random.choice(tariff_rows)

        days_ago = random.randint(0, 29)
        # Weight hours toward daytime/evening peak
        hour = random.choices(
            list(range(24)),
            weights=[1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 7, 6, 6, 6, 7, 8, 9, 10, 11, 10, 8, 6, 4, 2],
        )[0]
        minute = random.choice([0, 10, 15, 20, 30, 45])
        start_dt = now - timedelta(days=days_ago)
        start_dt = start_dt.replace(hour=hour, minute=minute)

        duration_mins = random.randint(20, 95)
        end_dt = start_dt + timedelta(minutes=duration_mins)

        # Realistic energy & peak load
        peak_load_kw = round(min(max_power_kw, random.uniform(max_power_kw * 0.55, max_power_kw * 0.98)), 2)
        raw_energy = peak_load_kw * (duration_mins / 60.0) * random.uniform(0.65, 0.85)
        energy_kwh = round(min(battery_cap * 0.85, max(4.5, raw_energy)), 2)

        is_peak = p_start <= hour <= p_end
        effective_rate = rate * (peak_mult if is_peak else 1.0)
        total_cost = round(energy_kwh * effective_rate, 2)

        payment_status = random.choices(["Paid", "Pending", "Failed"], weights=[0.88, 0.09, 0.03])[0]
        sessions.append((
            charger_id,
            vehicle_id,
            tariff_id,
            start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            energy_kwh,
            peak_load_kw,
            total_cost,
            payment_status,
        ))

    conn.executemany(
        """
        INSERT INTO charging_sessions (
            charger_id, vehicle_id, tariff_id, start_time, end_time,
            energy_kwh, peak_load_kw, total_cost, payment_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        sessions,
    )

    conn.commit()

    # Print summary
    tables = ["stations", "chargers", "tariffs", "users", "vehicles", "charging_sessions"]
    total = 0
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        total += cnt
        print(f"  {t:20s}: {cnt} rows")
    print(f"  {'TOTAL':20s}: {total} rows")
    conn.close()


if __name__ == "__main__":
    seed_database()
