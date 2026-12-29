from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

VENDOR_STATUSES = ("draft", "submitted", "under_review", "approved", "rejected", "suspended")
ONBOARDING_STEPS = ("company", "contacts", "tax", "bank", "documents")
BANK_STATUSES = ("pending", "active", "superseded", "rejected")
DOC_TYPES = ("tax_certificate", "business_license", "bank_letter", "insurance", "other")
RFQ_STATUSES = ("draft", "open", "cancelled", "awarded")
PO_STATUSES = ("draft", "pending_approval", "approved", "issued", "acknowledged", "cancelled")
APPROVAL_DECISIONS = ("pending", "approved", "rejected")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Role(Base):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    label: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(200))


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | list | int | str | bool] = mapped_column(JSONB)
    description: Mapped[str] = mapped_column(String(200))
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Vendor(Base):
    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint(_in("status", VENDOR_STATUSES), name="vendor_status"),
        CheckConstraint(_in("onboarding_step", ONBOARDING_STEPS), name="vendor_onboarding_step"),
        CheckConstraint("rating >= 1.00 AND rating <= 5.00", name="vendor_rating_range"),
        Index("ix_vendors_tax_id_upper", text("upper(tax_id)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    vendor_code: Mapped[str] = mapped_column(String(24), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    legal_name: Mapped[str | None] = mapped_column(String(200))
    business_type: Mapped[str | None] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(100))
    website: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(400))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(32))
    country: Mapped[str | None] = mapped_column(String(100))
    tax_id: Mapped[str] = mapped_column(String(64), unique=True)
    tax_country: Mapped[str | None] = mapped_column(String(100))
    tax_registered_name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), default="draft", server_default="draft", index=True)
    onboarding_step: Mapped[str] = mapped_column(String(32), default="company", server_default="company")
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("3.00"), server_default="3.00")
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    submitted_at: Mapped[datetime | None]
    reviewed_at: Mapped[datetime | None]
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    suspended_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class VendorContact(Base):
    __tablename__ = "vendor_contacts"
    __table_args__ = (
        Index(
            "ix_vendor_contacts_one_primary",
            "vendor_id",
            unique=True,
            postgresql_where=text("is_primary = true"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(50))
    role_title: Mapped[str | None] = mapped_column(String(100))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class VendorBankDetail(Base):
    __tablename__ = "vendor_bank_details"
    __table_args__ = (
        CheckConstraint(_in("status", BANK_STATUSES), name="vendor_bank_status"),
        Index(
            "ix_vendor_bank_one_active",
            "vendor_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_vendor_bank_one_pending",
            "vendor_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    bank_name: Mapped[str] = mapped_column(String(150))
    account_holder: Mapped[str] = mapped_column(String(150))
    account_number: Mapped[str] = mapped_column(String(64))
    routing_code: Mapped[str] = mapped_column(String(64))
    swift_code: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    requested_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    requested_at: Mapped[datetime] = mapped_column(server_default=func.now())
    reviewed_at: Mapped[datetime | None]
    review_note: Mapped[str | None] = mapped_column(String(500))


class VendorDocument(Base):
    __tablename__ = "vendor_documents"
    __table_args__ = (
        CheckConstraint(_in("doc_type", DOC_TYPES), name="vendor_doc_type"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="vendor_doc_size"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(48), index=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    document_number: Mapped[str | None] = mapped_column(String(100))
    filename: Mapped[str] = mapped_column(String(180))
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(120), unique=True)
    issued_at: Mapped[date | None] = mapped_column(Date)
    expires_at: Mapped[date | None] = mapped_column(Date, index=True)
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VendorStatusHistory(Base):
    __tablename__ = "vendor_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(500))
    changed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    changed_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("(role = 'vendor') = (vendor_id IS NOT NULL)", name="user_vendor_link"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(ForeignKey("roles.code"), index=True)
    vendor_id: Mapped[UUID | None] = mapped_column(ForeignKey("vendors.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    locked_until: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class LoginFailure(Base):
    __tablename__ = "login_failures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    at: Mapped[datetime]


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_refreshed_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    revoke_reason: Mapped[str | None] = mapped_column(String(64))


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("auth_sessions.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[UUID] = mapped_column(index=True)
    old_value: Mapped[dict | None] = mapped_column(JSONB)
    new_value: Mapped[dict | None] = mapped_column(JSONB)


class RFQ(Base):
    __tablename__ = "rfqs"
    __table_args__ = (CheckConstraint(_in("status", RFQ_STATUSES), name="rfq_status"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rfq_code: Mapped[str] = mapped_column(String(24), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    deadline: Mapped[datetime] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(24), default="draft", server_default="draft", index=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    published_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    awarded_quotation_id: Mapped[UUID | None] = mapped_column(ForeignKey("quotations.id"), unique=True)
    awarded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    awarded_at: Mapped[datetime | None]
    award_reason: Mapped[str | None] = mapped_column(String(500))
    score_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RFQItem(Base):
    __tablename__ = "rfq_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="rfq_item_quantity_positive"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rfq_id: Mapped[UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    line_order: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit: Mapped[str] = mapped_column(String(32))


class RFQInvitation(Base):
    __tablename__ = "rfq_invitations"
    __table_args__ = (UniqueConstraint("rfq_id", "vendor_id", name="uq_rfq_invitation_vendor"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rfq_id: Mapped[UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    invited_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    invited_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Quotation(Base):
    __tablename__ = "quotations"
    __table_args__ = (UniqueConstraint("rfq_id", "vendor_id", name="uq_quotation_rfq_vendor"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rfq_id: Mapped[UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    current_revision_no: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class QuotationRevision(Base):
    __tablename__ = "quotation_revisions"
    __table_args__ = (
        UniqueConstraint("quotation_id", "revision_no", name="uq_quotation_revision_no"),
        CheckConstraint("delivery_days > 0", name="quotation_delivery_days_positive"),
        CheckConstraint("total_amount >= 0", name="quotation_total_non_negative"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    quotation_id: Mapped[UUID] = mapped_column(ForeignKey("quotations.id", ondelete="CASCADE"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    delivery_days: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    submitted_at: Mapped[datetime] = mapped_column(server_default=func.now())


class QuotationItem(Base):
    __tablename__ = "quotation_items"
    __table_args__ = (
        UniqueConstraint("revision_id", "rfq_item_id", name="uq_quotation_item_line"),
        CheckConstraint("unit_price >= 0", name="quotation_unit_price_non_negative"),
        CheckConstraint("line_total >= 0", name="quotation_line_total_non_negative"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    revision_id: Mapped[UUID] = mapped_column(ForeignKey("quotation_revisions.id", ondelete="CASCADE"), index=True)
    rfq_item_id: Mapped[UUID] = mapped_column(ForeignKey("rfq_items.id", ondelete="CASCADE"), index=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(_in("status", PO_STATUSES), name="po_status"),
        CheckConstraint("total_amount >= 0", name="po_total_non_negative"),
        CheckConstraint("current_version_no >= 1", name="po_version_positive"),
        UniqueConstraint("quotation_id", name="uq_po_quotation"),
        UniqueConstraint("rfq_id", name="uq_po_rfq"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    po_code: Mapped[str] = mapped_column(String(24), unique=True)
    rfq_id: Mapped[UUID] = mapped_column(ForeignKey("rfqs.id"))
    quotation_id: Mapped[UUID] = mapped_column(ForeignKey("quotations.id"))
    vendor_id: Mapped[UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="draft", server_default="draft", index=True)
    current_version_no: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    issued_at: Mapped[datetime | None]
    issued_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    acknowledged_at: Mapped[datetime | None]
    acknowledged_version_no: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class POVersion(Base):
    __tablename__ = "po_versions"
    __table_args__ = (
        UniqueConstraint("po_id", "version_no", name="uq_po_version_no"),
        CheckConstraint("delivery_days > 0", name="po_version_delivery_positive"),
        CheckConstraint("total_amount >= 0", name="po_version_total_non_negative"),
        CheckConstraint("version_no >= 1", name="po_version_no_positive"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    po_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    delivery_days: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    change_reason: Mapped[str | None] = mapped_column(String(500))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    acknowledged_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    acknowledged_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class POItem(Base):
    __tablename__ = "po_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="po_item_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="po_item_unit_price_non_negative"),
        CheckConstraint("line_total >= 0", name="po_item_line_total_non_negative"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("po_versions.id", ondelete="CASCADE"), index=True)
    rfq_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("rfq_items.id"), index=True)
    line_order: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit: Mapped[str] = mapped_column(String(32))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(_in("decision", APPROVAL_DECISIONS), name="approval_decision"),
        CheckConstraint("version_no >= 1", name="approval_version_positive"),
        CheckConstraint("threshold_amount >= 0", name="approval_threshold_non_negative"),
        Index(
            "ix_approvals_one_pending",
            "po_id",
            unique=True,
            postgresql_where=text("decision = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    po_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    decision: Mapped[str] = mapped_column(String(24), default="pending", server_default="pending", index=True)
    note: Mapped[str | None] = mapped_column(String(500))
    threshold_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    requested_at: Mapped[datetime] = mapped_column(server_default=func.now())
    decided_at: Mapped[datetime | None]
