from alembic import op
import sqlalchemy as sa


revision = "c62a4bf08e21"
down_revision = "a2a61666af06"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("stream_source", sa.Column("slots", sa.Integer(), nullable=True))
    op.create_check_constraint("stream_source_slots_positive", "stream_source", "slots > 0")


def downgrade():
    op.drop_constraint("stream_source_slots_positive", "stream_source", type_="check")
    op.drop_column("stream_source", "slots")
