"""initial_tables

Revision ID: 001_initial
Revises: 
Create Date: 2024-01-15 10:00:00

Giải thích:
Migration này tạo tất cả bảng ban đầu.
Khi chạy 'alembic upgrade head', file này sẽ được thực thi.
Mỗi migration có:
  - upgrade(): áp dụng thay đổi
  - downgrade(): hoàn tác thay đổi (rollback)
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers - Alembic dùng để track thứ tự migration
revision = '001_initial'
down_revision = None          # None = đây là migration đầu tiên
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Tạo tất cả bảng ban đầu.
    Tương đương với Base.metadata.create_all() nhưng có thể rollback.
    """

    # ── Bảng uids ──────────────────────────────────────────────
    op.create_table(
        'uids',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('uid', sa.String(255), nullable=False),
        sa.Column('platform', sa.String(50), nullable=False),
        sa.Column('type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('username', sa.String(255), nullable=True),
        sa.Column('display_name', sa.String(500), nullable=True),
        sa.Column('is_verified', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('last_checked_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )

    # Indexes
    op.create_index('idx_uid_platform', 'uids', ['uid', 'platform'], unique=True)
    op.create_index('idx_platform', 'uids', ['platform'])
    op.create_index('idx_status', 'uids', ['status'])
    op.create_index('idx_category', 'uids', ['category'])

    # ── Bảng status_logs ───────────────────────────────────────
    op.create_table(
        'status_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('uid_id', sa.Integer(), nullable=False),
        sa.Column('old_status', sa.String(20), nullable=False),
        sa.Column('new_status', sa.String(20), nullable=False),
        sa.Column('old_username', sa.String(255), nullable=True),
        sa.Column('new_username', sa.String(255), nullable=True),
        sa.Column('checked_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['uid_id'], ['uids.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_status_log_uid_id', 'status_logs', ['uid_id'])
    op.create_index('idx_status_log_checked_at', 'status_logs', ['checked_at'])

    # ── Bảng notification_logs ─────────────────────────────────
    op.create_table(
        'notification_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('uid_id', sa.Integer(), nullable=False),
        sa.Column('notification_type', sa.String(50), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('is_sent', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('sent_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['uid_id'], ['uids.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_notif_uid_id', 'notification_logs', ['uid_id'])
    op.create_index('idx_notif_sent_at', 'notification_logs', ['sent_at'])

    # ── Bảng admin_users ───────────────────────────────────────
    op.create_table(
        'admin_users',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('username', sa.String(100), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('last_login', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username'),
    )


def downgrade() -> None:
    """
    Xóa tất cả bảng (rollback migration này).
    Thứ tự xóa ngược lại với thứ tự tạo (vì có foreign key).
    """
    op.drop_table('admin_users')
    op.drop_table('notification_logs')
    op.drop_table('status_logs')
    op.drop_table('uids')
