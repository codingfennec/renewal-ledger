"""Auth: hashed passwords, signed session cookies, roles, per-space isolation.

Passwords are bcrypt-hashed (never plaintext). Sessions are HMAC-signed cookies
whose secret comes from the ``SESSION_SECRET`` env var — the server refuses to
start without it. Roles: owner (all spaces, full rights), staff (mutate own
space), viewer (read own space).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

ROLES = ("owner", "staff", "viewer")
COOKIE_NAME = "ledger_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600

# Read once at import; fail fast so a missing secret can never ship silently.
SECRET = os.environ.get("SESSION_SECRET", "")
if not SECRET:
    raise RuntimeError("SESSION_SECRET env var is required (session signing secret)")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def make_token(user: dict) -> str:
    payload = {
        "uid": user["id"],
        "role": user["role"],
        "space_id": user["space_id"],
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def parse_token(token: str) -> dict | None:
    """Return the session payload, or None if tampered/expired/malformed."""
    try:
        body, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload["exp"] < time.time():
            return None
        return payload
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


def load_user(conn, token: str) -> dict | None:
    payload = parse_token(token)
    if payload is None:
        return None
    row = conn.execute(
        "SELECT id, username, role, space_id FROM users WHERE id = ?", (payload["uid"],)
    ).fetchone()
    return dict(row) if row else None


def current_user(request: Request) -> dict:
    """FastAPI dependency: authenticated user or 401."""
    conn = request.app.state.conn
    token = request.cookies.get(COOKIE_NAME, "")
    user = load_user(conn, token) if token else None
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def require_write(user: dict) -> None:
    """Viewers are read-only; owner and staff may mutate."""
    if user["role"] == "viewer":
        raise HTTPException(status_code=403, detail="viewers have read-only access")


def check_space(user: dict, space_id: int) -> None:
    """Per-space isolation: staff/viewer are confined to their own space."""
    if user["role"] == "owner":
        return
    if user["space_id"] is None or user["space_id"] != space_id:
        raise HTTPException(status_code=403, detail="obligation belongs to another space")


def scope_space(user: dict, requested: int | None) -> int | None:
    """Effective space filter for GETs: staff/viewer forced to their own space."""
    if user["role"] == "owner":
        return requested
    return user["space_id"]


router = APIRouter(prefix="/api/auth")

MIN_PASSWORD_LEN = 8


class SignupIn(BaseModel):
    username: str
    password: str
    role: str = "staff"
    space_id: int | None = None


def _set_cookie(response: Response, user: dict) -> None:
    response.set_cookie(
        COOKIE_NAME, make_token(user),
        httponly=True, samesite="lax", max_age=SESSION_TTL_SECONDS,
    )


def _public(user: dict) -> dict:
    return {k: user[k] for k in ("id", "username", "role", "space_id")}


@router.post("/signup", status_code=201)
def signup(body: SignupIn, response: Response):
    conn = request_conn(response)
    username = body.username.strip().lower()
    if len(username) < 3:
        raise HTTPException(status_code=422, detail="username must be at least 3 characters")
    if len(body.password) < MIN_PASSWORD_LEN:
        raise HTTPException(
            status_code=422, detail=f"password must be at least {MIN_PASSWORD_LEN} characters"
        )
    if body.role not in ROLES:
        raise HTTPException(status_code=422, detail=f"role must be one of {ROLES}")
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(status_code=409, detail="username already taken")
    if body.space_id is not None and body.role != "owner":
        if conn.execute("SELECT 1 FROM spaces WHERE id = ?", (body.space_id,)).fetchone() is None:
            raise HTTPException(status_code=422, detail=f"space {body.space_id} does not exist")
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, role, space_id) VALUES (?, ?, ?, ?)",
        (username, hash_password(body.password), body.role, body.space_id),
    )
    conn.commit()
    user = {"id": cur.lastrowid, "username": username, "role": body.role,
            "space_id": body.space_id}
    _set_cookie(response, user)
    return _public(user)


def request_conn(response: Response) -> object:
    """Resolve the shared connection without importing main at module load."""
    from main import app  # noqa: PLC0415 — lazy to avoid a circular import
    return app.state.conn


@router.post("/login")
def login(body: SignupIn, response: Response):
    conn = request_conn(response)
    username = body.username.strip().lower()
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="invalid username or password")
    user = dict(row)
    _set_cookie(response, user)
    return _public(user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    """Session state: 200 with the user, or 200 with ``user: null`` when anonymous."""
    token = request.cookies.get(COOKIE_NAME, "")
    user = load_user(request.app.state.conn, token) if token else None
    return {"user": _public(user) if user else None}
