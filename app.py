"""
GramSaathi — Voice-Based Micro-Finance Buddy for Rural Workers
Multi-user FastAPI + SQLite Backend with Login / Registration & strict per-user isolation.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from finance_engine import (
    calculate_micro_investment,
    compare_loans,
    compute_emergency_plan,
    compute_financial_health_score,
    compute_income_stability,
    enrich_goals,
    evaluate_loan_eligibility,
)
from nlp_parser import parse_voice_utterance

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "rural_finance.db"
STATIC_DIR = BASE_DIR / "static"

SUPPORTED_LANGUAGES = {"hi", "ta", "te", "kn", "ml", "mr", "bn", "gu", "en", "es", "fr", "ar", "sw"}

app = FastAPI(title="GramSaathi API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Security Helpers ----------

def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"{salt}${digest}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        salt, expected = stored.split("$", 1)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return hmac.compare_digest(digest, expected)


def make_initials(name: str) -> str:
    parts = [p for p in name.strip().split() if p]
    if not parts:
        return "U"
    return (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper()[:2]


# ---------- Database Setup ----------

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(force_reset: bool = False) -> None:
    with get_db() as conn:
        if force_reset:
            conn.executescript(
                """
                DROP TABLE IF EXISTS sessions;
                DROP TABLE IF EXISTS transactions;
                DROP TABLE IF EXISTS goals;
                DROP TABLE IF EXISTS members;
                DROP TABLE IF EXISTS users;
                """
            )
        else:
            # Migrate cleanly if upgrading from v1 schema without users table
            cols = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            if not cols:
                conn.executescript(
                    """
                    DROP TABLE IF EXISTS transactions;
                    DROP TABLE IF EXISTS goals;
                    DROP TABLE IF EXISTS members;
                    DROP TABLE IF EXISTS settings;
                    """
                )

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                pin_hash TEXT NOT NULL,
                occupation TEXT DEFAULT 'Daily Wage Worker',
                village TEXT DEFAULT '',
                group_name TEXT DEFAULT 'My Family & SHG',
                language TEXT DEFAULT 'hi',
                invest_rate REAL DEFAULT 1.6,
                voice_enabled INTEGER DEFAULT 1,
                active_member_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                group_name TEXT DEFAULT 'My Family & SHG',
                avatar_color TEXT DEFAULT '#166534',
                initials TEXT NOT NULL,
                phone_hint TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                member_id INTEGER NOT NULL,
                entry_date TEXT NOT NULL,
                income_amount REAL NOT NULL,
                invest_rate REAL NOT NULL,
                invest_amount REAL NOT NULL,
                remaining_amount REAL NOT NULL,
                source TEXT DEFAULT 'voice',
                language TEXT DEFAULT 'hi',
                transcript TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (member_id) REFERENCES members (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                member_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                icon TEXT DEFAULT 'target',
                target_amount REAL NOT NULL,
                saved_amount REAL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (member_id) REFERENCES members (id) ON DELETE CASCADE
            );
            """
        )


def rows_to_dicts(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]


def public_user(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "occupation": row["occupation"],
        "village": row["village"],
        "group_name": row["group_name"],
        "language": row["language"],
        "invest_rate": float(row["invest_rate"]),
        "voice_enabled": bool(row["voice_enabled"]),
        "active_member_id": row["active_member_id"],
    }


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
        (token, user_id, datetime.now().isoformat(timespec="seconds")),
    )
    return token


def get_current_user(
    authorization: Optional[str] = Header(None),
    x_session_token: Optional[str] = Header(None),
) -> Dict[str, Any]:
    token = x_session_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Invalid or expired session")
        return dict(row)


