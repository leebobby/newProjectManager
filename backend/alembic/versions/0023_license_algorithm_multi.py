"""高阶算法由单选迁为多选；历史文件快照原样保留。"""
import json

import sqlalchemy as sa
from alembic import op

revision = '0023_license_algorithm_multi'
down_revision = '0022_customer_license'
branch_labels = None
depends_on = None


def upgrade():
    from license_algorithms import algorithm_values
    bind = op.get_bind()
    columns = {c['name']: c for c in sa.inspect(bind).get_columns('machine_licenses')}
    if not isinstance(columns['algorithm']['type'], sa.Text):
        with op.batch_alter_table('machine_licenses') as batch:
            batch.alter_column('algorithm', type_=sa.Text(), existing_type=columns['algorithm']['type'])
    rows = bind.execute(sa.text('SELECT id, algorithm FROM machine_licenses')).all()
    for lid, value in rows:
        encoded = json.dumps(algorithm_values(value), ensure_ascii=False)
        if value != encoded:
            bind.execute(sa.text('UPDATE machine_licenses SET algorithm=:value WHERE id=:id'),
                         {'id': lid, 'value': encoded})


def downgrade():
    # 旧版单选无法无损承载多个值，回退前必须先在页面减为单选。
    from license_algorithms import algorithm_values
    bind = op.get_bind()
    rows = [(lid, algorithm_values(value)) for lid, value in
            bind.execute(sa.text('SELECT id, algorithm FROM machine_licenses')).all()]
    if any(len(values) > 1 for _, values in rows):
        raise RuntimeError('存在多选高阶算法，请先减为单选再回退')
    for lid, values in rows:
        bind.execute(sa.text('UPDATE machine_licenses SET algorithm=:value WHERE id=:id'),
                     {'id': lid, 'value': values[0] if values else ''})
    with op.batch_alter_table('machine_licenses') as batch:
        batch.alter_column('algorithm', type_=sa.String(128), existing_type=sa.Text())
