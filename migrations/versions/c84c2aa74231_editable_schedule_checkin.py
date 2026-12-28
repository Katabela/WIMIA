"""Add optional schedule block details and direct airline links."""
from alembic import op
import sqlalchemy as sa

revision = "c84c2aa74231"
down_revision = "b7c1d912e001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("event_days", sa.Column("title", sa.String(150)))
    op.add_column("event_days", sa.Column("location", sa.String(200)))
    op.add_column("event_days", sa.Column("notes", sa.Text()))
    op.add_column("flight_info", sa.Column("checkin_url", sa.String(500)))


def downgrade():
    op.drop_column("flight_info", "checkin_url")
    for name in ("notes", "location", "title"):
        op.drop_column("event_days", name)
