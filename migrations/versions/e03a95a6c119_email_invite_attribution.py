"""Attribute new standalone coach invitations to the coordinator who requested them."""
from alembic import op
import sqlalchemy as sa

revision = "e03a95a6c119"
down_revision = "a53c913e602b"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("requested_by_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_notification_requester", "users", ["requested_by_id"], ["id"], ondelete="SET NULL")


def downgrade():
    with op.batch_alter_table("notifications") as batch:
        batch.drop_constraint("fk_notification_requester", type_="foreignkey")
        batch.drop_column("requested_by_id")
