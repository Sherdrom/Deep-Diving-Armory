"""Negative checks on copies of a recorded pair. Does not start .NET or simulate actions."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from harness import decision_link as link
from harness.experience import encode


def rejects(g,rows):
    def first(kind,condition=lambda d:True):
        return next(i for i,r in enumerate(rows) if r['channel']==kind and condition(r['data']))
    cases={}
    def change(name,i,**updates):
        sample=deepcopy(rows)
        sample[i]['data'].update(updates)
        cases[name]=sample
    ranked=first('ranks',lambda d:d['legal'])
    start=first('execution',lambda d:d['legal'] is None)
    closed=first('actions')
    change('wrong-seat',ranked,seat='h0')
    change('wrong-seq',ranked,seq=2)
    change('candidate-order',ranked,legal=list(reversed(rows[ranked]['data']['legal'])))
    change('wrong-ticket',first('route_inputs'),binding='0'*64)
    change('empty-as-selection',first('ranks'),original=123)
    change('resume-as-ranked',start,legal=[rows[start]['data']['goal']])
    change('wrong-request',first('callback'),goal=-1)
    change('wrong-closure',closed,requests=999)
    change('fake-delivery',first('ranks',lambda d:d['seq']>1 and d['previousSeq'] is None),previousSeq=1)
    i=first('before',lambda d:d['previous'] is not None)
    change('changed-receipt',i,previous=dict(rows[i]['data']['previous'],target=999))
    change('wrong-endpoint',first('endpoint'),at90=dict(rows[-1]['data']['at90'],win=False))
    change('cross-episode',closed,episode='foreign')
    for channel in ('ranks','route_inputs','execution','actions','callback','endpoint'):
        i=first(channel)
        cases['missing-'+channel]=rows[:i]+rows[i+1:]
        cases['duplicate-'+channel]=rows[:i]+[rows[i]]+rows[i:]
    j=first('before')
    cases['wrong-order']=rows[:j]+[rows[j+1],rows[j]]+rows[j+2:]
    for name,bad in cases.items():
        try:
            list(link.events(g,bad))
        except ValueError:
            continue
        raise ValueError('mutation accepted '+name)
    return sorted(cases)


def damaged_tape(root,plan):
    lines=(root/'events.jsonl').read_bytes().splitlines(True)
    first=next(i for i,x in enumerate(lines) if json.loads(x)['kind']=='select')
    bad=json.loads(lines[first])
    bad['index']=-1
    for changed in (lines[:first]+lines[first+1:],lines[:first]+[encode(bad)]+lines[first+1:]):
        with (root/'observed.jsonl').open('rb') as raw:
            try:
                list(link.readback(changed,plan['episodes'],raw))
            except ValueError:
                continue
        raise ValueError('bad personal tape accepted')


if __name__=='__main__':
    root=Path(sys.argv[1])
    plan=json.loads((root/'plan.json').read_bytes())
    with (root/'observed.jsonl').open('rb') as raw:
        g,rows=next(link.games(raw,plan['episodes']))
    print('blocked',rejects(g,rows))
    damaged_tape(root,plan)
    print('event deletion and label shift blocked')
