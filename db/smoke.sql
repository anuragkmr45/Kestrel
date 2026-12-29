-- Apply after 001_core.sql and 002_recovery.sql. Use the migration owner on a disposable test database.
-- Every inserted row is rolled back. Any missing expected exception fails the test.
BEGIN;
SET LOCAL search_path = kestrel, pg_catalog;
DO $test$
DECLARE
    tenant uuid := gen_random_uuid();
    actor uuid := gen_random_uuid();
    thread uuid := gen_random_uuid();
    branch uuid := gen_random_uuid();
    fork uuid := gen_random_uuid();
    first_turn uuid := gen_random_uuid();
    next_turn uuid := gen_random_uuid();
    lease uuid := gen_random_uuid();
    state_one uuid := gen_random_uuid();
    state_two uuid := gen_random_uuid();
    action_id uuid := gen_random_uuid();
    result uuid := gen_random_uuid();
    idem uuid := gen_random_uuid();
    question_id uuid := gen_random_uuid();
    release uuid := gen_random_uuid();
    sibling_thread uuid := gen_random_uuid();
    sibling_branch uuid := gen_random_uuid();
    draft uuid := gen_random_uuid();
    dashboard_op uuid := gen_random_uuid();
    dashboard_turn uuid := gen_random_uuid();
    ver bigint;
    budget_ms bigint;
    claimed_at timestamptz;
    restored_deadline timestamptz;
    won uuid;
