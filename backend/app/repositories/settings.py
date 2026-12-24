from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Setting


def get_value(db: Session, key: str, default):
    row = db.get(Setting, key)
    return row.value if row is not None else default


def list_settings(db: Session) -> list[Setting]:
    return list(db.scalars(select(Setting).order_by(Setting.key)).all())
