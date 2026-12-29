from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

RoleCode = Literal["admin", "procurement", "finance", "vendor"]
OnboardingStep = Literal["company", "contacts", "tax", "bank", "documents"]
VendorStatus = Literal["draft", "submitted", "under_review", "approved", "rejected", "suspended"]
DocType = Literal["tax_certificate", "business_license", "bank_letter", "insurance", "other"]
VendorDecisionAction = Literal["start_review", "approve", "reject", "send_back", "suspend", "reinstate"]
RFQStatus = Literal["draft", "open", "cancelled", "awarded"]
POStatus = Literal["draft", "pending_approval", "approved", "issued", "acknowledged", "cancelled"]


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: str
    password: str


class Trimmed(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class RegisterIn(BaseModel):
    company: Text = Field(max_length=200)
    tax_id: Text = Field(max_length=64)
    name: Text = Field(max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=72)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=10, max_length=72)


class TokenOut(BaseModel):
    access_token: str
    expires_in: int


class UserIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=72)
    role: RoleCode
    company: str | None = Field(None, max_length=200)
    tax_id: str | None = Field(None, max_length=64)


class UserPatchIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    is_active: bool | None = None


class UserOut(Out):
    id: UUID
    email: str
    name: str
    role: str
    vendor_id: UUID | None
    is_active: bool
    locked_until: datetime | None
    created_at: datetime


class MeOut(Out):
    id: UUID
    email: str
    name: str
    role: str
    vendor_id: UUID | None
    vendor_code: str | None
    vendor_name: str | None
    vendor_status: str | None
    is_active: bool
    session_id: UUID
    session_created_at: datetime
    session_last_refreshed_at: datetime | None
    access_minutes: int
    refresh_days: int
    created_at: datetime


class SessionOut(Out):
    id: UUID
    user_agent: str | None
    created_at: datetime
    last_refreshed_at: datetime | None
    revoked_at: datetime | None
    revoke_reason: str | None
    token_count: int
    is_current: bool


class SettingPatchIn(BaseModel):
    value: Any


class SettingOut(Out):
    key: str
    value: Any
    description: str
    updated_at: datetime


class VendorIn(Trimmed):
    name: str | None = Field(None, min_length=1, max_length=200)
    legal_name: str | None = Field(None, max_length=200)
    business_type: str | None = Field(None, max_length=100)
    category: str | None = Field(None, max_length=100)
    website: str | None = Field(None, max_length=200)
    address: str | None = Field(None, max_length=400)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
    postal_code: str | None = Field(None, max_length=32)
    country: str | None = Field(None, max_length=100)
    tax_id: str | None = Field(None, min_length=1, max_length=64)
    tax_country: str | None = Field(None, max_length=100)
    tax_registered_name: str | None = Field(None, max_length=200)
    onboarding_step: OnboardingStep | None = None


class VendorOut(Out):
    id: UUID
    vendor_code: str
    name: str
    legal_name: str | None
    business_type: str | None
    category: str | None
    website: str | None
    address: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    country: str | None
    tax_id: str
    tax_country: str | None
    tax_registered_name: str | None
    status: str
    onboarding_step: str
    rating: Decimal
    rejection_reason: str | None
    submitted_at: datetime | None
    reviewed_at: datetime | None
    reviewed_by: UUID | None
    suspended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ContactIn(Trimmed):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(None, max_length=50)
    role_title: str | None = Field(None, max_length=100)
    is_primary: bool = False


class ContactPatchIn(Trimmed):
    name: str | None = Field(None, min_length=1, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=50)
    role_title: str | None = Field(None, max_length=100)
    is_primary: bool | None = None


class ContactOut(Out):
    id: UUID
    vendor_id: UUID
    name: str
    email: str
    phone: str | None
    role_title: str | None
    is_primary: bool
    created_at: datetime
    updated_at: datetime


class BankDetailIn(Trimmed):
    bank_name: str = Field(min_length=1, max_length=150)
    account_holder: str = Field(min_length=1, max_length=150)
    account_number: str = Field(min_length=4, max_length=64)
    routing_code: str = Field(min_length=2, max_length=64)
    swift_code: str | None = Field(None, max_length=32)


