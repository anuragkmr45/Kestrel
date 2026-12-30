-- Chart series are offsets into a saved, authorized result after the group columns.
-- Three measures may each supply current, prior and percentage-change columns.
ALTER TABLE kestrel.live_cards
    ADD COLUMN measure smallint NOT NULL DEFAULT 0,
    ADD CONSTRAINT live_card_series CHECK (
        measure BETWEEN 0 AND 8 AND (measure=0 OR chart IN ('bar','line','stacked'))
    );
GRANT UPDATE(measure) ON kestrel.live_cards TO k_api;
