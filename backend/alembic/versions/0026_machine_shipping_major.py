"""机台发货状态和履历大版本快照；旧发货状态保持待确认。"""
import sqlalchemy as sa
from alembic import op

revision = '0026_machine_shipping_major'
down_revision = '0025_machine_version_history'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table('customer_status') and 'is_shipped' not in {c['name'] for c in inspector.get_columns('customer_status')}:
        op.add_column('customer_status', sa.Column('is_shipped', sa.Boolean(), nullable=True))
    if not inspector.has_table('machine_version_records'):
        from models import MachineVersionRecord
        MachineVersionRecord.__table__.create(bind=bind, checkfirst=True)
    columns = {c['name'] for c in sa.inspect(bind).get_columns('machine_version_records')}
    if 'major_version_no' not in columns:
        op.add_column('machine_version_records', sa.Column('major_version_no', sa.String(128), nullable=False, server_default=''))
    if 'major_version_id' not in columns:
        with op.batch_alter_table('machine_version_records') as batch:
            batch.add_column(sa.Column('major_version_id', sa.Integer(), nullable=True))
            batch.create_foreign_key('fk_machine_record_major', 'major_versions', ['major_version_id'], ['id'], ondelete='SET NULL')
    tables = set(sa.inspect(bind).get_table_names())
    if {'release_versions', 'major_versions'} <= tables:
        bind.execute(sa.text('''UPDATE machine_version_records SET
            major_version_id=(SELECT r.major_version_id FROM release_versions r WHERE r.id=machine_version_records.release_version_id),
            major_version_no=COALESCE((SELECT m.version_no FROM release_versions r JOIN major_versions m ON m.id=r.major_version_id
                WHERE r.id=machine_version_records.release_version_id), '')
            WHERE major_version_no='' AND release_version_id IN (SELECT id FROM release_versions)'''))


def downgrade():
    bind = op.get_bind()
    fk = next(f for f in sa.inspect(bind).get_foreign_keys('machine_version_records') if f['constrained_columns'] == ['major_version_id'])
    with op.batch_alter_table('machine_version_records', naming_convention={'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'}) as batch:
        batch.drop_constraint(fk['name'] or 'fk_machine_version_records_major_version_id_major_versions', type_='foreignkey')
        batch.drop_column('major_version_id')
        batch.drop_column('major_version_no')
    with op.batch_alter_table('customer_status') as batch:
        batch.drop_column('is_shipped')
