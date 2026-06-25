"""nutrition_tables

Revision ID: e5f6a1b2c3d4
Revises: d4e5f6a1b2c3
Create Date: 2026-04-30 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5f6a1b2c3d4"
down_revision: Union[str, None] = "d4e5f6a1b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "nutrition_profiles",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("sex", sa.String(length=8), nullable=False, server_default="male"),
        sa.Column("age", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("height_cm", sa.Integer(), nullable=False, server_default="175"),
        sa.Column("weight_kg", sa.Float(), nullable=False, server_default="75"),
        sa.Column("activity", sa.String(length=16), nullable=False, server_default="moderate"),
        sa.Column("goal", sa.String(length=16), nullable=False, server_default="maintain"),
        sa.Column("target_calories", sa.Integer(), nullable=False, server_default="2200"),
        sa.Column("target_protein_g", sa.Integer(), nullable=False, server_default="140"),
        sa.Column("target_fat_g", sa.Integer(), nullable=False, server_default="70"),
        sa.Column("target_carbs_g", sa.Integer(), nullable=False, server_default="250"),
        sa.Column("target_water_ml", sa.Integer(), nullable=False, server_default="2500"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_nutrition_profiles_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_nutrition_profiles")),
    )

    op.create_table(
        "meal_plans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("meals", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_meal_plans_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_plans")),
    )
    op.create_index(op.f("ix_meal_plans_user_id"), "meal_plans", ["user_id"])

    op.create_table(
        "food_log_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("log_date", sa.Date(), nullable=False),
        sa.Column("meal_name", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("item_name", sa.String(length=128), nullable=False),
        sa.Column("weight_g", sa.Float(), nullable=False, server_default="0"),
        sa.Column("calories", sa.Float(), nullable=False, server_default="0"),
        sa.Column("protein_g", sa.Float(), nullable=False, server_default="0"),
        sa.Column("fat_g", sa.Float(), nullable=False, server_default="0"),
        sa.Column("carbs_g", sa.Float(), nullable=False, server_default="0"),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_food_log_entries_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_food_log_entries")),
    )
    op.create_index(op.f("ix_food_log_entries_user_id"), "food_log_entries", ["user_id"])
    op.create_index(op.f("ix_food_log_entries_log_date"), "food_log_entries", ["log_date"])


def downgrade() -> None:
    op.drop_index(op.f("ix_food_log_entries_log_date"), table_name="food_log_entries")
    op.drop_index(op.f("ix_food_log_entries_user_id"), table_name="food_log_entries")
    op.drop_table("food_log_entries")
    op.drop_index(op.f("ix_meal_plans_user_id"), table_name="meal_plans")
    op.drop_table("meal_plans")
    op.drop_table("nutrition_profiles")
