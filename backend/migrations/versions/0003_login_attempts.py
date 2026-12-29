"""Record failed sign-ins so repeated password guessing can be paused."""
from alembic import op
from sqlalchemy import inspect

from app.main import LoginAttempt

revision = "0003_login_attempts"
down_revision = "0002_inventory_taxonomy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A fresh database already has this table because 0001 creates every current model.
    if not inspect(op.get_bind()).has_table("login_attempts"):
        LoginAttempt.__table__.create(bind=op.get_bind())


def downgrade() -> None:
    op.drop_table("login_attempts")
