"""r9 sealed quotations and revisions"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "quotations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rfq_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("current_revision_no", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["rfq_id"], ["rfqs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rfq_id", "vendor_id", name="uq_quotation_rfq_vendor"),
    )
    op.create_index(op.f("ix_quotations_rfq_id"), "quotations", ["rfq_id"], unique=False)
    op.create_index(op.f("ix_quotations_vendor_id"), "quotations", ["vendor_id"], unique=False)

    op.create_table(
        "quotation_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("quotation_id", sa.Uuid(), nullable=False),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("delivery_days", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("delivery_days > 0", name="quotation_delivery_days_positive"),
        sa.CheckConstraint("total_amount >= 0", name="quotation_total_non_negative"),
        sa.ForeignKeyConstraint(["quotation_id"], ["quotations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("quotation_id", "revision_no", name="uq_quotation_revision_no"),
    )
    op.create_index(
        op.f("ix_quotation_revisions_quotation_id"),
        "quotation_revisions",
        ["quotation_id"],
        unique=False,
    )

    op.create_table(
        "quotation_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=False),
        sa.Column("rfq_item_id", sa.Uuid(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.CheckConstraint("unit_price >= 0", name="quotation_unit_price_non_negative"),
        sa.CheckConstraint("line_total >= 0", name="quotation_line_total_non_negative"),
        sa.ForeignKeyConstraint(["revision_id"], ["quotation_revisions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rfq_item_id"], ["rfq_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("revision_id", "rfq_item_id", name="uq_quotation_item_line"),
    )
    op.create_index(
        op.f("ix_quotation_items_revision_id"),
        "quotation_items",
        ["revision_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_quotation_items_rfq_item_id"),
        "quotation_items",
        ["rfq_item_id"],
        unique=False,
    )


def downgrade():
    op.drop_table("quotation_items")
    op.drop_table("quotation_revisions")
    op.drop_table("quotations")
