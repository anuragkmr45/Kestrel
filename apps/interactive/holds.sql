-- A terminal analytical hold can carry one finite, non-sensitive decision
-- code. Old rows have no attribution. Never infer one from their message.
ALTER TABLE kestrel.live_requests
    ADD COLUMN hold_code text,
    ADD CONSTRAINT hold_compatible CHECK (hold_code IS NULL OR (
        finished_at IS NOT NULL AND dispatched AND accounted AND NOT cancel_requested
        AND NOT model_rejected AND message IS NOT NULL AND result IS NULL AND (
            (phase='unsupported' AND hold_code IN ('unavailable','model_unsupported')) OR
            (phase='clarify' AND hold_code IN (
                'model_clarify','metric','metric_subject','metric_ambiguous',
                'metric_operator','metric_certified','metric_missing','metric_extra',
                'operand_missing','operand_conflict','edit_measure','interrupted',
                'filter','filter_missing','filter_extra','grouping','grouping_missing',
                'grouping_extra','date','units','scope','path','calculation','ambiguous'
            ))
        )
    ));
GRANT UPDATE(hold_code) ON kestrel.live_requests TO k_worker;
