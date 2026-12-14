"""File-only attacks on the live receiver. Never drive the environment."""
from copy import deepcopy

from harness import runtime_link as receiver
from harness.experience import check


def prefixes(records,tape):
    count=0
    for pos,r in enumerate(records):
        if r.get('channel')!='route_inputs':
            continue
        count+=1
        entries=[e for e in tape if e['kind']=='input' and e['game']==r['episode']
                 and e['binding']==r['data']['binding']]
        expected,=entries
        # Remove the current rank, current outcome, the entire suffix and the referee.
        prefix=deepcopy(records[:pos+1])
        for item in prefix:
            if item.get('channel')=='starts':
                item['data']['initial']=None
            if item.get('channel')=='ranks' and item['data']['seat']!=expected['seat']:
                item['data'].update(scores=None,prefix='hidden',received=None)
        def stop_here():
            yield from prefix
            raise ValueError('read past available evidence')
        for e in receiver.stream(stop_here()):
            if e['kind']=='input' and e['binding']==expected['binding']:
                check(e==expected,'input changed without suffix')
                break
        else:
            raise ValueError('no prefix input')
    return count


def corruptions(rows):
    # First record set is the same asymmetric two-seat boundary fixture for development and formal.
    i=next(i for i,r in enumerate(rows) if 'judge' in r)
    rows=rows[:i+1]
    def first(tag,pred=lambda d:True):
        return next(j for j,r in enumerate(rows) if r.get('channel')==tag and pred(r['data']))
    cases={}
    def edit(name,tag,**d):
        x=deepcopy(rows)
        x[first(tag)]['data'].update(d)
        cases[name]=x
    edit('cross-seat','enter',seat='h1')
    edit('bad-binding','route_inputs',binding='0'*64)
    edit('wrong-call','return',call=3)
    edit('false-dispatch','callback',seq=999)
    edit('false-receipt','actions',requests=999)
    edit('unsolicited-receipt','before',previous={'seq':0})
    def mutate(name):
        cases[name]=deepcopy(rows)
        return cases[name]
    mutate('fake-delivery')[first('ranks',lambda d:d['seq']>1 and d['previousSeq'] is None)]['data']['previousSeq']=1
    mutate('wrong-legal-order')[first('ranks',lambda d:len(d['legal'])>1)]['data']['legal'].reverse()
    mutate('invented-rank')[first('execution',lambda d:d['legal'] is None)]['data']['legal']=[111]
    mutate('changed-actor')[first('callback_return')]['data']['seat']='h0'
    mutate('wrong-result')[-1]['judge']['at90']['win']=False
    mutate('wrong-game')[-1]['judge']['episode']='unregistered'
    mutate('lost-as-defeat')[-1]['judge']['at90']=None
    mutate('missing-end').pop()
    mutate('repeated-end').append(rows[-1])
    mutate('injected-driver')[0]['ops']=[]
    j=first('callback_return')
    mutate('missing-ordinal').pop(j)
    mutate('duplicate').insert(j,rows[j])
    for label,index in [('no-return',j),('no-execution',first('execution')),('no-close',first('actions')),
                        ('no-choose-end',first('return')),('no-input',first('route_inputs'))]:
        data=mutate(label)
        data.pop(index)
        for n,row in enumerate(data[1:-1],1):
            row['ordinal']=n
    pair=mutate('reverse-order')
    pair[j-1]['channel'],pair[j]['channel']=pair[j]['channel'],pair[j-1]['channel']
    rejected={}
    for name,data in cases.items():
        try:
            list(receiver.stream(data))
        except ValueError as exc:
            rejected[name]=str(exc)
        else:
            raise ValueError('missed corruption '+name)
    return rejected
