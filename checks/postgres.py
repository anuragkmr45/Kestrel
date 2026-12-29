"""End-to-end checks of reference SQL on a new, disposable PG17 database.

Use local libpq environment settings for host, service, user and credentials.
Requires an isolated test cluster where the test login can create databases
and roles. Creates a random scratch database. Never points DDL at an existing
application database. Discard the test cluster after the run.
"""
from pathlib import Path
import uuid
import psycopg

if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
root=Path(__file__).resolve().parents[1]

def db(name):
    return psycopg.connect(dbname=name,autocommit=True,connect_timeout=5)
name='check_'+uuid.uuid4().hex[:12]
with db('postgres') as c:
    if c.info.server_version // 10000 != 17:
        raise RuntimeError('Requires a disposable PostgreSQL 17 cluster')
    print('PostgreSQL', c.execute('show server_version').fetchone()[0], 'creating scratch DB', name)
    c.execute("create database "+name)
with db(name) as c:
    c.execute((root / "db/001_core.sql").read_text())
    # Simulate a populated 0.2 installation with one queued turn before upgrading.
    prior = uuid.uuid4()
    account, history, topic, queued = [uuid.uuid4() for _ in range(4)]
    c.execute("insert into kestrel.principals values (%s,%s,'qa','previous')",(prior,account))
    c.execute("insert into kestrel.threads(tenant_id,thread_id,owner_id,title) values(%s,%s,%s,'legacy')",
              (prior,history,account))
    c.execute("insert into kestrel.branches(tenant_id,thread_id,branch_id,is_root) values(%s,%s,%s,true)",
              (prior,history,topic))
    c.execute("""insert into kestrel.turns
                 (tenant_id,thread_id,branch_id,turn_id,release_id,expected_version,input_text,checkpoint)
                 values (%s,%s,%s,%s,gen_random_uuid(),0,'legacy','{"remaining_ms":40000}')""",
              (prior,history,topic,queued))
    c.execute((root / "db/002_recovery.sql").read_text())
    assert c.execute("select input_text,checkpoint from kestrel.turns where turn_id=%s",
                     (queued,)).fetchone() == ('legacy', {'remaining_ms':40000})
    with c.transaction():
        for table in ('turns', 'branches', 'threads', 'principals'):
            c.execute('delete from kestrel.' + table + ' where tenant_id=%s', (prior,))
    print('PASS 001_core.sql to 002_recovery.sql with existing pending turn')
    for sql in ['db/smoke.sql', 'examples/sales.sql']:
        cur=c.execute((root/sql).read_text())
        while True:
            if cur.description:
                result=cur.fetchall()
                if sql=='examples/sales.sql':
                    print(result)
                    import json
                    page=next(it['response']['payload'] for it in json.loads((root/'examples/api/cohort.json').read_text()) if it['operationId']=='getResult')
                    assert page['rows']==[[str(a),str(b)] for a,b in result]
            if not cur.nextset():break
        print('PASS',sql)
    assert c.execute("select count(*) from pg_tables where schemaname='kestrel' and rowsecurity").fetchone()[0] == 18
    assert c.execute("select count(*) from kestrel.turns").fetchone()[0] == 0
    tenant,principal,thread,branch,release,turn,turn2=[uuid.uuid4() for _ in range(7)]
    c.execute("set search_path=kestrel,pg_catalog")
    c.execute("insert into principals(tenant_id,principal_id,issuer,subject) values(%s,%s,'qa','qa')",(tenant,principal))
    c.execute("insert into threads(tenant_id,thread_id,owner_id,title) values(%s,%s,%s,'fixture')",(tenant,thread,principal))
    c.execute("insert into branches(tenant_id,thread_id,branch_id,is_root) values (%s,%s,%s,true)",(tenant,thread,branch))
    with db(name) as ar:
        bind=(tenant,thread,branch,release)
        sql="insert into kestrel.turns (tenant_id,thread_id,branch_id,release_id,turn_id,expected_version,input_text) values (%s,%s,%s,%s,%s,0,'demo')"
        ar.execute("set lock_timeout='250ms'")
        with c.transaction():
            c.execute(sql,bind+(turn,))
            try:ar.execute(sql,bind+(turn2,))
            except psycopg.errors.LockNotAvailable:print("race admission blocked")
            else:raise AssertionError("concurrent duplicate")
        try:ar.execute(sql,bind+(turn2,))
        except psycopg.errors.UniqueViolation:print("duplicate rejected after winner committed")
        else:raise AssertionError('duplicate')
        claim="select turn_id from kestrel.turns where status='queued' for update skip locked"
        with c.transaction():
            assert c.execute(claim).fetchall()==[(turn,)]
            assert ar.execute(claim).fetchall()==[]
            print('SKIP LOCKED verified')
        role = 'role_' + name
        with c.transaction(force_rollback=True):
            second = uuid.uuid4()
            c.execute("insert into principals values (%s,%s,'qa','other')", (tenant, second))
            c.execute("select append_event(%s,%s)", (tenant, turn))
            lease, operation, result, dashboard = (uuid.uuid4() for _ in range(4))
            c.execute("""update turns set status='running', lease_token=%s,
                         lease_until=now()+interval '30 seconds',
                         deadline_at=now()+interval '60 seconds' where turn_id=%s""", (lease,turn))
            c.execute("select set_config('kestrel.lease_token',%s,true)", (str(lease),))
            c.execute("""insert into operations
                         (tenant_id,operation_id,thread_id,turn_id,step_key,kind,status,input_digest)
                         values(%s,%s,%s,%s,'analysis','query','reserved','fixed')""",
                      (tenant,operation,thread,turn))
            c.execute("update operations set status='dispatching'")
            c.execute("update operations set status='succeeded', external_ref='job'")
            c.execute("""insert into results
                         (tenant_id,result_id,thread_id,operation_id,snapshot_ref,data_ref,scope_ref,manifest,expires_at)
                         values(%s,%s,%s,%s,'v1','job','india','{}',now()+interval '1 day')""",
                      (tenant,result,thread,operation))
            c.execute("insert into dashboards(tenant_id,thread_id,dashboard_id) values(%s,%s,%s)",
                      (tenant,thread,dashboard))
            c.execute("""insert into summaries(tenant_id,summary_id,branch_id,through_turn_id,source_turn_ids,body)
                         values(%s,gen_random_uuid(),%s,%s,ARRAY[%s]::uuid[],'summary')""",
                      (tenant,branch,turn,turn))
            c.execute('create role ' + role)
            c.execute('grant usage on schema kestrel to ' + role)
            c.execute('grant select on all tables in schema kestrel to ' + role)
            c.execute('grant update(input_text) on turns to ' + role)
            c.execute('grant execute on function valid_checkpoint(jsonb) to ' + role)
            for selected, actor, expected in [(None, None, 0), (tenant, None, 0),
                                               (uuid.uuid4(), principal, 0), (tenant, second, 0),
                                               (tenant, principal, 1)]:
                with c.transaction(force_rollback=True):
                    c.execute('set local role ' + role)
                    if selected:
                        c.execute("select set_config('kestrel.tenant_id',%s,true)", (str(selected),))
                    if actor:
                        c.execute("select set_config('kestrel.principal_id',%s,true)", (str(actor),))
                    for table in ('threads','branches','turns','turn_events','operations',
                                  'results','dashboards','summaries'):
                        assert c.execute('select count(*) from ' + table).fetchone()[0] == expected
                    assert c.execute("update turns set input_text='qa'").rowcount == expected
            c.execute('update principals set disabled_at=now() where principal_id=%s', (principal,))
            c.execute('set local role ' + role)
            c.execute("select set_config('kestrel.tenant_id',%s,true)", (str(tenant),))
            c.execute("select set_config('kestrel.principal_id',%s,true)", (str(principal),))
            assert c.execute('select count(*) from turns').fetchone()[0] == 0
            print('PASS tenant, same-tenant ownership, disabled principal and reused session')