class BankDetailOut(Out):
    id: UUID
    vendor_id: UUID
    bank_name: str
    account_holder: str
    account_number: str
    routing_code: str
    swift_code: str | None
    status: str
    requested_by: UUID | None
    requested_by_name: str | None = None
    approved_by: UUID | None
    approved_by_name: str | None = None
    requested_at: datetime
    reviewed_at: datetime | None
    review_note: str | None


class PendingBankChangeOut(BaseModel):
    id: UUID
    vendor_id: UUID
    vendor_code: str
    vendor_name: str
    bank_name: str
    account_holder: str
    account_number: str
    routing_code: str
    swift_code: str | None
    requested_by: UUID | None
    requested_by_name: str | None
    requested_at: datetime
    current_bank_name: str | None
    current_account_number: str | None
    current_routing_code: str | None


class BankDecisionIn(BaseModel):
    note: str | None = Field(None, max_length=500)


class BankRejectIn(Trimmed):
    reason: str = Field(min_length=1, max_length=500)


class DocumentOut(Out):
    id: UUID
    vendor_id: UUID
    doc_type: str
    is_mandatory: bool
    document_number: str | None
    filename: str
    content_type: str
    size_bytes: int
    issued_at: date | None
    expires_at: date | None
    uploaded_by: UUID | None
    uploaded_at: datetime


class VendorStatusHistoryOut(Out):
    id: int
    vendor_id: UUID
    from_status: str | None
    to_status: str
    reason: str | None
    changed_by: UUID | None
    changed_by_name: str | None = None
    changed_at: datetime


class VendorDetailOut(BaseModel):
    vendor: VendorOut
    contacts: list[ContactOut]
    bank_details: list[BankDetailOut]
    documents: list[DocumentOut]
    history: list[VendorStatusHistoryOut]
    missing: dict[str, str]
    mandatory_doc_types: list[str]


class VendorDecisionIn(BaseModel):
    action: VendorDecisionAction
    reason: str | None = Field(None, max_length=500)


class VendorRatingIn(BaseModel):
    rating: Decimal = Field(ge=1, le=5, max_digits=3, decimal_places=2)


class VendorSummaryOut(BaseModel):
    total: int
    by_status: dict[str, int]
    pending_bank_changes: int


class AuditOut(Out):
    id: int
    at: datetime
    user_id: UUID | None
    action: str
    entity: str
    entity_id: UUID
    old_value: dict | None
    new_value: dict | None


class RFQItemIn(BaseModel):
    description: Text = Field(max_length=300)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    unit: Text = Field(max_length=32)


class RFQItemOut(Out):
    id: UUID
    line_order: int
    description: str
    quantity: Decimal
    unit: str


class RFQInvitationOut(BaseModel):
    vendor_id: UUID
    vendor_code: str
    vendor_name: str
    vendor_status: str
    invited_at: datetime


class RFQCreateIn(BaseModel):
    title: Text = Field(max_length=200)
    description: str | None = Field(None, max_length=2000)
    deadline: datetime
    items: list[RFQItemIn] = Field(default_factory=list)
    vendor_ids: list[UUID] = Field(default_factory=list)


class RFQPatchIn(BaseModel):
    title: Text | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=2000)
    deadline: datetime | None = None
    items: list[RFQItemIn] | None = None
    vendor_ids: list[UUID] | None = None


class RFQCancelIn(BaseModel):
    reason: Text = Field(max_length=500)


class RFQOut(Out):
    id: UUID
    rfq_code: str
    title: str
    description: str | None
    deadline: datetime
    status: str
    cancel_reason: str | None
    created_by: UUID | None
    published_at: datetime | None
    cancelled_at: datetime | None
    awarded_quotation_id: UUID | None = None
    awarded_by: UUID | None = None
    awarded_at: datetime | None = None
    award_reason: str | None = None
    score_snapshot: dict | None = None
    created_at: datetime
    updated_at: datetime
    item_count: int = 0
    invited_count: int | None = None
    bids_received: int | None = None
    bids_sealed: bool = True
    my_quotation_submitted: bool | None = None
    purchase_order_id: UUID | None = None
    purchase_order_code: str | None = None


class RFQDetailOut(BaseModel):
    rfq: RFQOut
    items: list[RFQItemOut]
    invitations: list[RFQInvitationOut] | None = None


class RFQSummaryOut(BaseModel):
    total: int
    by_status: dict[str, int]


