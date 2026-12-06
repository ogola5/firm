"""Procurement: makers, suppliers and contractors; where each piece of equipment came from; replacements.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'companies',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('name', sa.String(), nullable=False, unique=True),
        sa.Column('kinds', sa.String(), nullable=False, server_default=''),
        sa.Column('country', sa.String(), nullable=False, server_default=''),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('active', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    with op.batch_alter_table('equipment') as batch:
        batch.add_column(sa.Column('manufacturer_id', sa.String(), nullable=True))
        batch.add_column(sa.Column('supplier_id', sa.String(), nullable=True))
        batch.add_column(sa.Column('installer_id', sa.String(), nullable=True))
        batch.add_column(sa.Column('installed_on', sa.Date(), nullable=True))
        batch.add_column(sa.Column('warranty_until', sa.Date(), nullable=True))
    op.create_index('ix_equipment_manufacturer_id', 'equipment', ['manufacturer_id'])
    op.create_table(
        'replacements',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('reference', sa.String(), nullable=False, unique=True),
        sa.Column('fault_id', sa.String(), sa.ForeignKey('faults.id'), nullable=True),
        sa.Column('equipment_id', sa.String(), sa.ForeignKey('equipment.id'), nullable=False),
        sa.Column('item', sa.String(), nullable=False),
        sa.Column('part_number', sa.String(), nullable=False, server_default=''),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('whole_unit', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(), nullable=False, server_default='REQUESTED'),
        sa.Column('requested_by_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('approved_by_id', sa.String(), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ordered_by_id', sa.String(), nullable=True),
        sa.Column('ordered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('order_reference', sa.String(), nullable=False, server_default=''),
        sa.Column('vendor_id', sa.String(), nullable=True),
        sa.Column('manufacturer_id', sa.String(), nullable=True),
        sa.Column('promised_on', sa.Date(), nullable=True),
        sa.Column('cost', sa.Float(), nullable=True),
        sa.Column('warranty_months', sa.Integer(), nullable=True),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delivery_condition', sa.String(), nullable=False, server_default=''),
        sa.Column('returns', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('installed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('installed_by_id', sa.String(), nullable=True),
        sa.Column('contractor_id', sa.String(), nullable=True),
        sa.Column('warranty_claim', sa.String(), nullable=False, server_default=''),
        sa.Column('cancelled_reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('history', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    for column in ('fault_id', 'equipment_id', 'status', 'vendor_id', 'manufacturer_id', 'contractor_id'):
        op.create_index(f'ix_replacements_{column}', 'replacements', [column])


def downgrade():
    op.drop_table('replacements')
    op.drop_index('ix_equipment_manufacturer_id', table_name='equipment')
    with op.batch_alter_table('equipment') as batch:
        for column in ('warranty_until', 'installed_on', 'installer_id', 'supplier_id', 'manufacturer_id'):
            batch.drop_column(column)
    op.drop_table('companies')
