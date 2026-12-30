-- Optional authorized onboarding after startup. No prompt, alias map or compiler changes.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
CREATE SCHEMA fieldwork;
CREATE TABLE fieldwork.surveys (
    visit_id integer PRIMARY KEY, basin text NOT NULL, surveyed_on date NOT NULL,
    samples integer NOT NULL, minutes_spent integer, station_note text
);
COMMENT ON TABLE fieldwork.surveys IS 'Freshwater habitat surveys and sampling effort by river basin.';
COMMENT ON COLUMN fieldwork.surveys.samples IS 'Number of water samples collected on a field visit.';
INSERT INTO fieldwork.surveys VALUES
    (11,'Aspen','2025-02-02',17,42,NULL),(12,'Reed','2025-02-09',25,49,NULL),
    (13,'Reed','2026-01-06',14,56,NULL),(14,'Aspen','2026-01-11',20,NULL,NULL),
    (15,'Meridian','2026-02-24',9,28,NULL),(16,'Aspen','2026-06-21',7,18,NULL);
GRANT USAGE ON SCHEMA fieldwork TO k_executor;
GRANT SELECT(visit_id,basin,surveyed_on,samples,minutes_spent) ON fieldwork.surveys TO k_executor;
INSERT INTO insight.domain(namespace,label,classification) VALUES
    ('fieldwork'::regnamespace,'Field research','synthetic');
INSERT INTO insight.field VALUES
    ('fieldwork.surveys'::regclass,2,'{"roles":["group","filter"],"values":["Reed","Aspen","Meridian"]}'),
    ('fieldwork.surveys'::regclass,3,'{"roles":["group","date","filter"],"aggregates":["count","min","max"]}'),
    ('fieldwork.surveys'::regclass,4,'{"roles":["filter"],"unit":"samples","aggregates":["count","sum","avg","max","min"]}'),
    ('fieldwork.surveys'::regclass,5,'{"roles":["filter"],"unit":"minutes","aggregates":["count","sum","avg","max","min"]}');
INSERT INTO insight.metric VALUES
    ('fieldwork.surveys'::regclass,'survey_effort',1,true,'{
      "description":"Total minutes recorded across field visits.","grain":"survey visit",
      "requires":["minutes_spent","surveyed_on"],"unit":"minutes","operation":"sum",
      "field":"minutes_spent","date":"surveyed_on","dimensions":["basin","surveyed_on"],
      "timezone":"UTC","calendar":"gregorian"}');
