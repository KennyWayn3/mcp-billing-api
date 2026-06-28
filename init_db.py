"""Refactor billing backend for Render deployment with PostgreSQL"""
import os, json, uuid, time
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
USE_POSTGRES = bool(DATABASE_URL) and "postgres" in DATABASE_URL

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras
    
    def get_db():
        conn = psycopg2.connect(DATABASE_URL)
        conn.autocommit = False
        return conn
    
    def init_db():
        conn = get_db()
        cur = conn.cursor()
        cur.executescript("""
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
            );
            CREATE TABLE IF NOT EXISTS usage_log (
                id SERIAL PRIMARY KEY,
                key_id TEXT,
                product TEXT,
                tool TEXT,
                timestamp TEXT DEFAULT (to_char(CURRENT_TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS')),
                ip_address TEXT
            );
            CREATE TABLE IF NOT EXISTS rate_limits (
                key_id TEXT,
                product TEXT,
                calls INTEGER DEFAULT 0,
                window_start TEXT DEFAULT (to_char(CURRENT_TIMESTAMP, 'YYYY-MM-DD HH24:MI:SS'))
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
else:
    import sqlite3
    
    DB_PATH = os.getenv("BILLING_DB", "billing.db")
    
    def get_db():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn
    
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
            CREATE TABLE IF NOT EXISTS rate_limits (
                key_id TEXT,
                product TEXT,
                calls INTEGER DEFAULT 0,
                window_start TEXT DEFAULT (datetime('now'))
            );
        """)
        conn.commit()
        conn.close()

init_db()
print(f"Database initialized: {'PostgreSQL' if USE_POSTGRES else 'SQLite'}")
print(f"DATABASE_URL={'configured' if DATABASE_URL else 'not set (using SQLite)'}")

# Generate a new admin key
key = f"mcp_{uuid.uuid4().hex[:24]}"
conn = get_db()
try:
    conn.execute("INSERT INTO api_keys (key_id, label, tier, credits_remaining) VALUES (?, ?, 'admin', 999999)" if not USE_POSTGRES else
                 "INSERT INTO api_keys (key_id, label, tier, credits_remaining) VALUES (%s, %s, 'admin', 999999)",
                 (key, "Admin Key"))
    conn.commit()
    print(f"Admin key created: {key}")
except Exception as e:
    if "UNIQUE" in str(e) or "duplicate" in str(e):
        print("Admin key already exists")
    else:
        print(f"Note: {e}")
conn.close()

print(f"\nAdd to your .env:")
print(f'MCP_LICENSE_KEY="{key}"')
if not DATABASE_URL:
    print(f"For Render deployment, set DATABASE_URL to your PostgreSQL connection string")
