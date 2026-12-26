"""r11 vendor rating, scoring weights, and rfq award"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "vendors",
        sa.Column("rating", sa.Numeric(precision=3, scale=2), server_default="3.00", nullable=False),
    )
    op.create_check_constraint("vendor_rating_range", "vendors", "rating >= 1.00 AND rating <= 5.00")

    op.drop_constraint("rfq_status", "rfqs", type_="check")
    op.create_check_constraint(
        "rfq_status", "rfqs", "status IN ('draft', 'open', 'cancelled', 'awarded')"
    )
    op.add_column("rfqs", sa.Column("awarded_quotation_id", sa.Uuid(), nullable=True))
    op.add_column("rfqs", sa.Column("awarded_by", sa.Uuid(), nullable=True))
    op.add_column("rfqs", sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rfqs", sa.Column("award_reason", sa.String(length=500), nullable=True))
    op.add_column("rfqs", sa.Column("score_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_unique_constraint("uq_rfqs_awarded_quotation", "rfqs", ["awarded_quotation_id"])
    op.create_foreign_key(
        "fk_rfqs_awarded_quotation", "rfqs", "quotations", ["awarded_quotation_id"], ["id"]
    )
    op.create_foreign_key("fk_rfqs_awarded_by", "rfqs", "users", ["awarded_by"], ["id"])
    op.create_index(op.f("ix_rfqs_awarded_by"), "rfqs", ["awarded_by"], unique=False)

    op.execute(
        """
        INSERT INTO settings (key, value, description) VALUES
          ('rfq_weight_price', '60'::jsonb, 'Percentage weight for bid price in RFQ scoring (must sum to 100 with delivery and rating)'),
          ('rfq_weight_delivery', '25'::jsonb, 'Percentage weight for delivery time in RFQ scoring (must sum to 100 with price and rating)'),
          ('rfq_weight_rating', '15'::jsonb, 'Percentage weight for vendor rating in RFQ scoring (must sum to 100 with price and delivery)')
        ON CONFLICT (key) DO NOTHING
        """
    )


def downgrade():
    op.execute(
        "DELETE FROM settings WHERE key IN ('rfq_weight_price', 'rfq_weight_delivery', 'rfq_weight_rating')"
    )
    op.drop_index(op.f("ix_rfqs_awarded_by"), table_name="rfqs")
    op.drop_constraint("fk_rfqs_awarded_by", "rfqs", type_="foreignkey")
    op.drop_constraint("fk_rfqs_awarded_quotation", "rfqs", type_="foreignkey")
    op.drop_constraint("uq_rfqs_awarded_quotation", "rfqs", type_="unique")
    op.drop_column("rfqs", "score_snapshot")
    op.drop_column("rfqs", "award_reason")
    op.drop_column("rfqs", "awarded_at")
    op.drop_column("rfqs", "awarded_by")
    op.drop_column("rfqs", "awarded_quotation_id")
    op.drop_constraint("rfq_status", "rfqs", type_="check")
    op.create_check_constraint("rfq_status", "rfqs", "status IN ('draft', 'open', 'cancelled')")
    op.drop_constraint("vendor_rating_range", "vendors", type_="check")
    op.drop_column("vendors", "rating")
