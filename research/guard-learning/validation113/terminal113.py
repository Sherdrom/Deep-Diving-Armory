"""Forward prefix reachability. No endpoint, reward or suffix used to prune a live branch."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import (HERE,FILES,PACKS,REV,VERSION,Bundle,BASE107,PIN107,sha,encode,
                      digest,need,strict,store,rpc,probe)
from cases import CASES,EXPECTED_LATCH,unpack,truth


def design():
    return dict(version=VERSION,base=REV,archives={str(n):list(pair) for n,pair in PACKS.items()},
                code={k:sha((HERE/k).read_bytes()) for k in FILES},priorPredicate=PIN107,
                samples='0:30:5400 inclusive. t=0 registered healthy, same PID/roster/clock on all rows.',
                completeControl=['107.27255','107.27262'],
                decision='W iff (entrant dead or down) and last attacker registered hunter. End iff W or entrant dead or both hunters dead or tick=5400.',
                possible='Fresh unconstrained unknown at each short row, no inferred death. Record every first stop reachable by a live prefix plus OPEN if it can continue. No suffix-based pruning.',
                evidence='Full 107 controls are poll evidence only. Missing hunter needs an earlier identified death, exact last state and removal, per-step guard and no replacement. Never grant access to 108/112. Reject entrant gap, reappearance, truncation or conflict.',
                personal='Separate conditional no-respawn rule. Mark dead only at or after real confirmed death of this exact identity. No substitution for unknown fields. Team checked at poll ticks only. Require continuing roster and removal evidence. Do not fill any observations.',
                expected=CASES,latch=EXPECTED_LATCH,scope='read-only; zero authorization',
                limits=dict(records=5,fixtures=24,abstract=144,main=1,review=1))


def cell(row):
    t,a,b,d,u,credit=row
    if credit and (d or u):
        return ['W']
    if d or t==5400 or (a is True and b is True):
        return ['L']
    if a is False or b is False:
        return ['C']
    return ['C','L']


def paths(rows,personal=False):
    answers=[]
    witnesses=[]
    prior=[]
    for row in rows:
        t=row[0]
        opts=cell(row)
        # Personal-stop uses a certified death event in the roster ledger.
        # This is a stop predicate only, never edits the row.
        if personal and opts==['C','L']:
            opts=['L']
        if 'L' in opts or 'W' in opts:
            key=str(t)+('W' if 'W' in opts else 'L')
            answers.append(key)
            witnesses.append(dict(result=key,priorNotBothDeadAt=list(prior),bothDeadRequiredHere=len(opts)>1))
        if 'C' not in opts:
            break
        if 'L' in opts:
            prior.append(t)
    else:
        answers.append('OPEN')
        witnesses.append(dict(result='OPEN',priorNotBothDeadAt=prior,bothDeadRequiredHere=False))
    return answers,witnesses if len(answers)>1 else []


def grade(rows,chain):
    dead=set()
    absent=set()
    for _,a,b,*_ in rows:
        for slot,flag in enumerate((a,b)):
            if flag is None:
                if slot not in dead:
                    return 'NO_PRIOR_DEATH'
                absent.add(slot)
            elif slot in absent:
                return 'REAPPEARANCE'
            elif flag:
                dead.add(slot)
            elif slot in dead:
                return 'REVIVAL'
    if absent and not chain:
        return 'NO_REMOVAL_CHAIN'
    return None


def evaluate(rows,chain,no_respawn):
    ends,proofs=paths(rows)
    failure=grade(rows,chain)
    blanks=[(t,i) for t,a,b,*_ in rows for i,v in enumerate((a,b)) if v is None]
    unique=len(ends)==1 and ends[0]!='OPEN'
    status=failure or ('AMBIGUOUS' if len(ends)>1 else 'UNFINISHED' if not unique else
                       'ROBUST' if blanks else 'FULL')
    candidate=None
    if blanks and not failure and no_respawn:
        candidate=paths(rows,True)[0][0]
    return dict(possible=ends,unique=unique,classification=status,
                firstPairWitnesses=proofs,conditionalNoRespawn=candidate)


def summarize(rows,meta,n):
    need(1<len(rows)<=181 and rows[0]==[0,False,False,False,False,False]
         and [r[0] for r in rows]==list(range(0,len(rows)*30,30)),'grid')
    gaps=[[r[0],s] for r in rows for s,v in enumerate(r[1:3]) if v is None]
    # Minimal role-neutral runs of the five predicate inputs, never a raw trajectory.
    segments=[]
    for t,*v in rows:
        if not segments or segments[-1]['bits']!=v:
            segments.append(dict(first=t,last=t,bits=v))
        else:
            segments[-1]['last']=t
    result=evaluate(rows,n==112,n==112)
    evidenceOK=n!=108 and result['classification'] in ('FULL','ROBUST')
    return dict(**result,segments=segments,points=len(rows),lastSample=rows[-1][0],timeline=digest(rows),
        missing=gaps,fieldsComplete=not gaps,diagnosticEvidence=evidenceOK,
        registeredFullControl=n==107,authorized=False,original={107:'ACCEPTED/development-only',
        108:'PARTIAL/external watch',112:'PARTIAL'}[n],**meta)


def fixtures():
    tests=[]
    for ex in CASES:
        name,_,extra,expected,status=ex
        rows,invalid=unpack(ex)
        if invalid:
            res=dict(possible=None,classification=invalid,unique=None,conditionalNoRespawn=None,
                     firstPairWitnesses=[])
        else:
            res=evaluate(rows,not extra.get('noChain'),not extra.get('respawn'))
        need(res['possible']==expected and res['classification']==status
             and res['conditionalNoRespawn']==EXPECTED_LATCH.get(name),'fixture '+name)
        tests.append(dict(name=name,**res))
    return tests


def run(p):
    check=strict((p/'verified112.json').read_bytes())
    need(check['cmp']==check['verify']==0 and check['stdout'].startswith('754f03c3')
         and check['archive']==PACKS[112][1],'112 verification')
    plan=design()
    need((p/'plan.json').read_bytes()==encode(plan),'plan drift')
    store(p,'primary.lock',dict(plan=digest(plan)))
    results={}
    raw={}
    for n in (107,108,112):
        b=Bundle(n)
        jobs=b.jobs()
        for j in jobs:
            label=str(n)+'.'+str(j['seed'])
            rows,meta=rpc(b,j) if n==107 else probe(b,j)
            results[label]=summarize(rows,meta,n)
        raw[str(n)]=b.members
    table=[dict(cell=list(v),outcomes=cell(v)) for v in truth()]
    cases=fixtures()
    need(len(table)==144 and len(cases)==24 and len(results)==5,'budget')
    before=dict(version=VERSION,records=results,table=table,cases=cases,members=raw)
    store(p,'blind.json',before)
    store(p,'blind.seal',dict(sha=digest(before),plan=digest(plan)))
    print('BLIND',digest(before))


if __name__=='__main__':
    p=Path(sys.argv[2])
    if sys.argv[1]=='seal':
        store(p,'plan.json',design())
        print('SEALED',digest(design()))
    elif sys.argv[1]=='main':
        try:
            run(p)
        except Exception as exc:
            store(p,'first-fault.json',dict(stage='primary',type=type(exc).__name__,reason=str(exc)[:120]))
            raise
    else:raise ValueError('mode')
