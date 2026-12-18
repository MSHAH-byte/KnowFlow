"""Use Groq as the only supported workspace cloud provider."""

from alembic import op
import sqlalchemy as sa


revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE workspace_settings "
            "SET provider = 'Groq' "
            "WHERE lower(trim(provider)) LIKE '%gemini%' "
            "OR lower(trim(provider)) LIKE '%google%'"
        )
    )
    with op.batch_alter_table("workspace_settings") as batch_op:
        batch_op.alter_column(
            "provider",
            existing_type=sa.String(length=64),
            server_default=sa.text("'Groq'"),
        )


def downgrade() -> None:
    # Keep the normalized values and Groq default when rolling back schema revisions.
    pass
