-- Synthetic Postgres schema dump (pg_dump --schema-only excerpt) for a fictional client, Acme Logistics.
CREATE TABLE customers (
    customer_id   bigserial PRIMARY KEY,
    full_name     text NOT NULL,
    email         text UNIQUE,
    phone         text,
    date_of_birth date,
    created_at    timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE customers IS 'Shippers who hold an account';
CREATE TABLE shipments (
    shipment_id   bigserial PRIMARY KEY,
    customer_id   bigint NOT NULL REFERENCES customers(customer_id),
    status        text NOT NULL CHECK (status IN ('booked','in_transit','delivered','exception')),
    weight_kg     numeric(10,2),
    declared_value_cents bigint,
    delivered_at  timestamptz
);
CREATE TABLE tmp_migration_2024 (id int, payload jsonb);  -- left over from a migration
CREATE INDEX shipments_status_idx ON shipments(status);
