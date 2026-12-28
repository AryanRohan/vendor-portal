"""r13 po approvals and configurable threshold"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("purchase_orders", sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("purchase_orders", sa.Column("issued_by", sa.Uuid(), nullable=True))
    op.add_column("purchase_orders", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("purchase_orders", sa.Column("cancel_reason", sa.String(length=500), nullable=True))
    op.create_foreign_key("fk_po_issued_by", "purchase_orders", "users", ["issued_by"], ["id"])
    op.create_index(op.f("ix_purchase_orders_issued_by"), "purchase_orders", ["issued_by"], unique=False)

    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("po_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("threshold_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("decision IN ('pending', 'approved', 'rejected')", name="approval_decision"),
        sa.CheckConstraint("version_no >= 1", name="approval_version_positive"),
        sa.CheckConstraint("threshold_amount >= 0", name="approval_threshold_non_negative"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["po_id"], ["purchase_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_approvals_po_id"), "approvals", ["po_id"], unique=False)
    op.create_index(op.f("ix_approvals_requested_by"), "approvals", ["requested_by"], unique=False)
    op.create_index(op.f("ix_approvals_decided_by"), "approvals", ["decided_by"], unique=False)
    op.create_index(op.f("ix_approvals_decision"), "approvals", ["decision"], unique=False)
    op.create_index(
        "ix_approvals_one_pending",
        "approvals",
        ["po_id"],
        unique=True,
        postgresql_where=sa.text("decision = 'pending'"),
    )

    op.execute(
        """
        INSERT INTO settings (key, value, description) VALUES
          ('po_approval_threshold', '100000'::jsonb, 'Purchase orders above this amount require finance approval before issuing')
        ON CONFLICT (key) DO NOTHING
        """
    )


def downgrade():
    op.execute("DELETE FROM settings WHERE key = 'po_approval_threshold'")
    op.drop_index("ix_approvals_one_pending", table_name="approvals")
    op.drop_table("approvals")
    op.drop_index(op.f("ix_purchase_orders_issued_by"), table_name="purchase_orders")
    op.drop_constraint("fk_po_issued_by", "purchase_orders", type_="foreignkey")
    op.drop_column("purchase_orders", "cancel_reason")
    op.drop_column("purchase_orders", "cancelled_at")
    op.drop_column("purchase_orders", "issued_by")
    op.drop_column("purchase_orders", "issued_at")
