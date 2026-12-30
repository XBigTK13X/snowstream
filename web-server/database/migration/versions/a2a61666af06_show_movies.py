from alembic import op
import sqlalchemy as sa


revision = "a2a61666af06"
down_revision = "4e708c5580c3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("movie", sa.Column("show_id", sa.Integer()))
    op.add_column("movie", sa.Column("after_season", sa.Integer()))
    op.add_column("movie", sa.Column("after_episode", sa.Integer()))
    op.create_foreign_key(
        "fk_movie_show", "movie", "show", ["show_id"], ["id"], ondelete="CASCADE"
    )
    op.create_unique_constraint("uq_movie_show_title_year", "movie", ["show_id", "name", "release_year"])


def downgrade():
    op.drop_constraint("uq_movie_show_title_year", "movie", type_="unique")
    op.drop_constraint("fk_movie_show", "movie", type_="foreignkey")
    op.drop_column("movie", "after_episode")
    op.drop_column("movie", "after_season")
    op.drop_column("movie", "show_id")
