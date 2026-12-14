"""R107. Read only the persisted token stream. Never infer a state from a previous sample."""
import sys
from pathlib import Path
from collections import Counter
from itertools import product
from math import isfinite
import re
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from harness import n8_intake as intake
from harness.experience import check,key,encode

DIAG='N8-removed-unanimity/1'
WORDS='id removed dead down captured lastattacker hull'.split()


def decode(frame,ids,previous):
    check(frame['version']=='DDARAID-slice/1' and frame['shape'] and not frame['extra'] and
          frame['more'] is frame['truncated'] is False,'slice incomplete')
    entries=frame['entries']
    check(len(entries)==frame['entryCount'] and sum(x['lines'] for x in entries)==frame['lineCount']
          and type(frame['seq']) is int and frame['seq']-len(entries)>=previous,'cursor')
    records=[]
    for idx,entry in enumerate(entries):
        check(entry['shape'] and entry['index']==idx+1 and type(entry['seq']) is int
              and entry['seq']==frame['seq']-len(entries)+idx+1,'sequence')
        for row in entry['rows']:
            check(entry['lines']==row['number']==1 and row['marker'] and row['other']==0,'row boundary')
            found={}
            for token in row['tokens']:
                k=token['name']
                check(k in WORDS+['entrantVitalityLoss','demand'] and k not in found,'field name')
                if k=='demand':
                    check(token['type']=='opaque' and len(token['digest'])==64,'extension')
                    found[k]='opaque'
                    continue
                text=token['raw']
                check(key(k+'='+text)==token['digest'],'field digest')
                if k in ['removed','dead','down','captured']:
                    check(token['type']=='bool' and text in ('False','True'),'literal')
                    value=dict(False_=False,True_=True)[text+'_']
                elif k=='entrantVitalityLoss':
                    check(token['type']=='real' and re.fullmatch(r'-?\d{1,15}\.\d{3}',text,re.ASCII),'loss')
                    value=float(text)
                else:
                    value=int(text)
                    check(str(value)==text and 0<=value<65536 and token['type']=='uint16','integer')
                found[k]=value
            check(row['missing']==[n for n in WORDS if n not in found],'masked fields')
            short=list(found)==['id','removed'] and found['removed'] is True
            check(short or not row['missing'],'missing fields')
            records.append((found.pop('id'),{n:found.get(n) for n in WORDS[1:]}|
                          ({'entrantVitalityLoss':found['entrantVitalityLoss']} if 'entrantVitalityLoss' in found else {})))
    check([k for k,_ in records]==ids and len(records)==frame['raidCount']==3 and len(set(ids))==3,'row identity')
    return {str(k):v for k,v in records}


def unanimous(states,ids,tick):
    a,b,e=(states[str(k)] for k in ids)
    check(e['dead'] is not None and (a['dead'] is not None or b['dead'] is not None),'missing scope')
    votes=[]
    for left,right in product(*[([False,True] if p['dead'] is None else [p['dead']]) for p in (a,b)]):
        win=e['lastattacker'] in ids[:2] and (e['down'] or e['dead'])
        votes.append((win, tick==5400 or (left and right) or e['dead'] or win))
    check(all(x==votes[0] for x in votes),'ambiguous outcome')
    return votes[0]


def certify(job,pid,g,frames,polls,record,fixture=False):
    ids=g['hunters']+[g['entrant']]
    check(g['game']==job['episode'] and frames and 1<len(polls)<=181,'scope')
    seen,removed=set(),set()
    rpc=cursor=i=0
    uncertainty=[]
    for f in frames:
        check(f['rpc']>rpc and f['pid']==pid and f['job']==key(job) and f['episode']==job['episode']
              and f['ids']==ids and f['source']==('synthetic' if fixture else 'native-development')
              and f['command']==key(dict(command='ddaai raidstate '+' '.join(map(str,ids)))),'rpc identity')
        state=decode(f,ids,cursor)
        rpc,cursor=f['rpc'],f['seq']
        if f['phase']=='setup':
            check(i==0 and f['tick'] is None and all(not any(s[t] for t in ('removed','dead','down','captured',
                  'lastattacker')) and s['dead'] is False for s in state.values()),'setup status')
            continue
        t=i*30
        p=polls[i]
        check(f['phase']=='play' and f['tick']==p['ticks']==t and p['episode']==g['game'] and
              p['pid']==pid and abs(p['seconds']-t/60)<.015 and isfinite(p['seconds']) and
              encode(state)==encode(p['states']),'poll correspondence')
        if i==0:
            check([state[str(x)]['hull'] for x in ids]==job['rooms'] and all(
                not any(s[k] for k in ('down','dead','lastattacker','removed')) for s in state.values()),'first sample')
        for x in ids:
            s=state[str(x)]
            if s['dead'] is None:
                check(x in seen and x in ids[:2] and s['removed'] is True,'no prior complete death')
                removed.add(x)
                uncertainty.append(t)
            else:
                check(x not in removed and (x not in seen or s['dead']),'identity reuse')
                if s['dead']:seen.add(x)
        win,end=unanimous(state,ids,t)
        check(end==(i==len(polls)-1),'wrong first endpoint')
        i+=1
    check(i==len(polls) and (fixture or frames[0]['phase']=='setup'),'sample coverage')
    actual=dict(episode=g['game'],hunters=ids[:2],entrant=ids[-1],at90=dict(ticks=t,win=win,final=state))
    check(encode(record['judge'])==encode(actual) and record['registration']==key(g),'independent adjudication')
    check(record['source']==(DIAG if uncertainty else 'independent-synthetic-at90/1' if fixture else intake.JUDGE),
          'judge dialect')
    if not fixture:
        intake.bound(g,job,pid)
        check(record['pid']==pid and record['episode']==g['game'] and record['mode']=='N' and
            record['build']==job['build'] and record['seed']==job['seed'] and record['fixture']==job['fixture']
            and record['profile']==job['profile'] and record['actors']==g['hunters'] and record['frames']==t and
            record['verified'] is True and record['polls']==key(polls),'judge provenance')
    return dict(scope=record['source'],diagnostic=bool(uncertainty),ticks=t,win=win,
                uncertainTicks=uncertainty,stream=key(frames),registration=key(g),sampleCount=i,episode=g['game'])