class QuotationItemIn(BaseModel):
    rfq_item_id: UUID
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class QuotationSubmitIn(BaseModel):
    delivery_days: int = Field(gt=0, le=3650)
    notes: str | None = Field(None, max_length=2000)
    items: list[QuotationItemIn] = Field(min_length=1)


class QuotationItemOut(BaseModel):
    rfq_item_id: UUID
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    line_total: Decimal


class QuotationOut(BaseModel):
    id: UUID
    rfq_id: UUID
    vendor_id: UUID
    vendor_code: str
    vendor_name: str
    revision_no: int
    delivery_days: int
    notes: str | None
    total_amount: Decimal
    submitted_at: datetime
    items: list[QuotationItemOut]


class ComparisonWeightsOut(BaseModel):
    price: int
    delivery: int
    rating: int


class ComparisonEntryOut(BaseModel):
    quotation_id: UUID
    vendor_id: UUID
    vendor_code: str
    vendor_name: str
    revision_no: int
    total_amount: Decimal
    delivery_days: int
    vendor_rating: Decimal
    submitted_at: datetime
    price_score: Decimal
    delivery_score: Decimal
    rating_score: Decimal
    total_score: Decimal
    rank: int
    is_top_score: bool
    is_awarded: bool


class ComparisonItemBidOut(BaseModel):
    quotation_id: UUID
    vendor_id: UUID
    unit_price: Decimal
    line_total: Decimal
    is_lowest: bool


class ComparisonItemRowOut(BaseModel):
    rfq_item_id: UUID
    line_order: int
    description: str
    quantity: Decimal
    unit: str
    bids: list[ComparisonItemBidOut]


class RFQComparisonOut(BaseModel):
    rfq_id: UUID
    rfq_status: str
    weights: ComparisonWeightsOut
    quotations: list[ComparisonEntryOut]
    items: list[ComparisonItemRowOut]
    awarded_quotation_id: UUID | None
    award_reason: str | None
    awarded_at: datetime | None


class RFQAwardIn(BaseModel):
    quotation_id: UUID
    reason: str | None = Field(None, max_length=500)


class POItemOut(Out):
    id: UUID
    rfq_item_id: UUID | None
    line_order: int
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    line_total: Decimal


class POVersionOut(Out):
    id: UUID
    version_no: int
    delivery_days: int
    notes: str | None
    change_reason: str | None = None
    total_amount: Decimal
    created_by: UUID | None
    acknowledged_by: UUID | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime
    items: list[POItemOut] = Field(default_factory=list)


class POOut(BaseModel):
    id: UUID
    po_code: str
    rfq_id: UUID
    rfq_code: str
    rfq_title: str
    quotation_id: UUID
    vendor_id: UUID
    vendor_code: str
    vendor_name: str
    status: str
    current_version_no: int
    total_amount: Decimal
    created_by: UUID | None
    issued_at: datetime | None = None
    issued_by: UUID | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    acknowledged_at: datetime | None = None
    acknowledged_version_no: int | None = None
    created_at: datetime
    updated_at: datetime


class ApprovalOut(BaseModel):
    id: UUID
    po_id: UUID
    version_no: int
    requested_by: UUID | None
    requested_by_name: str | None = None
    decided_by: UUID | None
    decided_by_name: str | None = None
    decision: str
    note: str | None
    threshold_amount: Decimal
    requested_at: datetime
    decided_at: datetime | None


class PODecisionNoteIn(BaseModel):
    note: str | None = Field(None, max_length=500)


class PORejectIn(BaseModel):
    reason: Text = Field(max_length=500)


class POCancelIn(BaseModel):
    reason: Text = Field(max_length=500)


class POReviseItemIn(BaseModel):
    rfq_item_id: UUID | None = None
    description: Text = Field(max_length=300)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    unit: Text = Field(max_length=32)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class POReviseIn(BaseModel):
    delivery_days: int = Field(gt=0, le=3650)
    notes: str | None = Field(None, max_length=2000)
    change_reason: Text = Field(max_length=500)
    items: list[POReviseItemIn] = Field(min_length=1)


class PODetailOut(BaseModel):
    po: POOut
    versions: list[POVersionOut]
    approvals: list[ApprovalOut] | None = None
    requires_approval: bool | None = None
    approval_threshold: Decimal | None = None


class POSummaryOut(BaseModel):
    total: int
    by_status: dict[str, int]