def seed_sample_history_for_member(conn: sqlite3.Connection, user_id: int, member_id: int, rate: float = 1.6) -> None:
    """Optional sample 21-day wage history for a user who explicitly opts in."""
    today = date.today()
    now_iso = datetime.now().isoformat(timespec="seconds")
    sample = [
        (1, 450, "Aaj 450 rupaye kaam mila"),
        (2, 380, "Aaj 380 rupaye mile"),
        (3, 420, "Daily work 420"),
        (5, 300, "Aaj 300 rupaye mile"),
        (6, 500, "Aaj 500 rupaye mile"),
        (8, 350, "Work wage 350"),
        (9, 460, "460 rupaye kamaye"),
        (10, 400, "400 rupaye mile"),
        (12, 320, "320 rupaye kaam"),
        (14, 480, "480 rupaye mile"),
        (15, 280, "280 rupaye mile"),
        (17, 450, "450 rupaye majdoori"),
        (19, 390, "390 rupaye kaam mila"),
        (21, 500, "500 rupaye mile"),
        (23, 360, "360 rupaye kamaye"),
    ]
    for days_ago, inc, text in sample:
        calc = calculate_micro_investment(inc, rate)
        d = (today - timedelta(days=days_ago)).isoformat()
        conn.execute(
            """
            INSERT INTO transactions
            (user_id, member_id, entry_date, income_amount, invest_rate, invest_amount, remaining_amount, source, language, transcript, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, member_id, d, calc["income"], calc["rate_pct"], calc["invested"], calc["remaining"], "voice", "hi", text, now_iso),
        )


def build_member_summary(conn: sqlite3.Connection, user_id: int, member_row: sqlite3.Row, window_days: int = 30) -> Dict[str, Any]:
    member = dict(member_row)
    txs = rows_to_dicts(
        conn.execute(
            "SELECT * FROM transactions WHERE user_id = ? AND member_id = ? ORDER BY entry_date DESC, id DESC",
            (user_id, member["id"]),
        ).fetchall()
    )
    today = date.today()
    month_prefix = today.strftime("%Y-%m")

    total_income = round(sum(float(t["income_amount"]) for t in txs), 2)
    total_savings = round(sum(float(t["invest_amount"]) for t in txs), 2)
    total_remaining = round(sum(float(t["remaining_amount"]) for t in txs), 2)
    unique_days = len({t["entry_date"][:10] for t in txs})

    month_txs = [t for t in txs if t["entry_date"].startswith(month_prefix)]
    month_income = round(sum(float(t["income_amount"]) for t in month_txs), 2)
    month_savings = round(sum(float(t["invest_amount"]) for t in month_txs), 2)
    month_days = len({t["entry_date"][:10] for t in month_txs})

    last_tx = txs[0] if txs else None
    today_str = today.isoformat()
    today_income = round(sum(float(t["income_amount"]) for t in txs if t["entry_date"][:10] == today_str), 2)
    today_invest = round(sum(float(t["invest_amount"]) for t in txs if t["entry_date"][:10] == today_str), 2)

    health = compute_financial_health_score(txs, total_savings, today=today)
    stability = compute_income_stability(txs, window_days=window_days, today=today)
    stability_7 = compute_income_stability(txs, window_days=7, today=today)

    eligibility = evaluate_loan_eligibility(
        total_savings=total_savings,
        health_score=health["score"],
        days_saved=unique_days,
        avg_daily_income=stability["avg_daily_income"] or 350.0,
    )

    goals_raw = rows_to_dicts(
        conn.execute(
            "SELECT * FROM goals WHERE user_id = ? AND member_id = ? ORDER BY id DESC",
            (user_id, member["id"]),
        ).fetchall()
    )
    avg_daily_invest = (total_savings / unique_days) if unique_days > 0 else 8.0
    goals = enrich_goals(goals_raw, avg_daily_invest, total_savings)

    days_since_last = health["days_since_last_entry"]
    reminder = {
        "needed": bool(txs) and days_since_last >= 2,
        "days_since_last": days_since_last,
    }

    emergency = compute_emergency_plan(total_savings, requested_amount=5000.0, months=12)

    safe_fund = {
        "emergency_buffer": round(total_savings * 0.45, 2),
        "safe_rd": round(total_savings * 0.35, 2),
        "digital_gold": round(total_savings - round(total_savings * 0.45, 2) - round(total_savings * 0.35, 2), 2),
    }

    return {
        "member": member,
        "wallet": {
            "total_savings": total_savings,
            "total_income": total_income,
            "total_remaining": total_remaining,
            "days_saved": unique_days,
            "today_income": today_income,
            "today_invest": today_invest,
            "today_remaining": round(today_income - today_invest, 2),
            "month_income": month_income,
            "month_savings": month_savings,
            "month_days": month_days,
            "avg_daily_invest": round(avg_daily_invest, 2),
            "last_entry": last_tx,
            "safe_fund": safe_fund,
        },
        "health": health,
        "stability": stability,
        "stability_7": stability_7,
        "eligibility": eligibility,
        "goals": goals,
        "reminder": reminder,
        "emergency": emergency,
        "transactions": txs[:40],
    }


def build_family_overview(conn: sqlite3.Connection, user: Dict[str, Any]) -> Dict[str, Any]:
    members = conn.execute(
        "SELECT * FROM members WHERE user_id = ? ORDER BY id ASC",
        (user["id"],),
    ).fetchall()
    items = []
    combined_savings = 0.0
    combined_income = 0.0
    combined_days = set()

    for m in members:
        txs = rows_to_dicts(
            conn.execute(
                "SELECT entry_date, income_amount, invest_amount FROM transactions WHERE user_id = ? AND member_id = ?",
                (user["id"], m["id"]),
            ).fetchall()
        )
        m_savings = round(sum(float(t["invest_amount"]) for t in txs), 2)
        m_income = round(sum(float(t["income_amount"]) for t in txs), 2)
        m_days = len({t["entry_date"][:10] for t in txs})
        for t in txs:
            combined_days.add((m["id"], t["entry_date"][:10]))
        combined_savings += m_savings
        combined_income += m_income
        health = compute_financial_health_score(txs, m_savings)
        items.append({
            **dict(m),
            "total_savings": m_savings,
            "total_income": m_income,
            "days_saved": m_days,
            "health_score": health["score"],
            "days_since_last": health["days_since_last_entry"],
            "low_fund_alert": m_savings < 100.0,
        })

    combined_savings = round(combined_savings, 2)
    combined_income = round(combined_income, 2)
    for it in items:
        it["share_pct"] = round((it["total_savings"] / combined_savings * 100.0), 1) if combined_savings > 0 else 0.0

    shg_credit_power = max(10000, int(round(max(combined_savings, 125) * 80 / 5000.0) * 5000)) if combined_savings > 0 else 10000

    return {
        "group_name": user.get("group_name") or "My Family & SHG",
        "member_count": len(items),
        "combined_savings": combined_savings,
        "combined_income": combined_income,
        "total_saving_entries": len(combined_days),
        "shg_credit_power": shg_credit_power,
        "members": items,
    }


# ---------- Request Models ----------

class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    phone: str = Field(..., min_length=3, max_length=30)
    pin: str = Field(..., min_length=4, max_length=32)
    occupation: str = Field("Daily Wage Worker", max_length=60)
    village: str = Field("", max_length=60)
    group_name: str = Field("", max_length=60)
    language: str = "en"
    invest_rate: float = Field(1.6, ge=1.0, le=3.0)
    include_sample_history: bool = False


class LoginRequest(BaseModel):
    phone: str = Field(..., min_length=3, max_length=30)
    pin: str = Field(..., min_length=4, max_length=32)


class SettingsUpdate(BaseModel):
    invest_rate: Optional[float] = Field(None, ge=1.0, le=3.0)
    language: Optional[str] = None
    voice_enabled: Optional[bool] = None
    active_member_id: Optional[int] = None
    group_name: Optional[str] = None


class VoiceParseRequest(BaseModel):
    transcript: str
    lang: str = "hi"


class IncomeCreate(BaseModel):
    member_id: Optional[int] = None
    income_amount: float = Field(..., gt=0, le=1000000)
    invest_rate: Optional[float] = Field(None, ge=1.0, le=3.0)
    entry_date: Optional[str] = None
    source: str = "voice"
    language: str = "hi"
    transcript: str = ""


class GoalCreate(BaseModel):
    member_id: Optional[int] = None
    title: str = Field(..., min_length=2, max_length=80)
    target_amount: float = Field(..., gt=0, le=10000000)
    saved_amount: float = Field(0.0, ge=0)
    icon: str = "target"


class GoalContribute(BaseModel):
    amount: float = Field(..., gt=0)


class MemberCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    role: str = Field("Family / SHG Member", max_length=40)
    phone_hint: str = Field("", max_length=20)


class LoanCompareRequest(BaseModel):
    principal: float = Field(10000.0, gt=0)
    months: int = Field(12, ge=1, le=120)
    moneylender_rate: float = Field(48.0, ge=1.0, le=120.0)
    govt_rate: float = Field(8.0, ge=0.0, le=40.0)
    mode: str = "simple"


class EmergencyRequest(BaseModel):
    member_id: Optional[int] = None
    requested_amount: float = Field(5000.0, ge=0)
    months: int = Field(12, ge=1, le=60)


# ---------- Startup ----------

@app.on_event("startup")
def on_startup():
    init_db(force_reset=False)


# ---------- Auth Routes ----------

@app.post("/api/auth/register")
def auth_register(payload: RegisterRequest):
    phone_key = payload.phone.strip().lower()
    lang = payload.language if payload.language in SUPPORTED_LANGUAGES else "en"
    group_name = payload.group_name.strip() or f"{payload.name.strip().split()[0]}'s Family & SHG"
    now_iso = datetime.now().isoformat(timespec="seconds")

    with get_db() as conn:
        existing = conn.execute("SELECT id FROM users WHERE lower(phone) = ?", (phone_key,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this mobile/ID already exists. Please sign in.")

        cur = conn.execute(
            """
            INSERT INTO users (name, phone, pin_hash, occupation, village, group_name, language, invest_rate, voice_enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                payload.name.strip(),
                phone_key,
                hash_pin(payload.pin),
                payload.occupation.strip() or "Daily Wage Worker",
                payload.village.strip(),
                group_name,
                lang,
                round(float(payload.invest_rate), 2),
                now_iso,
            ),
        )
        user_id = cur.lastrowid

        # Create ONLY the user's own primary profile — zero random family data!
        phone_hint = f"•••• {phone_key[-4:]}" if len(phone_key) >= 4 else phone_key
        m_cur = conn.execute(
            """
            INSERT INTO members (user_id, name, role, group_name, avatar_color, initials, phone_hint, created_at)
            VALUES (?, ?, ?, ?, '#166534', ?, ?, ?)
            """,
            (user_id, payload.name.strip(), payload.occupation.strip() or "Primary Member", group_name, make_initials(payload.name), phone_hint, now_iso),
        )
        primary_member_id = m_cur.lastrowid
        conn.execute("UPDATE users SET active_member_id = ? WHERE id = ?", (primary_member_id, user_id))

        if payload.include_sample_history:
            seed_sample_history_for_member(conn, user_id, primary_member_id, rate=payload.invest_rate)

        token = create_session(conn, user_id)
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return {"token": token, "user": public_user(u_row)}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest):
    phone_key = payload.phone.strip().lower()
    with get_db() as conn:
        u_row = conn.execute("SELECT * FROM users WHERE lower(phone) = ?", (phone_key,)).fetchone()
        if not u_row or not verify_pin(payload.pin, u_row["pin_hash"]):
            raise HTTPException(status_code=401, detail="Invalid mobile number/ID or PIN.")
        token = create_session(conn, u_row["id"])
        return {"token": token, "user": public_user(u_row)}


