"""Compare static plan fields, allowing Excel status edits and table sorting."""
import csv
import re
from zipfile import ZipFile
from xml.etree import ElementTree as ET

def records(root):
    with ZipFile(root/'planning/Kestrel-Task-Tracker-Integrated.xlsx') as z:
        def xml(name):
            return ET.fromstring(z.read('xl/'+name+'.xml'))
        def string(e):
            return ''.join(n.text or '' for n in e.findall('.//{*}t'))
        strings=[string(e) for e in xml('sharedStrings')]
        def rows(num):
            for row in xml(f'worksheets/sheet{num}').findall('.//{*}row'):
                if int(row.get('r'))<7: continue
                v={}
                for c in row.findall('{*}c'):
                    val=c.findtext('{*}v','')
                    v[re.sub(r'\d','',c.get('r'))]=strings[int(val)] if c.get('t')=='s' else string(c) if c.get('t')=='inlineStr' else val
                if v.get('B'): yield v
        briefs=list(rows(3))
        tasks=list(rows(2))
        assert len(tasks)==len(briefs)==60
        by_id={r['B']:r for r in briefs}
        for v in tasks:
            k=v['C']
            b=by_id[k]
            assert (b['C'],b['D'],b['I'])==(v['D'],v['E'],v['H']),k
            yield dict(ID=k,Phase=v['B'][0],Task=v['D'],Owner=v['G'],Machine=v['E'],Depends_on=v['H'].replace('—',''),Coverage=v['K'],Done_when=v['I'],Review_IDs=v['J'].replace('—',''),Mac_or_planning=b['E'],Windows_or_site=b['F'],Handoff=b['G'],Reference=b['H'])

def verify(root):
    with (root/'planning/Backlog.csv').open(encoding='utf-8-sig',newline='') as f:
        tasks=list(csv.DictReader(f))
    expected={r['ID']:r for r in records(root)}
    seen={}
    coverage=set()
    phases=[0]*8
    agent=(root/'planning/Agent-briefs.md').read_text(encoding='utf8')
    graph=(root/'diagrams/Dependencies.mmd').read_text(encoding='utf8')
    for row in tasks:
        k=row['ID']
        if row!=expected.get(k) or k in seen: raise ValueError(f'{k} workbook mismatch or duplicate')
        p=int(row['Phase'])
        if p<max([i for i,n in enumerate(phases) if n] or [0]): raise ValueError(k)
        phases[p]+=1
        deps=row['Depends_on'].split()
        if not set(deps)<=seen.keys(): raise ValueError(f'{k} forward or missing dependency')
        seen[k]=set(deps).union(*(seen[x] for x in deps))
        coverage.update(row['Coverage'].split())
        if f'### {k} ' not in agent or any(f'{x} --> {k}\n' not in graph for x in deps): raise ValueError(k)
        section=agent.split(f'### {k} ',1)[1].split('\n##',1)[0]
        for key in ['Task','Depends_on','Machine','Owner','Mac_or_planning','Windows_or_site','Handoff','Done_when']:
            if row[key] not in section: raise ValueError(f'{k} agent drift in {key}')
    ids={f'K{i:02}' for i in range(1,44)}|{f'R{i:02}' for i in range(1,18)}
    if set(seen)!=ids or phases!=[8,9,10,10,8,7,5,3]: raise ValueError('Phase inventory')
    if len(seen['K37'])!=51 or len(seen['K41'])!=56 or len(seen['K43'])!=59: raise ValueError('Unreachable work')
    if coverage!={f'F{i:02}' for i in range(1,11)}|{f'Q{i}' for i in range(1,9)}: raise ValueError('Coverage')
    print('PASS 60 tasks, 8 phases, 18 requirements, workbook, briefs, dependencies and release gates')