BEGIN
    PERFORM set_config('kestrel.tenant_id', tenant::text, true);
    INSERT INTO principals(tenant_id,principal_id,issuer,subject) VALUES (tenant,actor,'local','synthetic');
    INSERT INTO threads(tenant_id,thread_id,owner_id,title) VALUES (tenant,thread,actor,'Sales');
    INSERT INTO branches(tenant_id,branch_id,thread_id,is_root) VALUES (tenant,branch,thread,true);
    INSERT INTO catalogue_releases(tenant_id,catalogue_id,domain,source_revision,status)
        VALUES (tenant,release,'sales','v1','active');
    INSERT INTO catalogue_items(tenant_id,catalogue_id,item_id,kind,item_key,revision,description,definition,access_key)
        VALUES (tenant,release,gen_random_uuid(),'metric','net_revenue',5,'Net revenue','{}','sales');
    IF NOT EXISTS (SELECT 1 FROM catalogue_items WHERE tenant_id=tenant AND catalogue_id=release
                     AND terms @@ plainto_tsquery('simple','revenue')) THEN
        RAISE EXCEPTION 'Expected lexical lookup'; END IF;
    BEGIN
        INSERT INTO catalogue_releases(tenant_id,catalogue_id,domain,source_revision,status)
            VALUES (tenant,gen_random_uuid(),'sales','v2','active');
        RAISE EXCEPTION 'Two catalogue releases cannot be active for one domain';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO threads(tenant_id,thread_id,owner_id,title) VALUES (gen_random_uuid(),gen_random_uuid(),actor,'Foreign');
        RAISE EXCEPTION 'A principal cannot cross tenant boundaries';
    EXCEPTION WHEN foreign_key_violation OR insufficient_privilege THEN NULL;
    END;

    INSERT INTO idempotency(tenant_id,principal_id,action,request_key,request_digest,receipt,http_status)
        VALUES (tenant,actor,'createTurn',idem,'original',jsonb_build_object('turn_id',first_turn),202);
    BEGIN
        INSERT INTO idempotency(tenant_id,principal_id,action,request_key,request_digest,receipt,http_status)
            VALUES (tenant,actor,'createTurn',idem,'changed','{}',202);
        RAISE EXCEPTION 'A duplicate key must conflict';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id)
        VALUES (tenant,first_turn,thread,branch,0,'Revenue?',gen_random_uuid());
    PERFORM append_event(tenant,first_turn);
    BEGIN
        INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id)
            VALUES (tenant,next_turn,thread,branch,0,'Same branch?',gen_random_uuid());
        RAISE EXCEPTION 'A branch admits one open turn';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        UPDATE turns SET checkpoint=jsonb_build_object('schema_version',1,'plan_ref',repeat('₹',24000))
        WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Oversize UTF8 checkpoint accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE turns SET checkpoint='{"schema_version":1,"rows":[["123"]]}' WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Raw rows in checkpoint';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE turns SET checkpoint='{"schema_version":1,"attempts":{"transport":7}}' WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Excess attempt budget';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    UPDATE turns SET checkpoint='{"schema_version":1,"next_node":"resolve","attempts":{"transport":0}}'
        WHERE turn_id=first_turn;
    -- 60 seconds of active work, 20 seconds already consumed before pausing.
    UPDATE turns SET status='running', lease_token=lease, lease_until=now()+interval '1 minute',
                     deadline_at=clock_timestamp()+interval '60 seconds' - interval '20 seconds',
                     attempt=1, stage='resolve' WHERE tenant_id=tenant AND turn_id=first_turn;
    -- Backdate the question to simulate a 90-second user wait without sleeping.
    INSERT INTO clarifications(tenant_id,clarification_id,turn_id,question,proposal,created_at,expires_at)
        VALUES (tenant,question_id,first_turn,'Gross or net?', '{}', now()-interval '90 seconds',
                now()-interval '90 seconds'+interval '5 minutes');
    UPDATE turns SET status='needs_input', lease_token=NULL, lease_until=NULL, stage='clarify'
        WHERE tenant_id=tenant AND turn_id=first_turn
        RETURNING (checkpoint->>'remaining_ms')::bigint INTO budget_ms;
    IF budget_ms IS NULL OR budget_ms NOT BETWEEN 37000 AND 40000
        OR EXISTS (SELECT 1 FROM turns WHERE tenant_id=tenant AND turn_id=first_turn
                     AND (deadline_at IS NOT NULL OR checkpoint ? 'deadline_utc')) THEN
        RAISE EXCEPTION 'A clarification must freeze the unspent compute budget';
    END IF;
    PERFORM append_event(tenant,first_turn,jsonb_build_object('clarification_id',question_id));
    UPDATE clarifications SET reply='Net', answered_at=clock_timestamp()
        WHERE tenant_id=tenant AND clarification_id=question_id;
    UPDATE turns SET status='queued', stage='resumed' WHERE tenant_id=tenant AND turn_id=first_turn;
    claimed_at := clock_timestamp();
    lease := gen_random_uuid();
    UPDATE turns SET status='running', lease_token=lease, lease_until=now()+interval '1 minute',
                     deadline_at=now()+interval '60 seconds', attempt=2, stage='execute'
        WHERE tenant_id=tenant AND turn_id=first_turn RETURNING deadline_at INTO restored_deadline;
    IF restored_deadline IS NULL OR restored_deadline - budget_ms * interval '1 millisecond'
        NOT BETWEEN claimed_at AND clock_timestamp()
        OR EXISTS (SELECT 1 FROM turns WHERE tenant_id=tenant AND turn_id=first_turn
                   AND checkpoint ? 'remaining_ms')
        OR NOT EXISTS (SELECT 1 FROM clarifications WHERE tenant_id=tenant AND clarification_id=question_id
                    AND answered_at - created_at >= interval '90 seconds') THEN
        RAISE EXCEPTION 'Wait must neither drain nor renew compute budget';
    END IF;

    PERFORM set_config('kestrel.lease_token',lease::text,true);
    INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
        VALUES (tenant,action_id,thread,first_turn,'totals','query','reserved','plan-1');
    BEGIN
        PERFORM set_config('kestrel.lease_token',gen_random_uuid()::text,true);
        UPDATE operations SET status='dispatching' WHERE tenant_id=tenant AND operation_id=action_id;
        RAISE EXCEPTION 'A stale worker cannot dispatch';
    EXCEPTION WHEN SQLSTATE 'K0002' THEN NULL;
    END;
    UPDATE operations SET status='dispatching'
        WHERE tenant_id=tenant AND operation_id=action_id AND status='reserved'
        RETURNING operation_id INTO won;
    IF won IS DISTINCT FROM action_id THEN RAISE EXCEPTION 'Lost first dispatch'; END IF;
    UPDATE operations SET status='dispatching'
        WHERE tenant_id=tenant AND operation_id=action_id AND status='reserved'
        RETURNING operation_id INTO won;
    IF FOUND THEN RAISE EXCEPTION 'A second dispatch would call the provider twice'; END IF;
    BEGIN
        UPDATE operations SET status='dispatching' WHERE tenant_id=tenant AND operation_id=action_id;
        RAISE EXCEPTION 'Unconditional repeat dispatch should fail';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
            VALUES (tenant,gen_random_uuid(),thread,first_turn,'tile-preview','preview','reserved','preview');
        RAISE EXCEPTION 'A pending dispatch must fence new effects while running';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;

    BEGIN
        UPDATE turns SET status='reconciling' WHERE turn_id=first_turn;
        UPDATE turns SET status='running' WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Issued effect cannot resume';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;
    UPDATE operations SET status='unknown' WHERE tenant_id=tenant AND operation_id=action_id;
    BEGIN
        UPDATE operations SET status='dispatching' WHERE tenant_id=tenant AND operation_id=action_id;
        RAISE EXCEPTION 'Unknown effects cannot dispatch again';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE turns SET status='needs_input', lease_token=NULL, lease_until=NULL
            WHERE tenant_id=tenant AND turn_id=first_turn;
        RAISE EXCEPTION 'An unknown effect must prevent clarification';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;
    BEGIN
        PERFORM commit_success(tenant,first_turn,lease,state_one,'{}','Premature');
        RAISE EXCEPTION 'Unknown effect must block completion';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;
    UPDATE turns SET status='reconciling' WHERE turn_id=first_turn;
    BEGIN
        UPDATE turns SET status='running' WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Unknown effect cannot resume';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;
    UPDATE operations SET status='succeeded', external_ref='job-001'
        WHERE tenant_id=tenant AND operation_id=action_id;
    BEGIN
        PERFORM set_config('kestrel.lease_token',gen_random_uuid()::text,true);
        UPDATE turns SET status='running' WHERE turn_id=first_turn;
        RAISE EXCEPTION 'Stale recovery lease';
    EXCEPTION WHEN SQLSTATE 'K0002' THEN NULL;
    END;
    UPDATE turns SET status='running' WHERE turn_id=first_turn;
    BEGIN
        INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
            VALUES (tenant,gen_random_uuid(),thread,first_turn,'new-key','query','reserved','plan-1');
        RAISE EXCEPTION 'Second primary with a new step key';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO results(tenant_id,result_id,thread_id,operation_id,snapshot_ref,data_ref,scope_ref,manifest,expires_at)
        VALUES (tenant,result,thread,action_id,'snapshot-001','handle-001','india','{"currency":"INR"}',now()+interval '1 day');
    BEGIN
        PERFORM commit_success(tenant,first_turn,gen_random_uuid(),state_one,'{}','Lost lease');
        RAISE EXCEPTION 'A stale worker must not win';
    EXCEPTION WHEN SQLSTATE 'K0002' THEN NULL;
    END;
    ver := commit_success(tenant,first_turn,lease,state_one,'{"metric":"net_revenue"}','INR 400',result);
    IF ver <> 1 OR NOT EXISTS (SELECT 1 FROM branches WHERE tenant_id=tenant AND branch_id=branch
                               AND version=1 AND head_state_id=state_one)
        OR (SELECT count(*) FROM turn_events WHERE tenant_id=tenant AND turn_id=first_turn) <> 3
        OR NOT EXISTS (SELECT 1 FROM turn_events WHERE tenant_id=tenant AND turn_id=first_turn
                       AND event_id=3 AND status='succeeded') THEN
        RAISE EXCEPTION 'Expected atomic success, head update and ordered event';
    END IF;
    BEGIN
        PERFORM commit_success(tenant,first_turn,lease,gen_random_uuid(),'{}','Repeated');
        RAISE EXCEPTION 'Duplicate success cannot advance the branch';
    EXCEPTION WHEN SQLSTATE 'K0002' THEN NULL;
    END;
    BEGIN
        INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
            VALUES (tenant,gen_random_uuid(),thread,first_turn,'late','query','reserved','late-query');
        RAISE EXCEPTION 'A terminal turn must block new effects';
    EXCEPTION WHEN SQLSTATE 'K0002' THEN NULL;
    END;
    BEGIN
        INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id)
            VALUES (tenant,next_turn,thread,branch,0,'Stale version?',gen_random_uuid());
        RAISE EXCEPTION 'A stale parent must fail';
    EXCEPTION WHEN SQLSTATE 'K0001' THEN NULL;
    END;
    INSERT INTO branches(tenant_id,branch_id,thread_id,fork_state_id,head_state_id)
        VALUES (tenant,fork,thread,state_one,state_one);
    INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id,referenced_result_id)
        VALUES (tenant,next_turn,thread,fork,0,'Show that analysis',gen_random_uuid(),result);
    UPDATE turns SET status='running', lease_token=lease, lease_until=now()+interval '1 minute', attempt=1
        WHERE tenant_id=tenant AND turn_id=next_turn;
    PERFORM commit_success(tenant,next_turn,lease,state_two,'{"metric":"net_revenue"}','Restored',result);
    IF NOT EXISTS (SELECT 1 FROM analysis_states WHERE tenant_id=tenant AND state_id=state_two AND parent_state_id=state_one)
        OR NOT EXISTS (SELECT 1 FROM branches WHERE tenant_id=tenant AND branch_id=branch AND head_state_id=state_one)
        THEN RAISE EXCEPTION 'Fork history diverged'; END IF;
    INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id)
        VALUES (tenant,gen_random_uuid(),thread,branch,1,'Cancel me',gen_random_uuid());
    UPDATE turns SET status='running',lease_token=lease,lease_until=now()+interval '1 minute',
                     deadline_at=now()+interval '30 seconds',attempt=1
        WHERE tenant_id=tenant AND branch_id=branch AND status='queued' RETURNING turn_id INTO next_turn;
    INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
        VALUES (tenant,gen_random_uuid(),thread,next_turn,'cancel-1','query','reserved','cancelled-work');
    BEGIN
        UPDATE turns SET status='queued',lease_token=NULL,lease_until=NULL
            WHERE tenant_id=tenant AND turn_id=next_turn;
        RAISE EXCEPTION 'Cannot requeue with an unsettled reservation';
    EXCEPTION WHEN SQLSTATE 'K0003' THEN NULL;
    END;
    UPDATE turns SET cancel_requested_at=clock_timestamp() WHERE tenant_id=tenant AND turn_id=next_turn;
    BEGIN
        UPDATE operations SET status='dispatching' WHERE tenant_id=tenant AND turn_id=next_turn;
        RAISE EXCEPTION 'Cannot dispatch a cancelled operation';
    EXCEPTION WHEN SQLSTATE 'K0004' THEN NULL;
    END;
    lease := gen_random_uuid();
    UPDATE turns SET status='reconciling',lease_token=lease,lease_until=clock_timestamp()+interval '30 seconds'
        WHERE tenant_id=tenant AND turn_id=next_turn;
    PERFORM set_config('kestrel.lease_token',lease::text,true);
    UPDATE operations SET status='cancelled' WHERE tenant_id=tenant AND turn_id=next_turn;
    UPDATE turns SET status='cancelled',finished_at=clock_timestamp(),lease_token=NULL,lease_until=NULL
        WHERE tenant_id=tenant AND turn_id=next_turn;
    IF (SELECT version FROM branches WHERE tenant_id=tenant AND branch_id=branch) <> 1 THEN
        RAISE EXCEPTION 'Cancellation changed the accepted state'; END IF;

    INSERT INTO threads(tenant_id,thread_id,owner_id,title) VALUES (tenant,sibling_thread,actor,'Independent');
    INSERT INTO branches(tenant_id,branch_id,thread_id,is_root) VALUES (tenant,sibling_branch,sibling_thread,true);
    BEGIN
        INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id,referenced_result_id)
            VALUES (tenant,gen_random_uuid(),sibling_thread,sibling_branch,0,'Show those',gen_random_uuid(),result);
        RAISE EXCEPTION 'A result from another thread cannot be silently attached';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,release_id)
        VALUES (tenant,dashboard_turn,thread,branch,1,'Make a dashboard',gen_random_uuid());
    UPDATE turns SET status='running', lease_token=lease, lease_until=now()+interval '1 minute', attempt=1,
                     deadline_at=now()-interval '1 second'
        WHERE tenant_id=tenant AND turn_id=dashboard_turn;
    BEGIN
        INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
            VALUES (tenant,dashboard_op,thread,dashboard_turn,'draft','dashboard','reserved','dashboard-spec');
        RAISE EXCEPTION 'Expired deadline cannot admit a new effect';
    EXCEPTION WHEN SQLSTATE 'K0004' THEN NULL;
    END;
    UPDATE turns SET deadline_at=now()+interval '30 seconds' WHERE tenant_id=tenant AND turn_id=dashboard_turn;
    INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
        VALUES (tenant,dashboard_op,thread,dashboard_turn,'draft','dashboard','reserved','dashboard-spec');
    UPDATE operations SET status='dispatching'
        WHERE tenant_id=tenant AND operation_id=dashboard_op AND status='reserved'
        RETURNING operation_id INTO STRICT won;
    UPDATE operations SET status='succeeded',external_ref='native-21' WHERE tenant_id=tenant AND operation_id=dashboard_op;
    BEGIN
        INSERT INTO operations(tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
            VALUES (tenant,gen_random_uuid(),thread,dashboard_turn,'draft','dashboard','reserved','dashboard-spec');
        RAISE EXCEPTION 'Duplicate dispatch reservation';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO dashboards(tenant_id,dashboard_id,thread_id,native_id,revision,native_version)
        VALUES (tenant,draft,thread,'native-21',1,'v1');
    INSERT INTO dashboard_revisions(tenant_id,thread_id,dashboard_id,revision,operation_id,result_id,spec,chart_map,native_id,native_version)
        VALUES (tenant,thread,draft,1,dashboard_op,result,'{"title":"India"}','{}','native-21','v1');
    PERFORM commit_success(tenant,dashboard_turn,lease,gen_random_uuid(),'{}','Draft created',result);
    INSERT INTO feedback(tenant_id,feedback_id,turn_id,category)
        VALUES (tenant,gen_random_uuid(),dashboard_turn,'wrong_chart');
END
$test$;
ROLLBACK;
