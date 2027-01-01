"""CPU-only tokenizer and actual XGrammar controls for isolated candidate changes."""
from copy import deepcopy
import json
from pathlib import Path
import xgrammar as xgr
from deploy.windows import catalogue_tokens, dynamic_plan as p, fixture, proposal, token_budget
from tests.windows.test_compound_candidate import context, measure, predicate, delta

assert {p.name for p in Path('/sys/class/net').iterdir()} == {'lo'}
assert not Path('/dev/dxg').exists() and not Path('/dev/nvidia0').exists()
assert {p.name for p in Path('/tokenizer').iterdir()} == set(catalogue_tokens.FILES)
tokenizer = token_budget.load_local('/tokenizer')
compiler = xgr.GrammarCompiler(xgr.TokenizerInfo.from_huggingface(tokenizer),
                               max_threads=2, cache_enabled=False)
rows = []
rejected = 0
for other in (False, True):
    ctx, names, labels = context('', other)
    members = (f'Change {names[3]} to {labels[-1]}',
               f'Replace {names[3]} {labels[1]} with {labels[-1]}')
    operation = f'use average {names[-1]}'
    for member in members:
        for question in (member + ' and ' + operation, operation + '; ' + member):
            payload = proposal.request(ctx | {'question': question}, limit=2048)
            job = p.prepare(tokenizer, payload)
            compiled = compiler.compile_json_schema(job.schema, any_whitespace=False,
                                                    separators=(',', ':'))
            right = delta(measures=[measure('c8', 'avg')], edit='replace',
                          filters=[predicate('c4', 'eq', 'v5')])
            text = fixture.encode({k: right[k] for k in p.DECODE_ORDER}).decode()
            tokens = tokenizer.encode(text, add_special_tokens=False)
            matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
            assert all(matcher.accept_token(t) for t in tokens) and matcher.is_terminated()
            assert p.validate_output(job, tokenizer, text, len(tokens), 'stop') == right
            rows.append([len(job.ids), len(tokens)])
            for change in (dict(measures=[]), dict(measures=[measure('c2', 'avg')]),
                           dict(measures=[measure('c8', 'sum')]), dict(filters=[]),
                           dict(edit='add'), dict(dimensions=['c3'])):
                wrong = right | change
                raw = fixture.encode({k: wrong[k] for k in p.DECODE_ORDER}).decode()
                invalid = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
                assert not all(invalid.accept_token(t) for t in tokenizer.encode(raw, add_special_tokens=False))
                rejected += 1
print(json.dumps(dict(mask=p.MASK, token_counts=rows, rejected_mutations=rejected,
                      gpu_requests=0, weights_loaded=False)))
