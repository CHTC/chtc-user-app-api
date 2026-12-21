"""Add Webhooks

Revision ID: f3e1a77bacaf
Revises: b2f6d8e4a9c1
Create Date: 2026-12-21 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'f3e1a77bacaf'
down_revision: Union[str, Sequence[str], None] = 'b2f6d8e4a9c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('webhooks',
    sa.Column('id', sa.Integer(), nullable=False),
    # http_request_method_enum already exists, it was created for token_permissions
    sa.Column('method', postgresql.ENUM('GET', 'POST', 'PUT', 'PATCH', 'DELETE', name='http_request_method_enum', create_type=False), nullable=False),
    sa.Column('route', sa.String(length=255), nullable=False),
    sa.Column('url', sa.String(length=2048), nullable=False),
    sa.Column('token', sa.Text(), nullable=True),
    sa.Column('description', sa.String(length=255), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('method', 'route', 'url', name='webhooks_distinct')
    )
    op.create_index(op.f('ix_webhooks_id'), 'webhooks', ['id'], unique=False)
    op.create_index(op.f('ix_webhooks_created_by'), 'webhooks', ['created_by'], unique=False)
    op.create_index('ix_webhooks_method_route', 'webhooks', ['method', 'route'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_webhooks_method_route', table_name='webhooks')
    op.drop_index(op.f('ix_webhooks_created_by'), table_name='webhooks')
    op.drop_index(op.f('ix_webhooks_id'), table_name='webhooks')
    op.drop_table('webhooks')
    # http_request_method_enum is left in place, token_permissions still uses it
