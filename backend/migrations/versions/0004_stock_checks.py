"""Remember when someone says they still have a food that looked low."""
from alembic import op
from sqlalchemy import inspect

from app.main import StockCheck

revision = "0004_stock_checks"
down_revision = "0003_login_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A fresh database already has this table because 0001 creates every current model.
    if not inspect(op.get_bind()).has_table("stock_checks"):
        StockCheck.__table__.create(bind=op.get_bind())


def downgrade() -> None:
    op.drop_table("stock_checks")
