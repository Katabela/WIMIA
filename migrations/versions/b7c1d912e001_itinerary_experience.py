"""Add publishing, activation, travel fields, packing and notification delivery."""
from alembic import op
import sqlalchemy as sa

revision = "b7c1d912e001"
down_revision = "9c2f0b5141a7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("invite_pending", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("events", sa.Column("status", sa.String(20), nullable=False, server_default="published"))
    op.add_column("events", sa.Column("timezone", sa.String(80), nullable=False, server_default="America/New_York"))
    op.add_column("events", sa.Column("packing_list", sa.Text()))
    op.add_column("events", sa.Column("emergency_contact", sa.String(255)))
    for name, length in (("departure_airport", 100), ("arrival_airport", 100), ("flight_number", 60)):
        op.add_column("flight_info", sa.Column(name, sa.String(length)))
    op.add_column("flight_info", sa.Column("travel_notes", sa.Text()))
    op.create_table("notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("dedupe_key", sa.String(160), nullable=False, unique=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("claimed_at", sa.DateTime()),
        sa.Column("sent_at", sa.DateTime()))
    op.create_index("ix_notifications_due", "notifications", ["state", "available_at"])
    op.create_table("packing_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item", sa.String(180), nullable=False),
        sa.UniqueConstraint("user_id", "event_id", "item", name="uq_packing_item"))


def downgrade():
    op.drop_table("packing_checks")
    op.drop_index("ix_notifications_due", table_name="notifications")
    op.drop_table("notifications")
    for name in ("travel_notes", "flight_number", "arrival_airport", "departure_airport"):
        op.drop_column("flight_info", name)
    for name in ("emergency_contact", "packing_list", "timezone", "status"):
        op.drop_column("events", name)
    op.drop_column("users", "invite_pending")
