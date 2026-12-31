"""allow one pending user form per user

Revision ID: a7e3c9d5b1f8
Revises: b2f6d8e4a9c1
Create Date: 2026-12-31 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7e3c9d5b1f8'
down_revision: Union[str, Sequence[str], None] = 'b2f6d8e4a9c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The index cannot be built while a user has several pending forms, so keep the newest
    # and deny the rest. A denied form can still be approved.
    op.execute("""
        UPDATE forms SET status = 'DENIED', updated_at = now()
        WHERE status = 'PENDING' AND form_type = 'USER' AND EXISTS (
            SELECT 1 FROM forms newer
            WHERE newer.created_by = forms.created_by
              AND newer.status = 'PENDING' AND newer.form_type = 'USER'
              AND newer.id > forms.id
        )
    """)
    op.create_index(
        'uq_forms_one_pending_user_form', 'forms', ['created_by'], unique=True,
        postgresql_where=sa.text("status = 'PENDING' AND form_type = 'USER'"),
    )


def downgrade() -> None:
    op.drop_index('uq_forms_one_pending_user_form', table_name='forms')