@app.post("/api/auth/demo")
def auth_demo():
    """Optional isolated sandbox account for judges who want to preview charts with sample data."""
    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_db() as conn:
        u_row = conn.execute("SELECT * FROM users WHERE phone = 'demo'").fetchone()
        if not u_row:
            cur = conn.execute(
                """
                INSERT INTO users (name, phone, pin_hash, occupation, village, group_name, language, invest_rate, voice_enabled, created_at)
                VALUES ('Demo Worker', 'demo', ?, 'Daily Wage Worker', 'Sample Village', 'Demo SHG Sandbox', 'hi', 1.6, 1, ?)
                """,
                (hash_pin("1234"), now_iso),
            )
            uid = cur.lastrowid
            m_cur = conn.execute(
                """
                INSERT INTO members (user_id, name, role, group_name, avatar_color, initials, phone_hint, created_at)
                VALUES (?, 'Demo Worker', 'Primary (Demo)', 'Demo SHG Sandbox', '#166534', 'DW', 'demo', ?)
                """,
                (uid, now_iso),
            )
            mid = m_cur.lastrowid
            conn.execute("UPDATE users SET active_member_id = ? WHERE id = ?", (mid, uid))
            seed_sample_history_for_member(conn, uid, mid, rate=1.6)
            conn.execute(
                "INSERT INTO goals (user_id, member_id, title, icon, target_amount, saved_amount, created_at) VALUES (?, ?, 'Cycle kharidni hai', 'bicycle', 4500, 620, ?)",
                (uid, mid, now_iso),
            )
            u_row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        token = create_session(conn, u_row["id"])
        return {"token": token, "user": public_user(u_row)}


