"""r3 lockout, settings, and r4-r6 vendor onboarding"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    # R3: lockout fields + login_failures + configurable settings
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "login_failures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_login_failures_user_id"), "login_failures", ["user_id"], unique=False)

    settings_table = op.create_table(
        "settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(op.f("ix_settings_updated_by"), "settings", ["updated_by"], unique=False)
    op.bulk_insert(
        settings_table,
        [
            {"key": "login_max_failures", "value": 5, "description": "Failed logins before lockout"},
            {"key": "login_window_minutes", "value": 15, "description": "Window in minutes for counting failures"},
            {"key": "login_lockout_minutes", "value": 15, "description": "Account lockout duration in minutes"},
            {"key": "mandatory_doc_types", "value": ["tax_certificate"], "description": "Document types required to submit"},
        ],
    )

    # R4-R5: expanded vendor profile
    for col in (
        sa.Column("legal_name", sa.String(length=200), nullable=True),
        sa.Column("business_type", sa.String(length=100), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("website", sa.String(length=200), nullable=True),
        sa.Column("address", sa.String(length=400), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("postal_code", sa.String(length=32), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("tax_country", sa.String(length=100), nullable=True),
        sa.Column("tax_registered_name", sa.String(length=200), nullable=True),
        sa.Column("onboarding_step", sa.String(length=32), server_default="company", nullable=False),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
    ):
        op.add_column("vendors", col)
    op.create_check_constraint(
        "vendor_onboarding_step",
        "vendors",
        "onboarding_step IN ('company', 'contacts', 'tax', 'bank', 'documents')",
    )
    op.create_foreign_key("fk_vendors_reviewed_by", "vendors", "users", ["reviewed_by"], ["id"])
    op.create_index(op.f("ix_vendors_reviewed_by"), "vendors", ["reviewed_by"], unique=False)

    # R4: contacts (at most 1 primary per vendor)
    op.create_table(
        "vendor_contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("role_title", sa.String(length=100), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_vendor_contacts_vendor_id"), "vendor_contacts", ["vendor_id"], unique=False)
    op.create_index(
        "ix_vendor_contacts_one_primary",
        "vendor_contacts",
        ["vendor_id"],
        unique=True,
        postgresql_where=sa.text("is_primary = true"),
    )

    # R6: bank details (at most 1 active AND at most 1 pending per vendor)
    op.create_table(
        "vendor_bank_details",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("bank_name", sa.String(length=150), nullable=False),
        sa.Column("account_holder", sa.String(length=150), nullable=False),
        sa.Column("account_number", sa.String(length=64), nullable=False),
        sa.Column("routing_code", sa.String(length=64), nullable=False),
        sa.Column("swift_code", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'active', 'superseded', 'rejected')", name="vendor_bank_status"),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_vendor_bank_details_vendor_id"), "vendor_bank_details", ["vendor_id"], unique=False)
    op.create_index(op.f("ix_vendor_bank_details_status"), "vendor_bank_details", ["status"], unique=False)
    op.create_index(op.f("ix_vendor_bank_details_requested_by"), "vendor_bank_details", ["requested_by"], unique=False)
    op.create_index(op.f("ix_vendor_bank_details_approved_by"), "vendor_bank_details", ["approved_by"], unique=False)
    op.create_index(
        "ix_vendor_bank_one_active",
        "vendor_bank_details",
        ["vendor_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_vendor_bank_one_pending",
        "vendor_bank_details",
        ["vendor_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # R4: documents
    op.create_table(
        "vendor_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("doc_type", sa.String(length=48), nullable=False),
        sa.Column("is_mandatory", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("document_number", sa.String(length=100), nullable=True),
        sa.Column("filename", sa.String(length=180), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=120), nullable=False),
        sa.Column("issued_at", sa.Date(), nullable=True),
        sa.Column("expires_at", sa.Date(), nullable=True),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "doc_type IN ('tax_certificate', 'business_license', 'bank_letter', 'insurance', 'other')",
            name="vendor_doc_type",
        ),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="vendor_doc_size"),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index(op.f("ix_vendor_documents_vendor_id"), "vendor_documents", ["vendor_id"], unique=False)
    op.create_index(op.f("ix_vendor_documents_doc_type"), "vendor_documents", ["doc_type"], unique=False)
    op.create_index(op.f("ix_vendor_documents_expires_at"), "vendor_documents", ["expires_at"], unique=False)
    op.create_index(op.f("ix_vendor_documents_uploaded_by"), "vendor_documents", ["uploaded_by"], unique=False)

    # R5: status history
    op.create_table(
        "vendor_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_vendor_status_history_vendor_id"), "vendor_status_history", ["vendor_id"], unique=False)
    op.create_index(op.f("ix_vendor_status_history_changed_by"), "vendor_status_history", ["changed_by"], unique=False)
    op.create_index(op.f("ix_vendor_status_history_changed_at"), "vendor_status_history", ["changed_at"], unique=False)


def downgrade():
    op.drop_table("vendor_status_history")
    op.drop_table("vendor_documents")
    op.drop_table("vendor_bank_details")
    op.drop_table("vendor_contacts")
    op.drop_index(op.f("ix_vendors_reviewed_by"), table_name="vendors")
    op.drop_constraint("fk_vendors_reviewed_by", "vendors", type_="foreignkey")
    op.drop_constraint("vendor_onboarding_step", "vendors", type_="check")
    for col in (
        "suspended_at", "reviewed_by", "reviewed_at", "submitted_at", "rejection_reason",
        "onboarding_step", "tax_registered_name", "tax_country", "country", "postal_code",
        "state", "city", "address", "website", "category", "business_type", "legal_name",
    ):
        op.drop_column("vendors", col)
    op.drop_table("settings")
    op.drop_table("login_failures")
    op.drop_column("users", "locked_until")