def diagnostic_events(g,raw,ref):
    """Use the original streaming checks up to closure. Supply no guessed final fields."""
    check(ref['source']==DIAG and ref['registration']==key(g),'diagnostic only')
    final={k:ref[k] for k in ('judge','registration','source')}
    snap=ref['judge']['at90']
    win,terminal=unanimous(snap['final'],g['hunters']+[g['entrant']],snap['ticks'])
    check(win is snap['win'] and terminal,'diagnostic endpoint')
    native=g['source']=='native-development'
    parser=intake.native_receiver() if native else intake.r93.episode
    class Tail(Exception):pass
    def decoder(reg,it):
        def prefix():
            for r in it:
                if r.get('channel')=='closure':raise Tail(r)
                yield r
        starts=Counter()
        closes=Counter()
        try:
            for e in parser(reg,prefix()):
                if e['kind']=='start':starts[e['seat']]+=1
                if e['kind']=='close':closes[e['seat']]+=1
                yield e
        except Tail as stop:
            cut=stop.args[0]
        else:raise ValueError('unexpected verdict')
        last=cut['data']
        counts={a:starts[a] for a in ('h0','h1')}
        check(starts==closes and last['counts']==counts and not last['fallbacks'] and not last['lost']
              and last['episode']==reg['game'] and last['end']==last['sampled']==snap['ticks'],'incomplete closure')
        check(list(it)==raw[-2:]+[final] and raw[-3]==cut and raw[-4]['frame']<=cut['frame'],'tail shape')
        for n,tag in enumerate(('closure','senses','positions'),len(raw)-2):
            row=raw[n-1]
            check(row['ordinal']==n and row['episode']==row['data']['episode']==reg['game'] and
                  row['frame']==snap['ticks'] and row['channel']==tag,'tail order')
        team=dict(episode=reg['game'],actors=['h0','h1'],counts=counts,end=snap['ticks'],
                  truncated=False,won=win,layout=reg['geometry'])
        intake.r93.assemble([team],[x['data'] for x in raw if x['channel']=='actions'])
        yield dict(kind='verdict',game=reg['game'],frame=snap['ticks'],won=win,truncated=False,counts=counts,
                   source=key(final),scope=DIAG)
    events,report=intake.audit(g,raw,final,decoder)
    report['local_filter']=report.pop('valid_with_endpoint')
    return events,dict(report,valid_with_endpoint=None,scope=DIAG,trainable=False)


def inspect(folder,job,pid,fixture=False):
    get=lambda n:intake.load(folder/(n+'.json'))
    rows=lambda n:intake.lines(folder/(n+'.jsonl'))
    g=get('registration')
    diag=(folder/'diagnostic-terminal.json').exists()
    check(diag!=(folder/'referee.json').exists(),'one result')
    ref=get('diagnostic-terminal' if diag else 'referee')
    polls=rows('polls')
    cert=certify(job,pid,g,rows('slices'),polls,ref,fixture)
    if fixture:check(g['source']=='synthetic' and job['episode'].startswith('dev-'),'fixture')
    if not diag and not fixture:
        events,report=intake.review(folder,job,pid)
    else:
        raw=rows('runtime')
        for k in intake.CHANNELS:
            check(rows(k)==[r['data'] for r in raw if r['channel']==k],'sidecar '+k)
        check(raw[0]['data']['ids']==g['hunters'] and [x[3] for x in raw[0]['data']['initial']]
              ==(job['rooms'][:2] if fixture else job['rooms']),'observer roster')
        events,report=(diagnostic_events(g,raw,ref) if diag else intake.audit(g,raw,ref,intake.r93.episode))
    return dict(events=events,report=report,certificate=cert)


if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'read only')
    from tests.check_n8_channels import guard
    sys.addaudithook(guard)
    folder=Path(sys.argv[1])
    req=intake.load(folder/'dispatch.json')
    check(sys.argv[2] in ('fixture','native'),'receipt mode')
    sys.stdout.buffer.write(encode(inspect(folder,req['job'],req['pid'],sys.argv[2]=='fixture')))
