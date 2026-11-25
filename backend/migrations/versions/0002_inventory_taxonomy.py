"""Ensure existing inventories have dietary and subcategory fields."""
from alembic import op
from sqlalchemy import inspect, text

revision = "0002_inventory_taxonomy"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    columns = {item["name"] for item in inspect(connection).get_columns("food_items")}
    if "subcategory" not in columns:
        connection.execute(text("ALTER TABLE food_items ADD COLUMN subcategory VARCHAR(60) NOT NULL DEFAULT 'Other'"))
    if "dietary_type" not in columns:
        connection.execute(text("ALTER TABLE food_items ADD COLUMN dietary_type VARCHAR(20) NOT NULL DEFAULT 'unspecified'"))


def downgrade() -> None:
    # Keep inventory labels intact on downgrade; removing them would discard user data.
    pass
