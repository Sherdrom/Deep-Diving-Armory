"""Post-hoc attribution to logged engine switches. No outcome is inferred during inference."""
from collections import Counter
from pathlib import Path
import json
import sys
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import dump, require, TRACE


def next_request(game, rows, intents, close_line, action):
    """Use the first later enter, including a cache hit. Never skip to a convenient re-rank."""
    seat = action['actor']
    start = next(((n, x) for n, x in rows if n > close_line and x['channel'] == 'enter'
                  and x['data']['seat'] == seat), None)
    if start is None:
        return None
    line, event = start
    frame, call = event['frame'], event['data']['call']
    require(frame >= action['end'], 'successor goes backwards')
    pos, intent = intents[seat, call]
    require(intent['frame'] == frame and intent['game'] == game['game']
            and intent['origin'] == event['data']['origin'], 'successor key')
    finish = next((n for n, x in rows if n > line and x['channel'] == 'return'
                   and x['data']['seat'] == seat and x['data']['call'] == call), None)
    require(finish is not None, 'missing successor return')
    block = [(n, x['data']) for n, x in rows if line < n < finish
             and x['data'].get('seat') == seat and x['channel'] == 'ranks']
    require(len(block) == int(intent['ranked']), 'unmatched successor rank')
    rank, legal = None, None
    if block:
        rank, choice = block[0]
        require(choice['frame'] == frame and choice['pick']['actual'] == intent['goal']
                and len(choice['legal']) == intent['options'], 'successor goal')
        legal = action['target'] in choice['legal']
    deliveries = [x['data']['previous'] for n,x in rows if line < n < finish
                  and x['channel'] == 'before' and x['data']['seat'] == seat]
    require(len(deliveries) <= 1, 'multiple successor receipts')
    return dict(enter=line, row=pos, rank=rank, frame=frame, afterFrames=frame-action['end'],
                branch=intent['branch'], eligible=intent['eligible'], applied=intent['applied'],
                goal=intent['goal'], priorInLegal=legal, received=deliveries == [action],
                changed=intent['goal'] != action['target'] if intent['goal'] is not None else None)


def turnover(moves, changes):
    """Consecutive dispatched targets on one seat. Never bridge an unissued ticket or a new game."""
    pairs = []
    for seat in ('h0','h1'):
        ordered = sorted((seq,line,act) for (who,seq),(line,act) in moves.items() if who == seat)
        for (seq,n,old), (k,m,new) in zip(ordered, ordered[1:]):
            require(k == seq+1 and old['end'] <= new['start'], 'discontinuous actions')
            if old['issued'] is None or new['issued'] is None:
                continue
            if old['outcome'] == 'completed' or old['target'] == new['target']:
                continue
            _,event = changes.get((seat,seq), (None,{}))
            pairs.append(dict(seat=seat, previous=n, following=m, seq=seq,
                              issuedGap=new['issued']-old['issued'], pause=new['start']-old['end'],
                              before=old['target'], after=new['target'], cause=old['reason'],
                              engine=event.get('next'), oldInLegal=old['target'] in (new['legal'] or [])))
    return pairs


def attribute(game, runtime, sidecar):
    rows = [(n,x) for n,x in enumerate(runtime,1) if x['episode']==game['game']]
    intents = TRACE.index_unique(enumerate(sidecar, 1), lambda pair:(pair[1]['seat'],pair[1]['call']))
    moves = TRACE.index_unique(((n,x['data']) for n,x in rows if x['channel']=='actions'),
                               lambda p:(p[1]['actor'], p[1]['seq']))
    changes = TRACE.index_unique(((n,x['data']) for n,x in rows if x['channel']=='switches'),
                                 lambda p:(p[1]['actor'], p[1]['seq']))
    for key,(line,s) in changes.items():
        require(key in moves,'unbound engine switch')
        end, closed = moves[key]
        require(line+1==end and s['frame']==closed['end'] and
                s['episode']==closed['episode']==game['game'] and
                closed['outcome']=='interrupted','wrong switch closure')
    applied = {(q['seat'],q['new']):q for q in game['choices'] if q['applied']}
    veto = {(q['seat'],q['old']):q for q in game['choices'] if q['veto']}
    require(set(veto)<=set(applied),'unknown protected action')
    details=[]
    for key,q in applied.items():
        line,act=moves[key]
        require(act['target']==q['goal'] and line==q['close'] and
                act['reason']==q['reason'] and act['start']==q['frame'], 'unbound action')
        switch,s=changes.get(key,(None,{}))
        require((not q['nextGate'] or not s) and
                (act['reason']!='policy_change' or (s and s['safety'] is False)), 'engine switch missing')
        h=veto.get(key)
        details.append(dict(seat=key[0],seq=key[1],at=q['frame'],old=q['oldGoal'],goal=q['goal'],
                            vetoAt=h['frame'] if h else None, vetoRow=h['row'] if h else None,
                            switchLine=switch,actionLine=line,reason=q['reason'],end=q['end'],
                            next=s.get('next'),selfInterrupted=q['nextGate'],changed=q['changed'],
                            pathSamples=act['samples'],openPath=act['openPath'],unreachable=act['unreachable'],
                            resume=next_request(game,rows,intents,line,act) if h else None))
    return dict(game=game['game'],seed=game['seed'],mode=game['mode'],actions=details,
                turnover=turnover(moves,changes), frames=game['terminal']['frame'])


def summarize(games):
    items=[x for g in games for x in g['actions']]
    def reasons(seq):
        return dict(sorted(Counter(x['next'] if x['reason']=='policy_change' else x['reason']
                                   for x in seq).items()))
    held = [x for x in items if x['vetoAt'] is not None]
    resumed = [x['resume'] for x in held if x['resume'] is not None]
    turns = [x for g in games for x in g['turnover']]
    pace = dict(count=len(turns), withinSecond=sum(x['issuedGap'] <= 60 for x in turns),
                teamFrames=sum(g['frames'] for g in games),
                causes=dict(Counter(x['engine'] or x['cause'] for x in turns)))
    return dict(all=reasons(items),afterVeto=reasons(held),
                turnover=pace,
                noNextRequest=len(held)-len(resumed),
                nextBranches=dict(Counter(x['branch'] for x in resumed)),
                received=sum(x['received'] for x in resumed),
                priorInLegal=sum(x['priorInLegal'] is True for x in resumed),
                changed=sum(x['changed'] is True for x in resumed))


def analyze(folder, result):
    games=[]
    for trial in result['windows']:
        archive=folder/('patrol-stability-'+trial['run']+'.zip')
        with ZipFile(archive) as z:
            for slot in 'ab':
                data=z.read('evidence/run/output/'+slot+'/capture/runtime.jsonl')
                runtime=list(map(json.loads,data.splitlines()))
                for g in trial['games']:
                    if g['slot']==slot:
                        path='evidence/run/output/'+slot+'/capture/intent'+str(g['index'])+'.jsonl'
                        games.append(attribute(g,runtime,list(map(json.loads,z.read(path).splitlines()))))
    return dict(schema='patrol-switches/1',games=games,postHoc=True,
                counts={m:summarize([g for g in games if g['mode']==m]) for m in ('open','guarded')})


if __name__=='__main__':
    d=Path(sys.argv[1])
    sys.stdout.buffer.write(dump(analyze(d,json.loads((d/'report.json').read_bytes()))))
