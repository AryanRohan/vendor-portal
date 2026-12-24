from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import update

from app import security
from app.db import engine
from app.models import LoginFailure, User

API = "/api/v1"


def test_r3_five_failures_lock_account_for_15_minutes(make_user, login):
    make_user("a@company.com", "admin")
    for _ in range(5):
        assert login("a@company.com", "wrong-password").status_code == 401

    locked = login("a@company.com")
    assert locked.status_code == 423
    assert locked.json()["code"] == "account_locked"

    with engine.begin() as c:
        c.execute(update(User).values(locked_until=security.now() - timedelta(seconds=1)))
    assert login("a@company.com").status_code == 200


def test_r3_parallel_guesses_are_all_counted(make_user, login):
    make_user("a@company.com", "admin")
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda _: login("a@company.com", "wrong"), range(5)))
    assert all(r.status_code == 401 for r in results)
    assert login("a@company.com").status_code == 423


def test_r3_old_failures_outside_window_do_not_lock(make_user, login):
    make_user("a@company.com", "admin")
    for _ in range(4):
        assert login("a@company.com", "wrong").status_code == 401
    with engine.begin() as c:
        c.execute(update(LoginFailure).values(at=security.now() - timedelta(minutes=16)))
    assert login("a@company.com", "wrong").status_code == 401
    assert login("a@company.com").status_code == 200


def test_r3_admin_unlock_and_settings(client, make_user, login, auth_headers):
    admin = make_user("admin@company.com", "admin")
    target = make_user("user@company.com", "procurement")
    for _ in range(5):
        login("user@company.com", "wrong")
    assert login("user@company.com").status_code == 423

    adm_hdr = auth_headers("admin@company.com")
    assert client.post(f"{API}/users/{target.id}/unlock", headers=adm_hdr).status_code == 200
    assert login("user@company.com").status_code == 200

    # Admin can update lockout settings
    rows = client.get(f"{API}/settings", headers=adm_hdr).json()
    assert any(r["key"] == "login_max_failures" for r in rows)
    upd = client.patch(f"{API}/settings/login_max_failures", json={"value": 3}, headers=adm_hdr)
    assert upd.status_code == 200 and upd.json()["value"] == 3
    assert client.patch(f"{API}/settings/login_max_failures", json={"value": 0}, headers=adm_hdr).status_code == 422

    # Non-admin cannot touch settings or unlock
    p_hdr = auth_headers("user@company.com")
    assert client.get(f"{API}/settings", headers=p_hdr).status_code == 403
    assert client.post(f"{API}/users/{admin.id}/unlock", headers=p_hdr).status_code == 403
