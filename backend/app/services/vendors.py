from datetime import date
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import (
    User,
    Vendor,
    VendorBankDetail,
    VendorContact,
    VendorDocument,
    VendorStatusHistory,
)
from app.repositories import settings as settings_repo
from app.repositories import vendors as repo
from app.services import audit
from app.storage import storage, validate_upload

# Single source of truth for vendor status transitions (Rule R5).
# (current_status, action) -> (next_status, allowed_roles, requires_reason)
VENDOR_TRANSITIONS: dict[tuple[str, str], tuple[str, tuple[str, ...], bool]] = {
    ("draft", "submit"): ("submitted", ("vendor",), False),
    ("submitted", "start_review"): ("under_review", ("procurement",), False),
    ("under_review", "approve"): ("approved", ("procurement",), False),
    ("under_review", "reject"): ("rejected", ("procurement",), True),
    ("under_review", "send_back"): ("draft", ("procurement",), True),
    ("approved", "suspend"): ("suspended", ("procurement",), True),
    ("suspended", "reinstate"): ("approved", ("procurement",), True),
}

_PROFILE_FIELDS = (
    "name",
    "legal_name",
    "business_type",
    "category",
    "website",
    "address",
    "city",
    "state",
    "postal_code",
    "country",
    "tax_id",
    "tax_country",
    "tax_registered_name",
    "onboarding_step",
)


def _mandatory_doc_types(db: Session) -> list[str]:
    val = settings_repo.get_value(db, "mandatory_doc_types", ["tax_certificate"])
    return list(val) if isinstance(val, list) else ["tax_certificate"]


def _require_draft(vendor: Vendor):
    if vendor.status != "draft":
        raise AppError(409, "not_allowed", "Only a draft profile can be edited")


def _record_transition(db: Session, vendor: Vendor, user: User, to_status: str, reason: str | None = None):
    old_status = vendor.status
    vendor.status = to_status
    db.add(
        VendorStatusHistory(
            vendor_id=vendor.id,
            from_status=old_status,
            to_status=to_status,
            reason=reason,
            changed_by=user.id,
        )
    )
    audit.record(
        db,
        user.id,
        f"vendor.{to_status}",
        "vendor",
        vendor.id,
        {"status": old_status},
        {"status": to_status, **({"reason": reason} if reason else {})},
    )


def _missing_items(vendor: Vendor, contacts, bank_details, documents, mandatory_docs: list[str]) -> dict[str, str]:
    missing: dict[str, str] = {}
    if not (vendor.name or "").strip():
        missing["company.name"] = "Display name required"
    if not (vendor.legal_name or "").strip():
        missing["company.legal_name"] = "Legal name required"
    if not (vendor.country or "").strip():
        missing["company.country"] = "Country required"
    if not contacts:
        missing["contacts"] = "Add at least one contact"
    if not (vendor.tax_id or "").strip():
        missing["tax.tax_id"] = "Tax ID required"
    if not (vendor.tax_country or "").strip():
        missing["tax.tax_country"] = "Tax country required"
    if not any(b.status == "active" for b in bank_details):
        missing["bank"] = "Add bank details"
    today = security.now().date()
    present_docs = {d.doc_type for d in documents if d.expires_at is None or d.expires_at >= today}
    for req in mandatory_docs:
        if req not in present_docs:
            missing[f"documents.{req}"] = f"Upload a current {req.replace('_', ' ')}"
    return missing


def _bank_snapshot(b: VendorBankDetail) -> dict:
    last4 = b.account_number[-4:] if len(b.account_number) >= 4 else b.account_number
    return {
        "bank_name": b.bank_name,
        "account_holder": b.account_holder,
        "account_last4": last4,
        "routing_code": b.routing_code,
        "swift_code": b.swift_code,
        "status": b.status,
    }


