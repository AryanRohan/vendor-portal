"""r12 purchase orders, versions, and line items"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE SEQUENCE po_code_seq START 1")

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("po_code", sa.String(length=24), nullable=False),
        sa.Column("rfq_id", sa.Uuid(), nullable=False),
        sa.Column("quotation_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="draft", nullable=False),
        sa.Column("current_version_no", sa.Integer(), server_default="1", nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'issued', 'acknowledged', 'cancelled')",
            name="po_status",
        ),
        sa.CheckConstraint("total_amount >= 0", name="po_total_non_negative"),
        sa.CheckConstraint("current_version_no >= 1", name="po_version_positive"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["quotation_id"], ["quotations.id"]),
        sa.ForeignKeyConstraint(["rfq_id"], ["rfqs.id"]),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("po_code"),
        sa.UniqueConstraint("quotation_id", name="uq_po_quotation"),
        sa.UniqueConstraint("rfq_id", name="uq_po_rfq"),
    )
    op.create_index(op.f("ix_purchase_orders_vendor_id"), "purchase_orders", ["vendor_id"], unique=False)
    op.create_index(op.f("ix_purchase_orders_status"), "purchase_orders", ["status"], unique=False)
    op.create_index(op.f("ix_purchase_orders_created_by"), "purchase_orders", ["created_by"], unique=False)

    op.create_table(
        "po_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("po_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("delivery_days", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("delivery_days > 0", name="po_version_delivery_positive"),
        sa.CheckConstraint("total_amount >= 0", name="po_version_total_non_negative"),
        sa.CheckConstraint("version_no >= 1", name="po_version_no_positive"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["po_id"], ["purchase_orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("po_id", "version_no", name="uq_po_version_no"),
    )
    op.create_index(op.f("ix_po_versions_po_id"), "po_versions", ["po_id"], unique=False)
    op.create_index(op.f("ix_po_versions_created_by"), "po_versions", ["created_by"], unique=False)

    op.create_table(
        "po_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("rfq_item_id", sa.Uuid(), nullable=True),
        sa.Column("line_order", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="po_item_quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="po_item_unit_price_non_negative"),
        sa.CheckConstraint("line_total >= 0", name="po_item_line_total_non_negative"),
        sa.ForeignKeyConstraint(["rfq_item_id"], ["rfq_items.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["po_versions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_po_items_version_id"), "po_items", ["version_id"], unique=False)
    op.create_index(op.f("ix_po_items_rfq_item_id"), "po_items", ["rfq_item_id"], unique=False)


def downgrade():
    op.drop_table("po_items")
    op.drop_table("po_versions")
    op.drop_table("purchase_orders")
    op.execute("DROP SEQUENCE IF EXISTS po_code_seq")
