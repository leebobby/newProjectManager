"""机台版本履历、升级计划及在网口径；不推断旧机台升级日期。"""
import sqlalchemy as sa
from alembic import op

revision = '0025_machine_version_history'
down_revision = '0024_customer_issue_release'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if sa.inspect(bind).has_table('customer_status'):
        columns = {c['name'] for c in sa.inspect(bind).get_columns('customer_status')}
        if 'network_status' not in columns:
            op.add_column('customer_status', sa.Column('network_status', sa.String(16), nullable=False, server_default='待确认'))
        if 'field_release_version_id' not in columns:
            with op.batch_alter_table('customer_status') as batch:
                batch.add_column(sa.Column('field_release_version_id', sa.Integer(), nullable=True))
                batch.create_foreign_key('fk_customer_status_field_release', 'release_versions', ['field_release_version_id'], ['id'], ondelete='SET NULL')
                batch.create_index('ix_customer_status_field_release_version_id', ['field_release_version_id'])
    from models import MachineVersionRecord
    MachineVersionRecord.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    op.drop_table('machine_version_records')
    with op.batch_alter_table('customer_status', naming_convention={'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'}) as batch:
        fk = next(f for f in sa.inspect(op.get_bind()).get_foreign_keys('customer_status') if f['constrained_columns'] == ['field_release_version_id'])
        batch.drop_constraint(fk['name'] or 'fk_customer_status_field_release_version_id_release_versions', type_='foreignkey')
        batch.drop_index('ix_customer_status_field_release_version_id')
        batch.drop_column('field_release_version_id')
        batch.drop_column('network_status')
