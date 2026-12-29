"""r14 po revisions and vendor acknowledgement"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("purchase_orders", sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("purchase_orders", sa.Column("acknowledged_version_no", sa.Integer(), nullable=True))

    op.add_column("po_versions", sa.Column("change_reason", sa.String(length=500), nullable=True))
    op.add_column("po_versions", sa.Column("acknowledged_by", sa.Uuid(), nullable=True))
    op.add_column("po_versions", sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_po_version_ack_by", "po_versions", "users", ["acknowledged_by"], ["id"])
    op.create_index(op.f("ix_po_versions_acknowledged_by"), "po_versions", ["acknowledged_by"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_po_versions_acknowledged_by"), table_name="po_versions")
    op.drop_constraint("fk_po_version_ack_by", "po_versions", type_="foreignkey")
    op.drop_column("po_versions", "acknowledged_at")
    op.drop_column("po_versions", "acknowledged_by")
    op.drop_column("po_versions", "change_reason")
    op.drop_column("purchase_orders", "acknowledged_version_no")
    op.drop_column("purchase_orders", "acknowledged_at")
