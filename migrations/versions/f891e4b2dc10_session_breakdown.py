"""Add activity rows beneath existing session/day records without rewriting them."""
from alembic import op
import sqlalchemy as sa

revision = "f891e4b2dc10"
down_revision = "e03a95a6c119"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("session_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_day_id", sa.Integer(), sa.ForeignKey("event_days.id", ondelete="CASCADE"), nullable=False),
        sa.Column("start_datetime", sa.DateTime(), nullable=False),
        sa.Column("end_datetime", sa.DateTime(), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("location", sa.String(200)),
        sa.Column("notes", sa.Text()))
    op.create_index("ix_session_activities_event_day_id", "session_activities", ["event_day_id"])


def downgrade():
    op.drop_index("ix_session_activities_event_day_id", table_name="session_activities")
    op.drop_table("session_activities")
