-- Synthetic data and operator-approved definitions, separate from every application rule.
-- The examples do not share a calendar, measurement unit, country, table or metric.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
CREATE SCHEMA stores;
CREATE TABLE stores.tickets (
    ticket_no integer PRIMARY KEY, booked_on date NOT NULL, department text NOT NULL,
    country text NOT NULL, gross numeric(14,2) NOT NULL, returned numeric(14,2) NOT NULL,
    internal_note text NOT NULL DEFAULT 'restricted'
);
COMMENT ON TABLE stores.tickets IS 'Retail purchases, returns and refunds, one row per ticket.';
COMMENT ON COLUMN stores.tickets.gross IS 'Total price before returns.';
INSERT INTO stores.tickets(ticket_no,booked_on,department,country,gross,returned) VALUES
    (1,'2025-01-04','Lighting','Canada',95,5),(2,'2025-03-14','Storage','Canada',88,0),
    (3,'2026-01-10','Storage','France',72,10),(4,'2026-02-12','Lighting','Canada',140,0),
    (5,'2026-03-05','Lighting','France',120,30),(6,'2026-03-09','Garden','Spain',63,3),
    (7,'2026-04-16','Storage','Spain',200,20),(8,'2026-05-31','Garden','France',88,0);
CREATE VIEW stores.refunds WITH (security_barrier=true, security_invoker=true) AS
    SELECT booked_on,department,country,returned FROM stores.tickets WHERE returned>0;
COMMENT ON VIEW stores.refunds IS 'Retail ticket returns with a refund.';

