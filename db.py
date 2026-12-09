import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = Path("/tmp/ev_charging.db") if os.environ.get("VERCEL") else BASE_DIR / "ev_charging.db"


def get_db():
    """Return a SQLite connection with Row factory and foreign keys enabled.
    On Vercel (or if DB is missing), auto-initializes the database in /tmp.
    """
    if not DB_PATH.exists():
        from seed import seed_database
        seed_database(DB_PATH)

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn
