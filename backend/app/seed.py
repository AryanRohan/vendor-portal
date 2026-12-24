"""Creates the 3 internal staff accounts for local development. Zero dummy vendors."""
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import User
from app.services.users import create_user

STAFF = (
    ("admin@example.com", "Alex Morgan", "admin"),
    ("procurement@example.com", "Priya Nair", "procurement"),
    ("finance@example.com", "Daniel Brooks", "finance"),
)

password = os.environ["SEED_PASSWORD"]

with Session(engine, expire_on_commit=False) as db:
    for email, name, role in STAFF:
        if not db.scalar(select(User).where(User.email == email)):
            create_user(db, None, email=email, name=name, password=password, role=role)
            print("seeded", email)