CREATE SCHEMA logistics;
CREATE TABLE logistics.depots (
    depot_id integer PRIMARY KEY, hub text NOT NULL UNIQUE, region text NOT NULL
);
INSERT INTO logistics.depots VALUES (11,'Harbor','West'),(22,'Elm','East'),(33,'Grove','West');
COMMENT ON TABLE logistics.depots IS 'Inventory warehouses and the region of each hub.';
CREATE TABLE logistics.movements (
    movement_id integer PRIMARY KEY, depot_id integer NOT NULL REFERENCES logistics.depots,
    posted date NOT NULL, sku text NOT NULL, units integer NOT NULL,
    weight_kg numeric(9,3), condition text, private_code text NOT NULL DEFAULT 'masked',
    in_scope boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE logistics.movements IS 'Inventory movements received by industrial warehouses.';
COMMENT ON COLUMN logistics.movements.posted IS 'Warehouse receipt date.';
COMMENT ON COLUMN logistics.movements.units IS 'Number of items received in a shipment.';
COMMENT ON COLUMN logistics.movements.weight_kg IS 'Measured shipment mass in kilograms.';
CREATE INDEX movement_lookup ON logistics.movements(depot_id,posted);
INSERT INTO logistics.movements(movement_id,depot_id,posted,sku,units,weight_kg,condition) VALUES
    (1,11,'2024-09-30','Cable',13,6.500,'Accepted'),(2,22,'2024-10-20','Panel',9,NULL,'Accepted'),
    (3,11,'2025-01-14','Valve',24,6.000,'Accepted'),(4,33,'2025-02-01','Cable',8,4.000,'Accepted'),
    (5,22,'2025-02-04','Cable',7,3.500,'Rejected'),(6,11,'2025-04-03','Panel',14,42.000,NULL),
    (7,22,'2026-01-28','Valve',31,7.750,'Accepted'),(8,33,'2026-02-04','Panel',12,36.000,'Accepted'),
    (9,22,'2026-02-14','Cable',6,NULL,'Accepted'),(10,11,'2026-03-21','Valve',19,4.750,'Rejected'),
    (11,33,'2026-03-22','Cable',7,3.500,'Accepted'),(12,11,'2026-03-27','Cable',6,3.000,'Accepted');
INSERT INTO logistics.movements(movement_id,depot_id,posted,sku,units,in_scope)
    VALUES (13,22,'2026-03-31','Restricted',90000,false);
ALTER TABLE logistics.movements ENABLE ROW LEVEL SECURITY;
CREATE POLICY authorized_inventory ON logistics.movements FOR SELECT TO k_executor
    USING (in_scope AND EXISTS(SELECT FROM insight.current_scope));

CREATE SCHEMA purchasing;
CREATE TABLE purchasing.vendors (
    vendor_key text PRIMARY KEY, supplier text NOT NULL, market text NOT NULL
);
INSERT INTO purchasing.vendors VALUES ('VX','Juniper','Japan'),('VH','Orbit','Mexico'),('VT','Ion','Japan');
CREATE TABLE purchasing.orders (
    order_number integer PRIMARY KEY, vendor_key text NOT NULL,
    ordered_at timestamptz NOT NULL, money_code text NOT NULL,
    cost numeric(16,2) NOT NULL, lead_days integer, fulfilled boolean NOT NULL
);
COMMENT ON TABLE purchasing.orders IS 'Procurement orders with supplier costs in the original currency.';
COMMENT ON COLUMN purchasing.orders.lead_days IS 'Elapsed delivery time in days, when delivered.';
COMMENT ON TABLE purchasing.vendors IS 'Supplier directory by procurement market.';
INSERT INTO purchasing.orders VALUES
    (10,'VX','2023-11-22T00:30:00Z','JPY',7500,7,true),
    (20,'VH','2024-02-18T12:00:00Z','MXN',500,9,true),
    (30,'VT','2024-02-28T21:00:00Z','JPY',2500,3,true),
    (40,'VH','2024-10-05T09:00:00Z','MXN',820,5,true),
    (50,'VT','2025-07-01T02:00:00Z','JPY',6500,NULL,false),
    (60,'VX','2025-12-31T21:30:00Z','JPY',4800,8,true),
    (70,'VH','2026-01-01T00:12:00Z','MXN',725,NULL,false);
CREATE MATERIALIZED VIEW purchasing.fulfilment AS
    SELECT vendor_key,fulfilled,count(*) AS orders FROM purchasing.orders GROUP BY vendor_key,fulfilled;
COMMENT ON MATERIALIZED VIEW purchasing.fulfilment IS 'Order counts by vendor and completion.';

GRANT USAGE ON SCHEMA stores,logistics,purchasing TO k_executor;
GRANT SELECT(ticket_no,booked_on,department,country,gross,returned) ON stores.tickets TO k_executor;
GRANT SELECT(booked_on,department,country,returned) ON stores.refunds TO k_executor;
GRANT SELECT(depot_id,hub,region) ON logistics.depots TO k_executor;
GRANT SELECT(movement_id,depot_id,posted,sku,units,weight_kg,condition) ON logistics.movements TO k_executor;
GRANT SELECT(vendor_key,supplier,market) ON purchasing.vendors TO k_executor;
GRANT SELECT(order_number,vendor_key,ordered_at,money_code,cost,lead_days,fulfilled) ON purchasing.orders TO k_executor;
GRANT SELECT(vendor_key,fulfilled,orders) ON purchasing.fulfilment TO k_executor;
INSERT INTO insight.domain(namespace,label,classification) VALUES
    ('stores'::regnamespace,'Retail','synthetic'),('logistics'::regnamespace,'Inventory','synthetic'),
    ('purchasing'::regnamespace,'Procurement','synthetic');

INSERT INTO insight.relationship VALUES
    ('purchasing.orders'::regclass,2,'purchasing.vendors'::regclass,1,true),
    ('purchasing.fulfilment'::regclass,1,'purchasing.vendors'::regclass,1,true);

-- Approvals are keyed by PostgreSQL object and attribute number, not ordinals in a prompt.
INSERT INTO insight.field
SELECT r::regclass,a.attnum,
    jsonb_build_object('roles',CASE WHEN kind='date' THEN '["date","group","filter"]'::jsonb
        WHEN kind='dimension' THEN '["group","filter"]'::jsonb ELSE '["filter"]'::jsonb END,
      'aggregates',CASE WHEN kind='add' THEN '["count","count_distinct","sum","avg","min","max","stddev","median"]'::jsonb
        WHEN kind='duration' THEN '["count","count_distinct","avg","min","max","stddev","median"]'::jsonb
        WHEN kind='date' THEN '["count","count_distinct","min","max"]'::jsonb
        ELSE '["count","count_distinct"]'::jsonb END,
      'unit',u)||extras::jsonb
FROM (VALUES
    ('stores.tickets','booked_on','date','','{}'),
    ('stores.tickets','department','dimension','','{"values":["Lighting","Storage","Garden"]}'),
    ('stores.tickets','country','dimension','','{"values":["Canada","France","Spain"]}'),
    ('stores.tickets','gross','add','EUR','{}'),('stores.tickets','returned','add','EUR','{}'),
    ('stores.refunds','booked_on','date','','{}'),
    ('stores.refunds','department','dimension','','{"values":["Lighting","Storage","Garden"]}'),
    ('stores.refunds','country','dimension','','{"values":["Canada","France","Spain"]}'),
    ('stores.refunds','returned','add','EUR','{}'),
    ('logistics.depots','hub','dimension','','{"aliases":["warehouse","site"],"values":["Harbor","Elm","Grove"]}'),
    ('logistics.depots','region','dimension','','{"values":["West","East"]}'),
    ('logistics.movements','posted','date','','{}'),
    ('logistics.movements','sku','dimension','','{"aliases":["part","item"],"values":["Cable","Panel","Valve"]}'),
    ('logistics.movements','units','add','items','{"aliases":["quantity","pieces"]}'),
    ('logistics.movements','weight_kg','add','kg','{"aliases":["mass","weight"]}'),
    ('logistics.movements','condition','dimension','','{"values":["Accepted","Rejected"]}'),
    ('purchasing.vendors','supplier','dimension','','{"values":["Juniper","Orbit","Ion"]}'),
    ('purchasing.vendors','market','dimension','','{"values":["Japan","Mexico"]}'),
    ('purchasing.orders','ordered_at','date','','{}'),
    ('purchasing.orders','money_code','dimension','','{"aliases":["currency"],"values":["JPY","MXN"]}'),
    ('purchasing.orders','cost','add','','{"currency":"money_code"}'),
    ('purchasing.orders','lead_days','duration','days','{"aliases":["delivery","delay"]}'),
    ('purchasing.orders','fulfilled','dimension','','{"values":["true","false"]}'),
    ('purchasing.fulfilment','fulfilled','dimension','','{"values":["true","false"]}'),
    ('purchasing.fulfilment','orders','add','orders','{}')
) AS cfg(r,field,kind,u,extras)
JOIN pg_attribute a ON a.attrelid=r::regclass AND a.attname=field;

INSERT INTO insight.metric VALUES
 ('stores.tickets'::regclass,'retained_sales',2,true,'{
   "description":"Gross purchases less returns, in euros.","aliases":["net sales"],
   "requires":["gross","returned","booked_on"],"grain":"ticket","operation":"sum",
   "field":"gross","subtract":"returned","date":"booked_on","unit":"EUR",
   "dimensions":["department","country","booked_on"],"timezone":"Europe/Paris","calendar":"gregorian"}'),
 ('logistics.movements'::regclass,'accepted_units',1,true,'{
   "description":"Sum of units only for shipments accepted at the warehouse.","aliases":["accepted receipts"],
   "requires":["units","condition","posted"],"grain":"movement","operation":"sum",
   "field":"units","where":{"condition":"Accepted"},"date":"posted","unit":"items",
   "dimensions":["sku","posted","logistics.depots.hub","logistics.depots.region"],
   "timezone":"UTC","calendar":"gregorian"}'),
 ('purchasing.orders'::regclass,'delivery_time',3,true,'{
   "description":"Mean elapsed delivery days on fulfilled orders only.","aliases":["lead time"],
   "requires":["lead_days","fulfilled","ordered_at"],"grain":"order","operation":"avg",
   "field":"lead_days","where":{"fulfilled":"true"},"date":"ordered_at","unit":"days",
   "dimensions":["ordered_at","purchasing.vendors.supplier","purchasing.vendors.market"],
   "timezone":"Asia/Tokyo","calendar":"gregorian"}'),
 ('purchasing.orders'::regclass,'spend',1,true,'{
   "description":"Sum of order cost in each currency. Never convert or combine currencies.",
   "requires":["cost","money_code","ordered_at"],"grain":"order","operation":"sum",
   "field":"cost","currency":"money_code","date":"ordered_at","unit":"",
   "dimensions":["money_code","ordered_at","purchasing.vendors.supplier","purchasing.vendors.market"],
   "timezone":"UTC","calendar":"gregorian"}');
