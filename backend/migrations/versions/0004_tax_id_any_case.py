"""tax ID unique regardless of capitals"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_vendors_tax_id_upper", "vendors", [sa.text("upper(tax_id)")], unique=True)


def downgrade():
    op.drop_index("ix_vendors_tax_id_upper", table_name="vendors")
