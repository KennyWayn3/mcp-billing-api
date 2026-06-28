"""Database abstraction — supports SQLite (local) and PostgreSQL (Render)"""
import os
from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
USE_POSTGRES = bool(DATABASE_URL) and "postgres" in DATABASE_URL

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras

    def get_db():
        conn = psycopg2.connect(DATABASE_URL, sslmode="require")
        conn.autocommit = False
        return conn

    def dict_row(row, cursor):
        if row is None:
            return None
        cols = [d[0] for d in cursor.description]
        return dict(zip(cols, row))

    def init_db():
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS api_keys (
                key_id TEXT PRIMARY KEY,
                label TEXT DEFAULT '',
                tier TEXT DEFAULT 'free',
                credits_remaining INTEGER DEFAULT 50,
                credits_used INTEGER DEFAULT 0,
                daily_used INTEGER DEFAULT 0,
                daily_reset TEXT DEFAULT (to_char(CURRENT_DATE, 'YYYY-MM-DD')),
                created_at TEXT DEFAULT (to_char(CURRENT_TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')),
                expires_at TEXT,
                gumroad_sale_id TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS usage_log (
                id SERIAL PRIMARY KEY,
                key_id TEXT,
                product TEXT,
                tool TEXT,
                timestamp TEXT DEFAULT (to_char(CURRENT_TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')),
                ip_address TEXT
            )
        """)
        conn.commit()
        cur.close()
        conn.close()
    
    def get_today():
        from datetime import date
        return date.today().isoformat()

else:
    import sqlite3

    DB_PATH = os.getenv("BILLING_DB", os.path.join(os.path.dirname(__file__), "billing.db"))

    def get_db():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def dict_row(row, cursor=None):
        return dict(row) if row else None

    def init_db():
        conn = get_db()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS api_keys (
                key_id TEXT PRIMARY KEY,
                label TEXT,
                tier TEXT DEFAULT 'free',
                credits_remaining INTEGER DEFAULT 50,
                credits_used INTEGER DEFAULT 0,
                daily_used INTEGER DEFAULT 0,
                daily_reset TEXT DEFAULT (date('now')),
                created_at TEXT DEFAULT (datetime('now')),
                expires_at TEXT,
                gumroad_sale_id TEXT
            );
            CREATE TABLE IF NOT EXISTS usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_id TEXT,
                product TEXT,
                tool TEXT,
                timestamp TEXT DEFAULT (datetime('now')),
                ip_address TEXT
            );
        """)
        conn.commit()
        conn.close()
    
    def get_today():
        from datetime import date
        return date.today().isoformat()

# Placeholder SQL style
Q = "%s" if USE_POSTGRES else "?"
