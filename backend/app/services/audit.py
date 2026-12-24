from sqlalchemy.orm import Session

from app.models import AuditLog


def record(db: Session, user_id, action, entity, entity_id, old=None, new=None):
    """Add to the caller's transaction: the change and its record commit together."""
    db.add(AuditLog(user_id=user_id, action=action, entity=entity, entity_id=entity_id,
                    old_value=old, new_value=new))
