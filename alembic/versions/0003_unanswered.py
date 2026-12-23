"""questions the files could not answer

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "unanswered_questions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("asked_on", sa.Date(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("times_asked", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("char_length(question) BETWEEN 1 AND 1000", name="unanswered_question_length"),
    )
    op.execute(
        "CREATE UNIQUE INDEX unanswered_same_question_key ON unanswered_questions "
        r"(asked_on, md5(lower(btrim(regexp_replace(question, '\s+', ' ', 'g')))))"
    )


def downgrade() -> None:
    op.drop_table("unanswered_questions")