@app.post("/api/auth/logout")
def auth_logout(
    authorization: Optional[str] = Header(None),
    x_session_token: Optional[str] = Header(None),
):
    token = x_session_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token:
        with get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"status": "logged_out"}


@app.get("/api/auth/me")
def auth_me(user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {"user": public_user(u_row)}


# ---------- App Routes (All strictly scoped to authenticated user) ----------

@app.get("/api/health")
def api_health():
    return {"status": "ok", "app": "GramSaathi", "version": "2.0.0"}


@app.get("/api/dashboard")
def get_dashboard(
    member_id: Optional[int] = Query(None),
    window_days: int = Query(30, ge=7, le=30),
    user: Dict[str, Any] = Depends(get_current_user),
):
    with get_db() as conn:
        target_id = member_id or user.get("active_member_id")
        row = None
        if target_id:
            row = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (target_id, user["id"])).fetchone()
        if not row:
            row = conn.execute("SELECT * FROM members WHERE user_id = ? ORDER BY id ASC LIMIT 1", (user["id"],)).fetchone()
        if not row:
            now_iso = datetime.now().isoformat(timespec="seconds")
            m_cur = conn.execute(
                "INSERT INTO members (user_id, name, role, group_name, avatar_color, initials, phone_hint, created_at) VALUES (?, ?, ?, ?, '#166534', ?, '', ?)",
                (user["id"], user["name"], user.get("occupation") or "Primary Member", user.get("group_name") or "My Family", make_initials(user["name"]), now_iso),
            )
            row = conn.execute("SELECT * FROM members WHERE id = ?", (m_cur.lastrowid,)).fetchone()
            conn.execute("UPDATE users SET active_member_id = ? WHERE id = ?", (row["id"], user["id"]))

        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        settings = {
            "invest_rate": float(u_row["invest_rate"]),
            "language": u_row["language"],
            "voice_enabled": bool(u_row["voice_enabled"]),
            "active_member_id": row["id"],
        }
        summary = build_member_summary(conn, user["id"], row, window_days=window_days)
        family = build_family_overview(conn, dict(u_row))
        default_compare = compare_loans(10000.0, 12, 48.0, 8.0, "simple")

        return {
            "user": public_user(u_row),
            "settings": settings,
            "summary": summary,
            "family": family,
            "loan_comparison": default_compare,
        }