def get_vendor_detail(db: Session, user: User, vendor_id: UUID) -> dict:
    vendor = repo.get_vendor(db, user, vendor_id)
    contacts = repo.list_contacts(db, user, vendor.id)
    bank_details = repo.list_bank_details(db, user, vendor.id)
    documents = repo.list_documents(db, user, vendor.id)
    history = repo.list_status_history(db, user, vendor.id)
    mandatory_docs = _mandatory_doc_types(db)

    user_ids = (
        {b.requested_by for b in bank_details}
        | {b.approved_by for b in bank_details}
        | {h.changed_by for h in history}
    )
    names = repo.user_name_map(db, user_ids)

    banks_out = [
        {
            "id": b.id,
            "vendor_id": b.vendor_id,
            "bank_name": b.bank_name,
            "account_holder": b.account_holder,
            "account_number": b.account_number,
            "routing_code": b.routing_code,
            "swift_code": b.swift_code,
            "status": b.status,
            "requested_by": b.requested_by,
            "requested_by_name": names.get(b.requested_by),
            "approved_by": b.approved_by,
            "approved_by_name": names.get(b.approved_by),
            "requested_at": b.requested_at,
            "reviewed_at": b.reviewed_at,
            "review_note": b.review_note,
        }
        for b in bank_details
    ]
    history_out = [
        {
            "id": h.id,
            "vendor_id": h.vendor_id,
            "from_status": h.from_status,
            "to_status": h.to_status,
            "reason": h.reason,
            "changed_by": h.changed_by,
            "changed_by_name": names.get(h.changed_by),
            "changed_at": h.changed_at,
        }
        for h in history
    ]

    return {
        "vendor": vendor,
        "contacts": contacts,
        "bank_details": banks_out,
        "documents": documents,
        "history": history_out,
        "missing": _missing_items(vendor, contacts, bank_details, documents, mandatory_docs),
        "mandatory_doc_types": mandatory_docs,
    }


def update_own_profile(db: Session, user: User, fields: dict) -> Vendor:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    old: dict = {}
    new: dict = {}
    for key in _PROFILE_FIELDS:
        if key in fields and fields[key] is not None:
            val = fields[key].strip() if isinstance(fields[key], str) else fields[key]
            if val == "" and key in ("name", "tax_id", "onboarding_step"):
                continue
            current = getattr(vendor, key)
            stored = val if val != "" else None
            if current != stored:
                old[key] = current
                new[key] = stored
                setattr(vendor, key, stored)
    if new:
        audit.record(db, user.id, "vendor.updated", "vendor", vendor.id, old, new)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "already_exists", "A vendor with this tax ID already exists")
    return vendor


def add_contact(db: Session, user: User, data: dict) -> VendorContact:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    existing = repo.list_contacts(db, user, vendor.id)
    make_primary = bool(data.get("is_primary")) or len(existing) == 0
    if make_primary:
        for c in existing:
            if c.is_primary:
                c.is_primary = False
        db.flush()
    contact = VendorContact(
        vendor_id=vendor.id,
        name=data["name"].strip(),
        email=data["email"].lower().strip(),
        phone=(data.get("phone") or "").strip() or None,
        role_title=(data.get("role_title") or "").strip() or None,
        is_primary=make_primary,
    )
    db.add(contact)
    db.flush()
    audit.record(
        db, user.id, "vendor.contact_added", "vendor", vendor.id, None,
        {"contact_id": str(contact.id), "email": contact.email, "is_primary": contact.is_primary},
    )
    db.commit()
    return contact


def update_contact(db: Session, user: User, contact_id: UUID, data: dict) -> VendorContact:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    contact = repo.get_contact(db, user, contact_id, lock=True)
    if contact.is_primary and data.get("is_primary") is False:
        raise AppError(409, "primary_required", "Make another contact primary instead")
    if data.get("is_primary"):
        for c in repo.list_contacts(db, user, vendor.id):
            if c.id != contact.id and c.is_primary:
                c.is_primary = False
        db.flush()
    old: dict = {}
    new: dict = {}
    for key, val in data.items():
        if val is None:
            continue
        if isinstance(val, str):
            val = val.strip()
            if key == "email":
                val = val.lower()
            elif val == "":
                val = None
        if getattr(contact, key) != val:
            old[key] = getattr(contact, key)
            new[key] = val
            setattr(contact, key, val)
    if new:
        audit.record(db, user.id, "vendor.contact_updated", "vendor", vendor.id, old, new)
    db.commit()
    return contact


def delete_contact(db: Session, user: User, contact_id: UUID) -> None:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    contact = repo.get_contact(db, user, contact_id, lock=True)
    was_primary = contact.is_primary
    audit.record(
        db, user.id, "vendor.contact_deleted", "vendor", vendor.id,
        {"contact_id": str(contact.id), "email": contact.email}, None,
    )
    db.delete(contact)
    db.flush()
    if was_primary:
        remaining = repo.list_contacts(db, user, vendor.id)
        if remaining:
            remaining[0].is_primary = True
    db.commit()


def save_draft_bank(db: Session, user: User, data: dict) -> VendorBankDetail:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    existing = repo.get_active_bank(db, user, vendor.id, lock=True)
    moment = security.now()
    clean = {
        "bank_name": data["bank_name"].strip(),
        "account_holder": data["account_holder"].strip(),
        "account_number": data["account_number"].strip(),
        "routing_code": data["routing_code"].strip(),
        "swift_code": (data.get("swift_code") or "").strip() or None,
    }
    if existing:
        old = _bank_snapshot(existing)
        for k, v in clean.items():
            setattr(existing, k, v)
        existing.requested_by = user.id
        existing.requested_at = moment
        bank = existing
    else:
        old = None
        bank = VendorBankDetail(
            vendor_id=vendor.id,
            status="active",
            requested_by=user.id,
            requested_at=moment,
            **clean,
        )
        db.add(bank)
        db.flush()
    audit.record(db, user.id, "vendor.bank_saved", "vendor", vendor.id, old, _bank_snapshot(bank))
    db.commit()
    return bank


