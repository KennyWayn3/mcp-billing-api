"""MCP Billing API — FastAPI backend with credit tracking"""
import os, uuid, time, json
from datetime import datetime, date
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
load_dotenv()

from db import get_db, dict_row, init_db, get_today, USE_POSTGRES, Q, DATABASE_URL

app = FastAPI(title="MCP Billing API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

init_db()

# Gumroad credit mapping
GUMROAD_CREDIT_MAP = {"": 0}
GUMROAD_TOKEN = os.getenv("GUMROAD_TOKEN", "")

def load_gumroad_products():
    try:
        import requests as r
        if not GUMROAD_TOKEN:
            return
        resp = r.get("https://api.gumroad.com/v2/products", params={"access_token": GUMROAD_TOKEN}, timeout=10)
        if resp.status_code == 200:
            for p in resp.json()["products"]:
                pid = p["id"]
                name = p["name"]
                if "2000" in name or "2,000" in name:
                    GUMROAD_CREDIT_MAP[pid] = 2000
                elif "12000" in name or "12,000" in name:
                    GUMROAD_CREDIT_MAP[pid] = 12000
    except:
        pass

load_gumroad_products()

def verify_gumroad_license(license_key):
    for pid, credits in GUMROAD_CREDIT_MAP.items():
        if not pid:
            continue
        try:
            import requests as r
            resp = r.post(
                "https://api.gumroad.com/v2/licenses/verify",
                data={"product_id": pid, "license_key": license_key},
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("success") and data.get("uses", 0) > 0:
                    return {"valid": True, "product_id": pid, "credits": credits, "sale_id": data.get("sale_id", ""), "email": data.get("email", "")}
        except:
            pass
    return {"valid": False, "credits": 0}

def generate_key():
    return f"mcp_{uuid.uuid4().hex[:24]}"

def get_or_create_key(key: str) -> dict:
    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM api_keys WHERE key_id = {Q}", (key,))
    row = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
    if row:
        cur.close()
        conn.close()
        return row
    
    # Check Gumroad license
    gumroad_info = verify_gumroad_license(key)
    if gumroad_info["valid"]:
        cur.execute(f"INSERT INTO api_keys (key_id, label, tier, credits_remaining, gumroad_sale_id) VALUES ({Q}, {Q}, 'pro', {Q}, {Q})",
                    (key, f"Gumroad {gumroad_info['email']}", gumroad_info["credits"], gumroad_info["sale_id"]))
        conn.commit()
        cur.execute(f"SELECT * FROM api_keys WHERE key_id = {Q}", (key,))
        row = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
        cur.close()
        conn.close()
        return row
    
    # Free tier
    key_id = f"free_{key[:16]}"
    cur.execute(f"SELECT * FROM api_keys WHERE key_id = {Q}", (key_id,))
    row = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
    if row:
        cur.close()
        conn.close()
        return row
    
    cur.execute(f"INSERT INTO api_keys (key_id, label, tier, credits_remaining) VALUES ({Q}, 'Auto-created', 'free', 50)", (key_id,))
    conn.commit()
    cur.execute(f"SELECT * FROM api_keys WHERE key_id = {Q}", (key_id,))
    row = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
    cur.close()
    conn.close()
    return row

def reset_daily_if_needed(key_data: dict) -> dict:
    today = get_today()
    if key_data.get("daily_reset") != today:
        conn = get_db()
        cur = conn.cursor()
        if key_data["tier"] == "free":
            cur.execute(f"UPDATE api_keys SET daily_used = 0, daily_reset = {Q} WHERE key_id = {Q}", (today, key_data["key_id"]))
            key_data["daily_used"] = 0
        conn.commit()
        cur.close()
        conn.close()
    return key_data

# ---- Models ----
class VerifyRequest(BaseModel):
    key: str
    product: str = "web-search"

class UseCreditRequest(BaseModel):
    key: str
    product: str = "web-search"
    tool: str = "unknown"

# ---- Endpoints ----
@app.get("/")
def root():
    return {"name": "MCP Billing API", "version": "1.0.0", "database": "PostgreSQL" if USE_POSTGRES else "SQLite"}

@app.post("/verify")
def verify_key(req: VerifyRequest):
    key_data = get_or_create_key(req.key)
    key_data = reset_daily_if_needed(key_data)
    
    tier = key_data["tier"]
    remaining = key_data["credits_remaining"]
    daily_used = key_data["daily_used"]
    
    can_use = False
    if tier == "admin":
        can_use = True
    elif tier == "pro":
        can_use = remaining > 0
    else:
        can_use = daily_used < 50 and remaining > 0
    
    return {
        "valid": can_use,
        "tier": tier,
        "remaining": remaining,
        "daily_used": daily_used,
        "daily_limit": 50 if tier == "free" else "unlimited",
        "key": req.key[:12] + "...",
    }

@app.post("/use")
def use_credit(req: UseCreditRequest, x_forwarded_for: str = Header("")):
    key_data = get_or_create_key(req.key)
    key_data = reset_daily_if_needed(key_data)
    
    tier = key_data["tier"]
    remaining = key_data["credits_remaining"]
    daily_used = key_data["daily_used"]
    stored_key = key_data["key_id"]
    
    conn = get_db()
    cur = conn.cursor()
    
    if tier == "admin":
        pass
    elif tier == "pro":
        if remaining <= 0:
            cur.close(); conn.close()
            raise HTTPException(402, {"error": "Out of credits. Buy more: https://stinkmaster37.gumroad.com/l/mcp-credits-20", "remaining": 0})
        cur.execute(f"UPDATE api_keys SET credits_remaining = credits_remaining - 1, credits_used = credits_used + 1 WHERE key_id = {Q}", (stored_key,))
    else:
        if daily_used >= 50:
            cur.close(); conn.close()
            raise HTTPException(402, {"error": "Daily free limit reached (50/day). Buy credits: https://stinkmaster37.gumroad.com/l/mcp-credits-20", "remaining": remaining, "daily_used": daily_used})
        if remaining <= 0:
            cur.close(); conn.close()
            raise HTTPException(402, {"error": "Out of credits. https://stinkmaster37.gumroad.com/l/mcp-credits-20", "remaining": 0})
        cur.execute(f"UPDATE api_keys SET credits_remaining = credits_remaining - 1, credits_used = credits_used + 1, daily_used = daily_used + 1 WHERE key_id = {Q}", (stored_key,))
    
    display_key = stored_key[:12] + "..." if len(stored_key) > 15 else stored_key
    cur.execute(f"INSERT INTO usage_log (key_id, product, tool, ip_address) VALUES ({Q}, {Q}, {Q}, {Q})",
                (display_key, req.product, req.tool, x_forwarded_for[:40] if x_forwarded_for else ""))
    conn.commit()
    
    cur.execute(f"SELECT credits_remaining, credits_used, daily_used FROM api_keys WHERE key_id = {Q}", (stored_key,))
    row = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
    cur.close()
    conn.close()
    
    return {"success": True, "remaining": row["credits_remaining"], "total_used": row["credits_used"], "daily_used": row["daily_used"]}

@app.post("/create-key")
def create_key(label: str = "manual", tier: str = "free", credits: int = 50, gumroad_sale: str = ""):
    key = generate_key()
    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"INSERT INTO api_keys (key_id, label, tier, credits_remaining, gumroad_sale_id) VALUES ({Q}, {Q}, {Q}, {Q}, {Q})",
                (key, label, tier, credits, gumroad_sale))
    conn.commit()
    cur.close()
    conn.close()
    return {"key": key, "tier": tier, "credits": credits}

@app.get("/admin/usage/{key_id}")
def get_usage(key_id: str):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM api_keys WHERE key_id = {Q}", (key_id,))
    key = dict_row(cur.fetchone(), cur) if USE_POSTGRES else dict_row(cur.fetchone())
    if not key:
        cur.close(); conn.close()
        raise HTTPException(404, "Key not found")
    display = key_id[:12] + "..."
    cur.execute(f"SELECT product, tool, timestamp FROM usage_log WHERE key_id = {Q} ORDER BY timestamp DESC LIMIT 50", (display,))
    logs = [dict_row(r, cur) if USE_POSTGRES else dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return {"key": key, "recent_usage": logs}

@app.get("/admin/stats")
def get_stats():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM api_keys")
    total_keys = cur.fetchone()[0]
    cur.execute("SELECT COALESCE(SUM(credits_used), 0) FROM api_keys")
    total_usage = cur.fetchone()[0]
    cur.execute(f"SELECT COUNT(*) FROM usage_log WHERE date(timestamp) = date({Q})", (get_today(),) if USE_POSTGRES else (get_today(),))
    todays_calls = cur.fetchone()[0]
    cur.close(); conn.close()
    return {"total_keys": total_keys, "total_usage": total_usage, "todays_calls": todays_calls}

@app.get("/pricing")
def pricing():
    return {
        "free": {"calls_per_day": 50, "total_credits": 50, "price": 0},
        "starter": {"credits": 2000, "price": 20, "gumroad_url": "https://stinkmaster37.gumroad.com/l/mcp-credits-20"},
        "pro": {"credits": 12000, "price": 100, "gumroad_url": "https://stinkmaster37.gumroad.com/l/mcp-credits-100"},
    }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8080"))
    uvicorn.run(app, host="0.0.0.0", port=port)
