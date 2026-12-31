"""Shared test helper: authenticated test clients.

Importing this module before ``main`` guarantees SESSION_SECRET is set (auth.py
reads it at import time and refuses to start without it).
"""
import os

os.environ.setdefault("SESSION_SECRET", "unit-test-session-secret-do-not-use-in-prod")


def sign_in(client, username="owner", password="ledger-test-pass", role="owner",
            space_id=None):
    """Create a user via signup (or reuse it) and log in; returns the public user."""
    body = {"username": username, "password": password, "role": role}
    if space_id is not None:
        body["space_id"] = space_id
    res = client.post("/api/auth/signup", json=body)
    if res.status_code not in (201, 409):
        raise AssertionError(f"signup failed: {res.status_code} {res.text}")
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    if res.status_code != 200:
        # the pre-seeded demo owner may already exist with the demo password
        demo = os.environ.get("DEMO_PASSWORD", "renewal-demo-2026")
        res = client.post("/api/auth/login", json={"username": username, "password": demo})
    assert res.status_code == 200, res.text
    return res.json()


def sign_in_owner(client):
    return sign_in(client, username="owner", role="owner")