def upload_document(
    db: Session,
    user: User,
    *,
    doc_type: str,
    document_number: str | None,
    issued_at: date | None,
    expires_at: date | None,
    filename: str | None,
    content_type: str | None,
    data: bytes,
) -> VendorDocument:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    if vendor.status not in ("draft", "approved"):
        raise AppError(409, "not_allowed", "Documents can only be uploaded while draft or approved")
    clean_name, mime, key = validate_upload(filename, content_type, data)
    if issued_at and expires_at and expires_at < issued_at:
        raise AppError(422, "validation_error", "Expiry date is before the issue date",
                       {"expires_at": "Must be on or after the issue date"})
    mandatory = doc_type in _mandatory_doc_types(db)
    storage.save(key, data)
    doc = VendorDocument(
        vendor_id=vendor.id,
        doc_type=doc_type,
        is_mandatory=mandatory,
        document_number=(document_number or "").strip() or None,
        filename=clean_name,
        content_type=mime,
        size_bytes=len(data),
        storage_key=key,
        issued_at=issued_at,
        expires_at=expires_at,
        uploaded_by=user.id,
    )
    db.add(doc)
    db.flush()
    audit.record(
        db, user.id, "vendor.document_uploaded", "vendor", vendor.id, None,
        {"document_id": str(doc.id), "doc_type": doc_type, "filename": clean_name, "is_mandatory": mandatory},
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    return doc


def download_document(db: Session, user: User, vendor_id: UUID, doc_id: UUID) -> tuple[VendorDocument, bytes]:
    doc = repo.get_document(db, user, vendor_id, doc_id)
    return doc, storage.read(doc.storage_key)


def delete_document(db: Session, user: User, doc_id: UUID) -> None:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    _require_draft(vendor)
    doc = repo.get_document(db, user, vendor.id, doc_id, lock=True)
    key = doc.storage_key
    audit.record(
        db, user.id, "vendor.document_deleted", "vendor", vendor.id,
        {"document_id": str(doc.id), "doc_type": doc.doc_type, "filename": doc.filename}, None,
    )
    db.delete(doc)
    db.commit()
    storage.delete(key)


def submit_profile(db: Session, user: User) -> Vendor:
    vendor = repo.get_vendor(db, user, user.vendor_id, lock=True)
    transition = VENDOR_TRANSITIONS.get((vendor.status, "submit"))
    if not transition:
        raise AppError(409, "invalid_transition", f"Cannot submit when status is '{vendor.status}'")
    contacts = repo.list_contacts(db, user, vendor.id)
    banks = repo.list_bank_details(db, user, vendor.id)
    docs = repo.list_documents(db, user, vendor.id)
    missing = _missing_items(vendor, contacts, banks, docs, _mandatory_doc_types(db))
    if missing:
        raise AppError(422, "incomplete_profile", "Complete all required fields before submitting", missing)
    vendor.submitted_at = security.now()
    vendor.rejection_reason = None
    _record_transition(db, vendor, user, transition[0])
    db.commit()
    return vendor


def decide(db: Session, user: User, vendor_id: UUID, action: str, reason: str | None) -> Vendor:
    vendor = repo.get_vendor(db, user, vendor_id, lock=True)
    transition = VENDOR_TRANSITIONS.get((vendor.status, action))
    if not transition:
        raise AppError(
            409,
            "invalid_transition",
            f"Action '{action}' is not allowed when vendor is '{vendor.status}'",
        )
    to_status, allowed_roles, requires_reason = transition
    if user.role not in allowed_roles:
        raise AppError(403, "forbidden", "Your role cannot perform this action")
    clean_reason = (reason or "").strip() or None
    if requires_reason and not clean_reason:
        raise AppError(422, "reason_required", "A reason is required for this action", {"reason": "Required"})

    if action == "approve":
        missing = _missing_items(
            vendor,
            repo.list_contacts(db, user, vendor.id),
            repo.list_bank_details(db, user, vendor.id),
            repo.list_documents(db, user, vendor.id),
            _mandatory_doc_types(db),
        )
        if missing:
            raise AppError(422, "incomplete_profile", "This vendor can no longer be approved. Send it back", missing)

    moment = security.now()
    vendor.reviewed_at = moment
    vendor.reviewed_by = user.id
    if action == "suspend":
        vendor.suspended_at = moment
    elif action == "reinstate":
        vendor.suspended_at = None
    vendor.rejection_reason = clean_reason if action in ("reject", "send_back", "suspend") else None
    _record_transition(db, vendor, user, to_status, reason=clean_reason)
    db.commit()
    return vendor


def request_bank_change(db: Session, user: User, vendor_id: UUID, data: dict) -> VendorBankDetail:
    vendor = repo.get_vendor(db, user, vendor_id, lock=True)
    if vendor.status != "approved":
        raise AppError(409, "invalid_transition", "Bank change requests apply only to approved vendors")
    clean = {
        "bank_name": data["bank_name"].strip(),
        "account_holder": data["account_holder"].strip(),
        "account_number": data["account_number"].strip(),
        "routing_code": data["routing_code"].strip(),
        "swift_code": (data.get("swift_code") or "").strip() or None,
    }
    change = VendorBankDetail(
        vendor_id=vendor.id,
        status="pending",
        requested_by=user.id,
        requested_at=security.now(),
        **clean,
    )
    try:
        db.add(change)
        db.flush()
        audit.record(
            db, user.id, "vendor.bank_change_requested", "vendor", vendor.id, None,
            {"change_id": str(change.id), **_bank_snapshot(change)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "pending_change_exists", "A bank detail change is already awaiting approval")
    return change


def approve_bank_change(
    db: Session, user: User, vendor_id: UUID, change_id: UUID, note: str | None = None
) -> VendorBankDetail:
    vendor = repo.get_vendor(db, user, vendor_id, lock=True)
    if vendor.status != "approved":
        raise AppError(409, "invalid_transition", "Vendor must be approved to activate bank changes")
    banks = repo.list_bank_details(db, user, vendor.id, lock=True)
    change = next((b for b in banks if b.id == change_id), None)
    if change is None:
        raise AppError(404, "not_found", "Bank change not found")
    if change.status != "pending":
        raise AppError(409, "invalid_transition", "Only a pending bank change can be approved")
    if change.requested_by == user.id:
        raise AppError(409, "self_approval_not_allowed", "A second internal user must approve this bank change")

    active = next((b for b in banks if b.status == "active"), None)
    old_snap = _bank_snapshot(active) if active else None
    moment = security.now()
    if active:
        active.status = "superseded"
        db.flush()
    change.status = "active"
    change.approved_by = user.id
    change.reviewed_at = moment
    change.review_note = (note or "").strip() or None
    audit.record(
        db, user.id, "vendor.bank_change_approved", "vendor", vendor.id,
        old_snap, {"change_id": str(change.id), **_bank_snapshot(change)},
    )
    db.commit()
    return change


def reject_bank_change(
    db: Session, user: User, vendor_id: UUID, change_id: UUID, reason: str
) -> VendorBankDetail:
    repo.get_vendor(db, user, vendor_id, lock=True)
    change = repo.get_bank_change(db, user, vendor_id, change_id, lock=True)
    if change.status != "pending":
        raise AppError(409, "invalid_transition", "Only a pending bank change can be rejected")
    if change.requested_by == user.id:
        raise AppError(409, "self_approval_not_allowed", "Cancel your own request instead of rejecting it")
    change.status = "rejected"
    change.approved_by = user.id
    change.reviewed_at = security.now()
    change.review_note = reason.strip()
    audit.record(
        db, user.id, "vendor.bank_change_rejected", "vendor", vendor_id,
        {"status": "pending"}, {"change_id": str(change.id), "status": "rejected", "reason": change.review_note},
    )
    db.commit()
    return change


def cancel_bank_change(db: Session, user: User, vendor_id: UUID, change_id: UUID) -> None:
    repo.get_vendor(db, user, vendor_id, lock=True)
    change = repo.get_bank_change(db, user, vendor_id, change_id, lock=True)
    if change.status != "pending":
        raise AppError(409, "invalid_transition", "Only a pending bank change can be cancelled")
    if change.requested_by != user.id:
        raise AppError(403, "forbidden", "Only the requester can cancel this bank change")
    audit.record(
        db, user.id, "vendor.bank_change_cancelled", "vendor", vendor_id,
        {"change_id": str(change.id), **_bank_snapshot(change)}, None,
    )
    db.delete(change)
    db.commit()


def update_rating(db: Session, user: User, vendor_id: UUID, rating) -> Vendor:
    vendor = repo.get_vendor(db, user, vendor_id, lock=True)
    old_rating = str(vendor.rating)
    vendor.rating = rating
    audit.record(
        db,
        user.id,
        "vendor.rating_updated",
        "vendor",
        vendor.id,
        {"rating": old_rating},
        {"rating": str(vendor.rating)},
    )
    db.commit()
    return vendor