@app.patch("/api/settings")
def update_settings(payload: SettingsUpdate, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        if payload.invest_rate is not None:
            conn.execute("UPDATE users SET invest_rate = ? WHERE id = ?", (round(float(payload.invest_rate), 2), user["id"]))
        if payload.language in SUPPORTED_LANGUAGES:
            conn.execute("UPDATE users SET language = ? WHERE id = ?", (payload.language, user["id"]))
        if payload.voice_enabled is not None:
            conn.execute("UPDATE users SET voice_enabled = ? WHERE id = ?", (1 if payload.voice_enabled else 0, user["id"]))
        if payload.group_name is not None and payload.group_name.strip():
            conn.execute("UPDATE users SET group_name = ? WHERE id = ?", (payload.group_name.strip(), user["id"]))
            conn.execute("UPDATE members SET group_name = ? WHERE user_id = ?", (payload.group_name.strip(), user["id"]))
        if payload.active_member_id is not None:
            exists = conn.execute(
                "SELECT id FROM members WHERE id = ? AND user_id = ?",
                (payload.active_member_id, user["id"]),
            ).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail="Member not found")
            conn.execute("UPDATE users SET active_member_id = ? WHERE id = ?", (payload.active_member_id, user["id"]))

        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "invest_rate": float(u_row["invest_rate"]),
            "language": u_row["language"],
            "voice_enabled": bool(u_row["voice_enabled"]),
            "active_member_id": u_row["active_member_id"],
            "group_name": u_row["group_name"],
        }


@app.post("/api/voice/parse")
def api_parse_voice(payload: VoiceParseRequest, user: Dict[str, Any] = Depends(get_current_user)):
    parsed = parse_voice_utterance(payload.transcript, preferred_lang=payload.lang)
    rate = float(user.get("invest_rate") or 1.6)
    if parsed["intent"] == "income" and parsed["amount"]:
        parsed["preview"] = calculate_micro_investment(parsed["amount"], rate)
    return parsed


