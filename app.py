import os, sqlite3, hashlib, hmac, secrets, time
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from strategy_engine import generate_signals

BASE = Path(__file__).resolve().parent
DB = BASE / "apex_users.sqlite3"
SECRET = os.getenv("APEX_SESSION_SECRET", "")
ADMIN_USER = os.getenv("APEX_ADMIN_USERNAME", "")
ADMIN_PASS = os.getenv("APEX_ADMIN_PASSWORD", "")
COOKIE = "apex_session"
app = FastAPI(title="APEX AI TRADING BOT")
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240_000)
    return salt.hex() + "$" + key.hex()

def verify_password(password, stored):
    try:
        salt_hex, key_hex = stored.split("$", 1)
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt_hex)).split("$",1)[1], key_hex)
    except Exception:
        return False

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            telegram_id TEXT NOT NULL, password_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL,
            expires_at TEXT, note TEXT DEFAULT '')""")
        con.execute("""CREATE TABLE IF NOT EXISTS sessions(
            token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, role TEXT NOT NULL,
            expires INTEGER NOT NULL)""")
        if ADMIN_USER and ADMIN_PASS:
            row = con.execute("SELECT id FROM users WHERE username=?", (ADMIN_USER,)).fetchone()
            if not row:
                con.execute("INSERT INTO users(username,telegram_id,password_hash,status,created_at,note) VALUES(?,?,?,?,?,?)",
                    (ADMIN_USER, "ADMIN", hash_password(ADMIN_PASS), "approved",
                     datetime.now(timezone.utc).isoformat(), "Bootstrap administrator"))

@app.on_event("startup")
def startup():
    init_db()

def issue_session(username, role):
    token = secrets.token_urlsafe(36)
    with db() as con:
        con.execute("INSERT INTO sessions(token_hash,username,role,expires) VALUES(?,?,?,?)",
                    (hashlib.sha256(token.encode()).hexdigest(), username, role, int(time.time()) + 60*60*12))
    return token

def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if not token: raise HTTPException(401, "Please log in.")
    with db() as con:
        row = con.execute("""SELECT s.username,s.role,s.expires,u.status,u.expires_at
            FROM sessions s LEFT JOIN users u ON u.username=s.username
            WHERE s.token_hash=?""", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if not row or row["expires"] < int(time.time()):
        raise HTTPException(401, "Session expired. Please log in again.")
    if row["role"] == "user":
        if row["status"] != "approved": raise HTTPException(403, "Account is not approved.")
        if row["expires_at"] and row["expires_at"] < datetime.now(timezone.utc).isoformat():
            raise HTTPException(403, "Your access has expired.")
    return {"username": row["username"], "role": row["role"]}

def require_admin(user=Depends(current_user)):
    if user["role"] != "admin": raise HTTPException(403, "Administrator access required.")
    return user

class AccessRequest(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    telegram_id: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=128)

class Login(BaseModel):
    username: str
    password: str

class UserAction(BaseModel):
    action: str
    expires_at: Optional[str] = None

@app.get("/")
def home():
    return FileResponse(BASE/"static"/"index.html")

@app.get("/admin")
def admin_page():
    return FileResponse(BASE/"static"/"admin.html")

@app.get("/api/health")
def health():
    return {"ok": True, "otcharts_key_configured": bool(os.getenv("OTCHARTS_API_KEY")),
            "admin_bootstrap_configured": bool(ADMIN_USER and ADMIN_PASS)}

@app.post("/api/access-request")
def access_request(payload: AccessRequest):
    with db() as con:
        try:
            con.execute("INSERT INTO users(username,telegram_id,password_hash,status,created_at) VALUES(?,?,?,?,?)",
                (payload.username, payload.telegram_id, hash_password(payload.password), "pending",
                 datetime.now(timezone.utc).isoformat()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "That username is already registered.")
    return {"ok": True, "message": "Request submitted. Wait for administrator approval."}

@app.post("/api/login")
def login(payload: Login, response: Response):
    with db() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (payload.username,)).fetchone()
    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(401, "Invalid username or password.")
    if row["status"] == "pending": raise HTTPException(403, "Your access request is awaiting admin approval.")
    if row["status"] != "approved": raise HTTPException(403, "Your account is not active.")
    if row["expires_at"] and row["expires_at"] < datetime.now(timezone.utc).isoformat():
        raise HTTPException(403, "Your access has expired.")
    token = issue_session(payload.username, "admin" if row["telegram_id"] == "ADMIN" else "user")
    response.set_cookie(COOKIE, token, httponly=True, secure=os.getenv("APEX_COOKIE_SECURE","0")=="1",
                        samesite="lax", max_age=43200, path="/")
    return {"ok": True, "username": payload.username, "role": "admin" if row["telegram_id"] == "ADMIN" else "user"}

@app.post("/api/admin/login")
def admin_login(payload: Login, response: Response):
    if not ADMIN_USER or not ADMIN_PASS:
        raise HTTPException(503, "Set APEX_ADMIN_USERNAME and APEX_ADMIN_PASSWORD on the server.")
    if not (hmac.compare_digest(payload.username, ADMIN_USER) and hmac.compare_digest(payload.password, ADMIN_PASS)):
        raise HTTPException(401, "Invalid admin credentials.")
    token = issue_session(ADMIN_USER, "admin")
    response.set_cookie(COOKIE, token, httponly=True, secure=os.getenv("APEX_COOKIE_SECURE","0")=="1",
                        samesite="lax", max_age=43200, path="/")
    return {"ok": True, "role": "admin"}

@app.post("/api/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.get("/api/admin/users")
def admin_users(user=Depends(require_admin)):
    with db() as con:
        rows = con.execute("SELECT id,username,telegram_id,status,created_at,expires_at,note FROM users ORDER BY id DESC").fetchall()
    return [dict(x) for x in rows]

@app.post("/api/admin/users/{user_id}")
def admin_user_action(user_id: int, payload: UserAction, user=Depends(require_admin)):
    if payload.action not in ("approve","reject","block","unblock","delete"):
        raise HTTPException(400, "Unsupported action.")
    with db() as con:
        row = con.execute("SELECT username,telegram_id FROM users WHERE id=?", (user_id,)).fetchone()
        if not row: raise HTTPException(404, "User not found.")
        if row["telegram_id"] == "ADMIN": raise HTTPException(400, "Cannot modify the bootstrap admin.")
        if payload.action == "delete":
            con.execute("DELETE FROM users WHERE id=?", (user_id,))
            con.execute("DELETE FROM sessions WHERE username=?", (row["username"],))
        else:
            status = {"approve":"approved","reject":"rejected","block":"blocked","unblock":"approved"}[payload.action]
            con.execute("UPDATE users SET status=?,expires_at=COALESCE(?,expires_at) WHERE id=?",
                        (status, payload.expires_at, user_id))
            if status != "approved": con.execute("DELETE FROM sessions WHERE username=?", (row["username"],))
    return {"ok": True}

@app.get("/api/symbols")
def symbols(user=Depends(current_user)):
    try:
        from otcharts import Client
        return [{"symbol": x.symbol, "name": x.name} for x in Client().symbols("quotex")]
    except Exception as exc:
        raise HTTPException(502, f"OTCharts symbols unavailable: {exc}")

@app.get("/api/candles")
def candles(symbol: str, tf: int = 60, limit: int = 300, user=Depends(current_user)):
    if tf not in (60,300,900,1800,3600): raise HTTPException(400, "Unsupported timeframe.")
    if not 220 <= limit <= 500: raise HTTPException(400, "Strategy requires 220–500 candles.")
    try:
        from otcharts import Client
        raw = Client().candles("quotex", symbol, tf=tf, limit=limit)
        data = [{"time": str(b.time), "open": float(b.open), "high": float(b.high),
                 "low": float(b.low), "close": float(b.close)} for b in raw]
        if len(data) < 220: raise HTTPException(502, f"Only {len(data)} candles received; 220 required.")
        return data
    except HTTPException: raise
    except Exception as exc: raise HTTPException(502, f"OTCharts candle request failed: {exc}")

@app.get("/api/signal")
def signal(symbol: str, tf: int = 60, user=Depends(current_user)):
    bars = candles(symbol=symbol, tf=tf, limit=300, user=user)
    result = generate_signals(pd.DataFrame(bars))
    result.update({"symbol": symbol, "timeframe_seconds": tf,
                   "last_candle_time": bars[-1]["time"],
                   "last_price": bars[-1]["close"],
                   "generated_at": datetime.now(timezone.utc).isoformat()})
    return result
