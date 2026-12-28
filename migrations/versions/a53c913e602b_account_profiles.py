"""Add private profile fields and optional processed avatar images."""
from alembic import op
import sqlalchemy as sa

revision = "a53c913e602b"
down_revision = "c84c2aa74231"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("date_of_birth", sa.Date()))
    op.add_column("users", sa.Column("profile_photo", sa.LargeBinary()))
    op.add_column("users", sa.Column("profile_photo_version", sa.String(32)))
    op.add_column("users", sa.Column("profile_prompt_dismissed", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    for name in ("profile_prompt_dismissed", "profile_photo_version", "profile_photo", "date_of_birth"):
        op.drop_column("users", name)