@app.post("/api/income")
def create_income(payload: IncomeCreate, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        member_id = payload.member_id or user.get("active_member_id")
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (member_id, user["id"])).fetchone()
        if not member:
            raise HTTPException(status_code=404, detail="Member not found")

        rate = payload.invest_rate if payload.invest_rate is not None else float(user.get("invest_rate") or 1.6)
        calc = calculate_micro_investment(payload.income_amount, rate)
        entry_date = (payload.entry_date or date.today().isoformat())[:10]
        now_iso = datetime.now().isoformat(timespec="seconds")

        cur = conn.execute(
            """
            INSERT INTO transactions
            (user_id, member_id, entry_date, income_amount, invest_rate, invest_amount, remaining_amount, source, language, transcript, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                member_id,
                entry_date,
                calc["income"],
                calc["rate_pct"],
                calc["invested"],
                calc["remaining"],
                payload.source,
                payload.language,
                payload.transcript or f"Recorded ₹{int(calc['income'])}",
                now_iso,
            ),
        )
        tx_id = cur.lastrowid

        active_goal = conn.execute(
            "SELECT * FROM goals WHERE user_id = ? AND member_id = ? AND saved_amount < target_amount ORDER BY id ASC LIMIT 1",
            (user["id"], member_id),
        ).fetchone()
        goal_updated = None
        if active_goal:
            new_saved = min(float(active_goal["target_amount"]), float(active_goal["saved_amount"]) + calc["invested"])
            conn.execute("UPDATE goals SET saved_amount = ? WHERE id = ?", (round(new_saved, 2), active_goal["id"]))
            goal_updated = {"id": active_goal["id"], "title": active_goal["title"], "added": calc["invested"]}

        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "transaction_id": tx_id,
            "calculation": calc,
            "goal_updated": goal_updated,
            "summary": build_member_summary(conn, user["id"], member, window_days=30),
            "family": build_family_overview(conn, dict(u_row)),
        }


@app.delete("/api/income/{tx_id}")
def delete_income(tx_id: int, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        tx = conn.execute("SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user["id"])).fetchone()
        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found")
        conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user["id"]))
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (tx["member_id"], user["id"])).fetchone()
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "deleted_id": tx_id,
            "summary": build_member_summary(conn, user["id"], member, window_days=30) if member else None,
            "family": build_family_overview(conn, dict(u_row)),
        }


@app.post("/api/goals")
def create_goal(payload: GoalCreate, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        member_id = payload.member_id or user.get("active_member_id")
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (member_id, user["id"])).fetchone()
        if not member:
            raise HTTPException(status_code=404, detail="Member not found")
        now_iso = datetime.now().isoformat(timespec="seconds")
        cur = conn.execute(
            "INSERT INTO goals (user_id, member_id, title, icon, target_amount, saved_amount, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user["id"], member_id, payload.title.strip(), payload.icon, payload.target_amount, payload.saved_amount, now_iso),
        )
        return {
            "goal_id": cur.lastrowid,
            "summary": build_member_summary(conn, user["id"], member, window_days=30),
        }


@app.post("/api/goals/{goal_id}/contribute")
def contribute_goal(goal_id: int, payload: GoalContribute, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        g = conn.execute("SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user["id"])).fetchone()
        if not g:
            raise HTTPException(status_code=404, detail="Goal not found")
        new_saved = min(float(g["target_amount"]), round(float(g["saved_amount"]) + payload.amount, 2))
        conn.execute("UPDATE goals SET saved_amount = ? WHERE id = ?", (new_saved, goal_id))
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (g["member_id"], user["id"])).fetchone()
        return {"summary": build_member_summary(conn, user["id"], member, window_days=30)}


@app.delete("/api/goals/{goal_id}")
def delete_goal(goal_id: int, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        g = conn.execute("SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user["id"])).fetchone()
        if not g:
            raise HTTPException(status_code=404, detail="Goal not found")
        conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, user["id"]))
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (g["member_id"], user["id"])).fetchone()
        return {"summary": build_member_summary(conn, user["id"], member, window_days=30)}


@app.post("/api/members")
def create_member(payload: MemberCreate, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        colors = ["#166534", "#B45309", "#0F766E", "#1D4ED8", "#9A3412", "#6D28D9"]
        count = conn.execute("SELECT COUNT(*) FROM members WHERE user_id = ?", (user["id"],)).fetchone()[0]
        color = colors[count % len(colors)]
        now_iso = datetime.now().isoformat(timespec="seconds")
        cur = conn.execute(
            "INSERT INTO members (user_id, name, role, group_name, avatar_color, initials, phone_hint, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                payload.name.strip(),
                payload.role.strip(),
                user.get("group_name") or "My Family & SHG",
                color,
                make_initials(payload.name),
                payload.phone_hint.strip(),
                now_iso,
            ),
        )
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "member_id": cur.lastrowid,
            "family": build_family_overview(conn, dict(u_row)),
        }


@app.delete("/api/members/{member_id}")
def delete_member(member_id: int, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM members WHERE user_id = ?", (user["id"],)).fetchone()[0]
        if count <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove your only primary member.")
        m = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (member_id, user["id"])).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Member not found")
        conn.execute("DELETE FROM members WHERE id = ? AND user_id = ?", (member_id, user["id"]))
        if user.get("active_member_id") == member_id:
            nxt = conn.execute("SELECT id FROM members WHERE user_id = ? ORDER BY id ASC LIMIT 1", (user["id"],)).fetchone()
            conn.execute("UPDATE users SET active_member_id = ? WHERE id = ?", (nxt["id"], user["id"]))
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {"family": build_family_overview(conn, dict(u_row)), "active_member_id": u_row["active_member_id"]}


@app.post("/api/loans/compare")
def api_compare_loans(payload: LoanCompareRequest):
    return compare_loans(
        principal=payload.principal,
        months=payload.months,
        moneylender_rate=payload.moneylender_rate,
        govt_rate=payload.govt_rate,
        mode=payload.mode,
    )


@app.post("/api/emergency/assess")
def api_emergency(payload: EmergencyRequest, user: Dict[str, Any] = Depends(get_current_user)):
    with get_db() as conn:
        member_id = payload.member_id or user.get("active_member_id")
        tx_sum = conn.execute(
            "SELECT COALESCE(SUM(invest_amount), 0) AS s FROM transactions WHERE user_id = ? AND member_id = ?",
            (user["id"], member_id),
        ).fetchone()["s"]
        return compute_emergency_plan(float(tx_sum), payload.requested_amount, payload.months)


@app.post("/api/demo/simulate-gap")
def api_simulate_gap(
    member_id: Optional[int] = Query(None),
    days: int = Query(2, ge=2, le=10),
    user: Dict[str, Any] = Depends(get_current_user),
):
    with get_db() as conn:
        target_id = member_id or user.get("active_member_id")
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (target_id, user["id"])).fetchone()
        if not member:
            raise HTTPException(status_code=404, detail="Member not found")
        latest = conn.execute(
            "SELECT MAX(entry_date) AS mx FROM transactions WHERE user_id = ? AND member_id = ?",
            (user["id"], target_id),
        ).fetchone()["mx"]
        if latest:
            latest_date = datetime.strptime(latest[:10], "%Y-%m-%d").date()
            desired = date.today() - timedelta(days=days)
            shift = (latest_date - desired).days
            if shift > 0:
                txs = conn.execute(
                    "SELECT id, entry_date FROM transactions WHERE user_id = ? AND member_id = ?",
                    (user["id"], target_id),
                ).fetchall()
                for t in txs:
                    old_d = datetime.strptime(t["entry_date"][:10], "%Y-%m-%d").date()
                    new_d = (old_d - timedelta(days=shift)).isoformat()
                    conn.execute("UPDATE transactions SET entry_date = ? WHERE id = ?", (new_d, t["id"]))
        else:
            # No entries yet: insert a note? No, leave clean and notify client.
            pass
        return {"summary": build_member_summary(conn, user["id"], member, window_days=30)}


@app.post("/api/account/clear-history")
def api_clear_history(user: Dict[str, Any] = Depends(get_current_user)):
    """Clear transactions for the logged-in user only (keeps their account & members)."""
    with get_db() as conn:
        conn.execute("DELETE FROM transactions WHERE user_id = ?", (user["id"],))
        mid = user.get("active_member_id")
        member = conn.execute("SELECT * FROM members WHERE id = ? AND user_id = ?", (mid, user["id"])).fetchone()
        u_row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        return {
            "summary": build_member_summary(conn, user["id"], member, window_days=30),
            "family": build_family_overview(conn, dict(u_row)),
        }


# Static frontend
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn
    init_db(force_reset=False)
    port = int(os.environ.get("PORT", "8080"))
    print(f"GramSaathi v2 running at http://127.0.0.1:{port}")
    uvicorn.run("app:app", host="127.0.0.1", port=port, reload=False)
