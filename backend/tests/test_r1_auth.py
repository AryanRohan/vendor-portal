from datetime import timedelta

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError

from app import security
from app.db import engine
from app.models import RefreshToken

API = "/api/v1"


def test_r1_login_issues_access_and_httponly_refresh_cookie(client, make_user):
    make_user("alex@company.com", "admin", name="Alex Morgan")
    res = client.post(
        f"{API}/auth/login",
        json={"email": "ALEX@company.com", "password": "Correct-horse-1"},
        headers={"User-Agent": "TestBrowser/1.0"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["access_token"]
    assert body["expires_in"] == 900
    assert "refresh_token" in client.cookies

    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alex@company.com"
    assert me.json()["role"] == "admin"


def test_r1_refresh_token_rotates_and_reuse_ends_entire_session(client, make_user, login):
    make_user("a@company.com", "admin")
    access = login("a@company.com").json()["access_token"]
    old_refresh = client.cookies["refresh_token"]

    r1 = client.post(f"{API}/auth/refresh")
    assert r1.status_code == 200
    new_refresh = client.cookies["refresh_token"]
    assert new_refresh != old_refresh

    # Replay the old (already rotated) refresh token
    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh, path="/api/v1/auth")
    replay = client.post(f"{API}/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] == "token_reused"

    # The latest refresh token AND the access token for that session are now dead
    client.cookies.clear()
    client.cookies.set("refresh_token", new_refresh, path="/api/v1/auth")
    assert client.post(f"{API}/auth/refresh").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {access}"}).status_code == 401


def test_r1_expired_refresh_token_rejected(client, make_user, login):
    make_user("a@company.com", "admin")
    login("a@company.com")
    with engine.begin() as c:
        c.execute(update(RefreshToken).values(expires_at=security.now() - timedelta(seconds=1)))
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_r1_logout_and_logout_all_revoke_sessions(client, make_user, login):
    make_user("a@company.com", "admin")
    t1 = login("a@company.com").json()["access_token"]
    assert client.post(f"{API}/auth/logout").status_code == 204
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {t1}"}).status_code == 401

    t2 = login("a@company.com").json()["access_token"]
    t3 = login("a@company.com").json()["access_token"]
    assert client.post(f"{API}/auth/logout-all", headers={"Authorization": f"Bearer {t3}"}).status_code == 204
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {t2}"}).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {t3}"}).status_code == 401


def test_r1_session_list_and_revoke_own_only(client, make_user, login):
    make_user("one@company.com", "vendor")
    make_user("two@company.com", "vendor")
    t1 = login("one@company.com", headers={"User-Agent": "DeviceA"}).json()["access_token"]
    t2 = login("two@company.com", headers={"User-Agent": "DeviceB"}).json()["access_token"]

    s1 = client.get(f"{API}/auth/sessions", headers={"Authorization": f"Bearer {t1}"}).json()
    s2 = client.get(f"{API}/auth/sessions", headers={"Authorization": f"Bearer {t2}"}).json()
    assert len(s1) == 1 and s1[0]["is_current"] is True
    assert len(s2) == 1 and s2[0]["is_current"] is True

    # Cannot revoke another user's session (404)
    assert client.delete(
        f"{API}/auth/sessions/{s2[0]['id']}",
        headers={"Authorization": f"Bearer {t1}"},
    ).status_code == 404

    # Can revoke own session
    assert client.delete(
        f"{API}/auth/sessions/{s1[0]['id']}",
        headers={"Authorization": f"Bearer {t1}"},
    ).status_code == 204
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {t1}"}).status_code == 401


def test_r1_change_password_revokes_other_sessions(client, make_user, login):
    make_user("a@company.com", "admin")
    other = login("a@company.com").json()["access_token"]
    current = login("a@company.com").json()["access_token"]

    res = client.post(
        f"{API}/auth/change-password",
        json={"current_password": "Correct-horse-1", "new_password": "New-strong-pass-2"},
        headers={"Authorization": f"Bearer {current}"},
    )
    assert res.status_code == 200
    assert res.json()["revoked_other_sessions"] == 1
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {current}"}).status_code == 200
    assert login("a@company.com", "Correct-horse-1").status_code == 401
    assert login("a@company.com", "New-strong-pass-2").status_code == 200


def test_r1_register_always_vendor_and_opens_session(client):
    res = client.post(
        f"{API}/auth/register",
        json={
            "company": "Supplier Corp",
            "tax_id": "SUP-1001",
            "name": "Maya Rao",
            "email": "maya@supplier.com",
            "password": "Strong-password-1",
            "role": "admin",
        },
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["role"] == "vendor"
    assert me["email"] == "maya@supplier.com"
    assert me["vendor_id"] is not None
    assert me["vendor_code"] == "VND-0001"

    dup = client.post(
        f"{API}/auth/register",
        json={
            "company": "Supplier Two",
            "tax_id": "SUP-1002",
            "name": "Maya 2",
            "email": "maya@supplier.com",
            "password": "Strong-password-1",
        },
    )
    assert dup.status_code == 409


def test_r1_deactivated_user_revoked_and_blocked(client, make_user, login, auth_headers):
    make_user("admin@company.com", "admin")
    target = make_user("staff@company.com", "procurement")
    staff_token = login("staff@company.com").json()["access_token"]
    admin_hdr = auth_headers("admin@company.com")

    off = client.patch(f"{API}/users/{target.id}", json={"is_active": False}, headers=admin_hdr)
    assert off.status_code == 200
    assert off.json()["is_active"] is False
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {staff_token}"}).status_code == 401
    assert login("staff@company.com").status_code == 403


def test_admin_routes_and_append_only_audit_log(client, make_user, auth_headers):
    make_user("admin@company.com", "admin")
    make_user("vendor@company.com", "vendor")
    v_hdr = auth_headers("vendor@company.com")
    a_hdr = auth_headers("admin@company.com")

    assert client.get(f"{API}/users", headers=v_hdr).status_code == 403
    assert client.get(f"{API}/audit-logs", headers=v_hdr).status_code == 403
    assert client.get(f"{API}/audit-logs", headers=a_hdr).status_code == 200
    assert client.get(f"{API}/health").json() == {"status": "ok"}

    for sql in ("UPDATE audit_logs SET action='x'", "DELETE FROM audit_logs", "TRUNCATE audit_logs"):
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as c:
                c.execute(text(sql))
