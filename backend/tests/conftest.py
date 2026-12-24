import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/portal_test")
os.environ.setdefault("JWT_SECRET", "test-only-secret-at-least-32-characters")
os.environ["COOKIE_SECURE"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.services.users import create_user

PASSWORD = "Correct-horse-1"


@pytest.fixture(autouse=True)
def fresh_db():
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("Tests wipe the database: point DATABASE_URL at a *_test database")
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def make_user():
    def make(
        email: str,
        role: str = "admin",
        name: str | None = None,
        password: str = PASSWORD,
        company: str | None = None,
        tax_id: str | None = None,
    ):
        with Session(engine, expire_on_commit=False) as db:
            if role == "vendor":
                company = company or f"{email.split('@')[0].title()} Supplies"
                tax_id = tax_id or f"TAX-{email.split('@')[0].upper()}"
            return create_user(
                db,
                None,
                email=email,
                name=name or email.split("@")[0].title(),
                password=password,
                role=role,
                company=company,
                tax_id=tax_id,
            )

    return make


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def login(client):
    def do(email: str, password: str = PASSWORD, headers: dict | None = None):
        return client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            headers=headers or {},
        )

    return do


@pytest.fixture
def auth_headers(login):
    return lambda email: {"Authorization": f"Bearer {login(email).json()['access_token']}"}
