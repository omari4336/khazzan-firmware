BEGIN;

-- Running upgrade 0003 -> 0004

ALTER TABLE device_inventory ADD COLUMN owner_user_id INTEGER;

ALTER TABLE device_inventory ADD FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE RESTRICT;

ALTER TABLE device_inventory ALTER COLUMN tank_group_id DROP NOT NULL;

ALTER TABLE device_inventory ADD CONSTRAINT ck_inventory_geometry_or_owner CHECK (tank_group_id IS NOT NULL OR owner_user_id IS NOT NULL);

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

COMMIT;

