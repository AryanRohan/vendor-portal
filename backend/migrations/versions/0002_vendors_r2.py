"""r2 vendors and vendor isolation link"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE SEQUENCE vendor_code_seq START 1")

    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_code", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("tax_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="draft", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'submitted', 'under_review', 'approved', 'rejected', 'suspended')",
            name="vendor_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("vendor_code"),
        sa.UniqueConstraint("tax_id"),
    )
    op.create_index(op.f("ix_vendors_status"), "vendors", ["status"], unique=False)

    op.add_column("users", sa.Column("vendor_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_users_vendor_id"), "users", ["vendor_id"], unique=False)
    op.create_foreign_key("fk_users_vendor_id", "users", "vendors", ["vendor_id"], ["id"])
    op.create_check_constraint(
        "user_vendor_link",
        "users",
        "(role = 'vendor') = (vendor_id IS NOT NULL)",
    )


def downgrade():
    op.drop_constraint("user_vendor_link", "users", type_="check")
    op.drop_constraint("fk_users_vendor_id", "users", type_="foreignkey")
    op.drop_index(op.f("ix_users_vendor_id"), table_name="users")
    op.drop_column("users", "vendor_id")
    op.drop_index(op.f("ix_vendors_status"), table_name="vendors")
    op.drop_table("vendors")
    op.execute("DROP SEQUENCE vendor_code_seq")
