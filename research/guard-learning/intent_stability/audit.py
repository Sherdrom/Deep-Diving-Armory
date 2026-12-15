"""Second, read-only audit. Replay the raw calls, closures and physical events with the parent math."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from layout import PLAN as W1_PLAN, RUNS as W1_RUNS

BASE = HERE.parent/'intent_control'
MATRIX = json.loads((HERE/'matrix.json').read_bytes())
PINS = json.loads((HERE/'dependencies.json').read_bytes())
DESIGN = sha256((HERE/'PLAN.md').read_bytes()).hexdigest()
# The stopped pair and cancelled swap cannot enter any measurement.
ACCEPTED = list(MATRIX.items())[:2] + list(W1_RUNS.items())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def source(name, changes):
    data = (BASE/name).read_bytes()
    require(sha256(data).hexdigest()==PINS['intent_control/'+name], 'audit base '+name)
    s = data.decode()
    for a, b in changes:
        require(s.count(a)==1, 'ambiguous audit adapter '+a)
        s=s.replace(a,b)
    return s


def module(name, code, **initial):
    state=dict(initial, __name__=name, __file__=str(BASE/name))
    exec(compile(code, str(BASE/name), 'exec'),state)
    return SimpleNamespace(**state)


# Index by actual actor and rank line. The signed reader instead follows prior wire hashes.
TRACE=module('intent_trace.py',source('intent_trace.py',[
    ("'patrol-intent-gate/1'", "'patrol-intent-stability/1'"),
    ('    counts = collections.Counter()', '''    counts = collections.Counter()
    last = {}
    require(mode in ("guarded","open"),"unknown mode")'''),
    ("        applied = suggested and mode == 'active'", """        prior = last.get(seat)
        protected = bool(prior and prior['byPolicy'])
        veto = mode=='guarded' and suggested and protected
        require(row['protectedRank'] is protected and row['veto'] is veto, 'incorrect rank history')
        applied = suggested and not veto"""),
    ('suggested=suggested, applied=applied, goal=', 'suggested=suggested, protectedRank=protected, veto=veto, applied=applied, goal='),
    ("            line, rank = single(ranked)", """            line, rank = single(ranked)
            last[seat] = dict(byPolicy=not forced, rank=line, seq=rank['seq'])"""),
    ('        if ok:\n            key =',"""        if veto:
            require(prior and prior['seq']==row['activeSeq'] and not ranked and row['options']==0
                    and row['goal']==row['oldGoal'] and not any(r['channel'] in ('execution','actions')
                    for _,r in block), 'veto changed the execution')
        if ok:
            key =""")]))


def reader(seeds, design=DESIGN):
    text=source('report.py',[
        ("sys.path.insert(0, str(Path(__file__).resolve().parent))\nfrom intent_trace import follow_actions, forward_checks, require, single",
         "follow_actions, forward_checks, require, single = trace.follow_actions, trace.forward_checks, trace.require, trace.single"),
        ("SEEDS = [27255, 27262]", 'SEEDS = '+repr(seeds)),
        ("'patrol-intent-audit/1'", "'patrol-stability-audit/1'"),
        ("'suggested','applied','score'", "'suggested','applied','score','protectedRank','veto'"),
        ("r['study']['active']==active", "r['study']['active']==r['study']['guarded']==active and r['study']['stability']==stability_digest"),
        ("mode = 'active' if slot==active else 'shadow'", "mode = 'guarded' if slot==active else 'open'"),
        ('    n = sum(q[', '    annotate(choices,rows,rt,mode)\n    n = sum(q['),
        ("terminal=t, choices=choices,", """terminal=t, choices=choices, branch=dict(Counter(row['branch'] for row in rows)),
                reasons=info['reasons'],""")])
    return module('report.py', text[:text.index('def report(first,')],trace=TRACE,
                  stability_digest=design,annotate=annotate)


def annotate(choices,rows,runtime,mode):
    """Follow the saved ticket after a veto. Classify only observed actions through its real end."""
    actions = TRACE.index_unique(((line,row['data']) for line,row in runtime if row['channel']=='actions'),
                                 lambda pair:(pair[1]['actor'],pair[1]['seq']))
    parents = {}
    for q in choices:
        k=q['seat'],q['old']
        require(q['protectedRank'] is (k in parents), 'ticket ancestry')
        if q['protectedRank']:
            p=parents[k]
            require(p['goal']==q['oldGoal'] and p['nextGate'] is q['applied'] and
                    p['frame']<=q['frame']<=p['end'], 'ticket continuity')
        if q['veto']:
            line,act=actions[k]
            require(mode=='guarded' and p['close']==line>q['returned'] and act['target']==q['goal']
                    and not p['nextGate'] and act['end']>=q['frame'], 'veto did not preserve action')
            q['preserved']=dict(row=p['row'],goal=p['goal'],rank=p['rank'],issued=p['issued'],close=line,
                                reason=act['reason'],outcome=act['outcome'],end=act['end'],
                                moreFrames=act['end']-q['frame'],delivered=p['delivered'])
        if q['applied']:
            key=q['seat'],q['new']
            require(key not in parents and (mode=='open' or not q['protectedRank']), 'repeated reassignment')
            parents[key]=q
    require(len(rows)==sum(row['channel']=='return' for _,row in runtime),'unread decisions')


def counts(items):
    return dict(sorted(Counter(items).items()))


def metrics(games):
    result=reader([]).totals(games)
    calls=[q for g in games for q in g['choices']]
    vetoes=[q['preserved'] for q in calls if q['veto']]
    chosen=[q for q in calls if q['applied']]
    result.update(vetoes=len(vetoes),protectedOpportunities=sum(q['protectedRank'] for q in calls),
                  noOpportunity=sum(not g['choices'] for g in games),
                  preserved=counts(v['reason'] for v in vetoes),
                  longest=max(g['chains']['longestObserved'] for g in games),
                  entered=sum(q['outcome']=='completed' for q in chosen),
                  deadlines=sum(q['reason']=='native_deadline' for q in chosen),
                  allRanks=sum(g['ranks'] for g in games),
                  frames=sum(g['terminal']['frame'] for g in games))
    require(result['applied']+result['vetoes']==result['suggested'], 'lost suggestion')
    return result


def audit(index, path, pin):
    require(1<=index<=len(ACCEPTED),'window number')
    name,case=ACCEPTED[index-1]
    require(case['window']==1+(index-1)%2,'window order')
    design=DESIGN if index<=2 else W1_PLAN
    data=reader(case['seeds'],design).archive(path,pin,case['guarded'])
    require(data['run']==name and len({g['game'] for g in data['games']})==4, 'window mismatch')
    data['counts']={m:metrics([g for g in data['games'] if g['mode']==m]) for m in ('open','guarded')}
    return data


def compare(games):
    groups={m:[g for g in games if g['mode']==m] for m in ('open','guarded')}
    a,b=[metrics(games) for games in groups.values()]
    require(b['interruptedByGate']==0 and b['longest']<=1, 'protected repeat')
    active = a['interruptedByGate']>0 and b['applied']>0 and b['vetoes']>0
    return dict(open=a,guarded=b,exposure='CONTROL_ONLY' if active else 'NO_EXPOSURE')


def report(paths):
    require(len(paths)==len(ACCEPTED)==4, 'incomplete comparison')
    trials=[audit(i+1,path,pin) for i,(path,pin) in enumerate(paths)]
    all_games=[g for trial in trials for g in trial['games']]
    require(len({g['game'] for g in all_games})==16,'duplicate episodes')
    groups={m:[g for g in all_games if g['mode']==m] for m in ('open','guarded')}
    return dict(schema='patrol-stability-report/1',windows=trials,
                original=dict(status='STOP',acceptedOnly=compare(all_games[:8]),
                              stopped=list(MATRIX)[2],cancelled=list(MATRIX)[3]),
                w1=compare(all_games[8:]),descriptive={k:metrics(g) for k,g in groups.items()},
                bySeed={str(n):{m:metrics([g for g in games if g['seed']==n]) for m,games in groups.items()}
                        for n in sorted(set(g['seed'] for g in all_games))},
                sameRandomStream=False, training=False, promotion=False, holdout=False,
                maxError=max(g['error'] for g in all_games))


def dump(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==3:
        result=audit(int(args[0]),Path(args[1]),args[2])
    else:
        require(len(args)==8,'give an index, archive and SHA, or four archive/SHA pairs')
        result=report(list(zip(args[::2],args[1::2])))
    sys.stdout.buffer.write(dump(result))
