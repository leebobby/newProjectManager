"""客户问题选择发布版本，保留原大版本字段作为历史数据。"""
import sqlalchemy as sa
from alembic import op

revision = '0024_customer_issue_release'
down_revision = '0023_license_algorithm_multi'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('customer_issues')}
    if 'merge_release_version_id' not in columns:
        with op.batch_alter_table('customer_issues') as batch:
            batch.add_column(sa.Column('merge_release_version_id', sa.Integer(), nullable=True))
            batch.create_foreign_key('fk_customer_issue_merge_release', 'release_versions',
                                     ['merge_release_version_id'], ['id'], ondelete='SET NULL')
            batch.create_index('ix_customer_issues_merge_release_version_id', ['merge_release_version_id'])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    fk = next(f for f in inspector.get_foreign_keys('customer_issues') if f['constrained_columns'] == ['merge_release_version_id'])
    convention = {'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'}
    with op.batch_alter_table('customer_issues', naming_convention=convention) as batch:
        batch.drop_index('ix_customer_issues_merge_release_version_id')
        batch.drop_constraint(fk['name'] or 'fk_customer_issues_merge_release_version_id_release_versions', type_='foreignkey')
        batch.drop_column('merge_release_version_id')
