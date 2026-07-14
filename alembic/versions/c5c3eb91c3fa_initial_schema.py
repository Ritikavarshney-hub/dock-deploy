"""initial schema: users, deployments, deployment_versions, refresh_tokens

Revision ID: c5c3eb91c3fa
Revises:
Create Date: 2026-07-09

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "c5c3eb91c3fa"
down_revision = None
branch_labels = None
depends_on = None

# create_type=False: the enum types are created explicitly below, once each;
# without this, op.create_table() would try to CREATE TYPE again and fail.
user_role = postgresql.ENUM("owner", "member", name="user_role", create_type=False)
source_type = postgresql.ENUM("github", "dockerfile", name="source_type", create_type=False)
framework = postgresql.ENUM(
    "torch", "tensorflow", "sklearn", "custom", name="framework", create_type=False
)
deployment_status = postgresql.ENUM(
    "pending",
    "building",
    "starting",
    "running",
    "stopping",
    "stopped",
    "failed",
    "removed",
    name="deployment_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    # gen_random_uuid() is built into PG >=13; pgcrypto keeps this working on older servers too.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    user_role.create(bind, checkfirst=True)
    source_type.create(bind, checkfirst=True)
    framework.create(bind, checkfirst=True)
    deployment_status.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("role", user_role, nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "deployments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("repo_url", sa.String(), nullable=True),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("framework", framework, nullable=False),
        sa.Column("container_id", sa.String(), nullable=True),
        sa.Column("image_tag", sa.String(), nullable=False),
        sa.Column("image_digest", sa.String(), nullable=True),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("status", deployment_status, nullable=False, server_default="pending"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_health_check", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_deployments_user_id", "deployments", ["user_id"])

    op.create_table(
        "deployment_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("deployment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deployments.id"), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("image_tag", sa.String(), nullable=False),
        sa.Column("image_digest", sa.String(), nullable=True),
        sa.Column("commit_sha", sa.String(), nullable=True),
        sa.Column("status", deployment_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_deployment_versions_deployment_id", "deployment_versions", ["deployment_id"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])


def downgrade() -> None:
    op.drop_table("refresh_tokens")
    op.drop_table("deployment_versions")
    op.drop_table("deployments")
    op.drop_table("users")

    bind = op.get_bind()
    deployment_status.drop(bind, checkfirst=True)
    framework.drop(bind, checkfirst=True)
    source_type.drop(bind, checkfirst=True)
    user_role.drop(bind, checkfirst=True)
