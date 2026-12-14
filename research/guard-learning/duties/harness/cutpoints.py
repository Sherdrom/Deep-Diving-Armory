"""Bounded existence proofs only. No deployable policy or labels."""
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import return_policy as r
from harness.return_policy import a,read,sha,digest,encode,require,l,im,pre,old,SIDES,RUN,SEEK,OTHER
duel = a.duel
ZIP = im.STORE/'return-policy-20261214-rR22UYd8.zip'
ARCHIVE = 'aee448f396887f7b9189748c4b8895055b045a8b7120b6bf65110e022f1ee72d'
SEAL = 'f3247dc50ba01c85b27c9d32ce0cf59f3949dc17aa50f2e643437e648d705328'
HEAD = '592b8e20fb63d7bf637e17a27174d92d9f73ba05975b3fdc6001a46eeade1264'
EXCLUDED = '5147abde57e6060a2853a0bce361bc5df1388d7c2ee226bff1353b3774494bf0'
LIMITS = (20000,10000)
CAP = 1650000


def archives():
    require(digest(ZIP.read_bytes())==ARCHIVE and digest(r.h.ZIP69.read_bytes())==r.h.ARCHIVE69,'Archive digest')
    with TemporaryDirectory() as tmp,ZipFile(r.h.ZIP69) as z:
        root = Path(tmp)
        z.extractall(root)
        trusted = r.v.reenter(root,digest(z.read('sealed.sha256')),im.HEAD)
        state = read(root/'experiment/commit/main/current.json')
        require(trusted['state']==sha(state)==im.STATE,'State mismatch')
    with TemporaryDirectory() as tmp,ZipFile(ZIP) as z:
        root = Path(tmp)
        z.extractall(root)
        src,plan,merged = r.inputs(root,SEAL)
        dest = root/'experiment'
        require(src['state']==state and not plan['literal'] and sha(merged)==EXCLUDED,'Source mismatch')
        rec,tables = r.receipt(dest,SEAL,src,plan,merged)
        require(sha(rec)==HEAD and rec==read(dest/'receipt.json') and rec['no_nomination']==list(SIDES)
                and rec['excluded']==EXCLUDED and len(merged)==len(set(merged.values()))==1664
                and [len(tables[k]) for k in ('retired','reserved','unused')]==[1536,32,96]
                and all(t==read(dest/(k+'.json')) for k,t in tables.items()),'Bad receipt or consumption')
        folder = dest/'train/main'
        proof = r.inspect_track(folder,src,plan,'train',plan['graphs'],{})
        require(proof==r.pair(dest/'train') and proof['actions']==10102 and proof['runs']==752
                and proof['logical']==2304 and proof['reused']==1552,'Unverified training')
        rows = old.log_rows(folder/'games.jsonl')
    return src,plan,rows,proof


def tape(side,stream):
    rng = Random(stream+('/s' if side==RUN else '/r'))
    return [rng.random() for _ in range(12)]


def inputs():
    src,plan,rows,proof = archives()
    graphs = {g['name']:g for g in plan['graphs']}
    cases,positives = [],[]
    coverage = {s:Counter() for s in SIDES}
    for line,record in enumerate(rows,1):
        side,fam,name,start,stream,key = record['slot']
        j = int(side==RUN)
        g = graphs[name]
        b = a.sg.board(g['n'],g['edges'])
        score,path = record['games'][0]
        k = next((t for t in range(3,len(path)) if path[t-1][j]==path[t-3][j]
                  and len(b.links[path[t-1][j]])>=2),None)
        require(k==record['trigger'],'Trigger mismatch')
        if not k:
            continue
        outcome = pre.terminal(b.links,start,path)
        original = duel.referee(b,tuple(start),path)
        label = 'win' if outcome==side else 'draw' if outcome=='draw' else 'loss'
        meta = dict(line=line,side=side,family=fam,graph=name,opponent=key,stream=stream,start=start,
                    k=k,remaining=13-k,result=label,terminal=original,prefix=path[:k])
        if label=='win':
            positives.append(dict(**meta,trace=path))
            continue
        require(record['index']==list(range(9)),'Short trigger row')
        options = list(b.links[path[k-1][j]])
        tried = sorted({p[k][j] for score,p in record['games']})
        own,foe = path[k-1][j],path[k-1][1-j]
        y = path[k][1-j]
        require(all(p[:k]==path[:k] and p[k][1-j]==y for _,p in record['games']),'Root alignment')
        # Read-only one-turn check from the recorded other movement. No tree expansion.
        meets = {x for x in options if x==y or (foe==x and y==own)}
        instant = meets if side==SEEK else ({start[2]} & set(options))-meets
        meta.update(legal=options,tried=tried,untried=sorted(set(options)-set(tried)),immediate=sorted(instant))
        coverage[side].update({label:1,'tried':len(tried),'legal':len(options),'instant':len(instant)})
        other = l.policy(src['state'],OTHER[side],key)
        require((side==RUN and other.version in ('scan/1','intercept/1')) or
                (side==SEEK and key==src['state']['pointers'][RUN] and key.startswith('de4238d0')),'Unexpected opponent')
        cases.append((meta,b,other))
    require(len(cases)==55 and Counter(x['side'] for x in positives)=={RUN:4,SEEK:3} and
            coverage[RUN]==dict(draw=19,loss=13,tried=94,legal=128,instant=0) and
            coverage[SEEK]==dict(draw=21,loss=2,tried=75,legal=99,instant=0),'Recorded diagnostics')
    info = dict(archive=ARCHIVE,seal=SEAL,receipt=HEAD,archive69=r.h.ARCHIVE69,receipt69=im.HEAD,
                state=im.STATE,excluded=EXCLUDED,verified=proof,positives=positives,coverage=coverage,
                cases=[m for m,_,_ in cases],limits=LIMITS,total=CAP)
    return info,cases


def key_for(side,own,trail):
    # The two verified seeker opponents only read the current room from their trail.
    return (own,len(trail),trail[-1]) if side==RUN else (own,trail)


def terminal(s,f,ns,nf,goal,t):
    if ns==nf:
        return 'meet'
    if (s,f)==(nf,ns):
        return 'swap'
    if nf==goal:
        return 'escape'
    if t==12:
        return 'timeout'
    return None


def solve(meta,b,opponent,limits=LIMITS):
    """Postorder DAG. Only closed negative states can be referenced again."""
    require(all(0<=x<=cap for x,cap in zip(limits,LIMITS)) and len(limits)==2,'Budget')
    side,k,goal = meta['side'],meta['k'],meta['start'][2]
    j = int(side==RUN)
    draws = tape(side,meta['stream'])
    nodes,closed,cuts = [],{},[]
    remaining = limits[0]

    def visit(pos,trail,priority=None):
        nonlocal remaining
        key = key_for(side,pos,trail)
        if key in closed:
            return closed[key],'no',[]
        if remaining==0:
            return 'cut','unknown',[]
        t = len(trail)
        view = duel.observe(b,trail,pos,goal)
        y = opponent.choose(b,view,draws[t-1])
        require(type(y) is int and y in view.legal,'Illegal counterfactual response')
        legal = b.links[pos]
        if priority is not None:
            legal = sorted(legal,key=lambda x:(x not in priority,x))
        state,win,edges = 'no',[],[]
        for x in legal:
            if not remaining:
                state = 'unknown'
                break
            remaining -= 1
            s,f,ns,nf = (trail[-1],pos,y,x) if j else (pos,trail[-1],x,y)
            dst = terminal(s,f,ns,nf,goal,t)
            if dst is None:
                dst,state,suffix = visit(x,trail+(y,))
            else:
                good = dst=='escape' if j else dst in ('meet','swap')
                state,suffix = ('yes' if good else 'no'),[]
            edges.append([x,dst])
            if state=='yes':
                win = [[ns,nf]]+suffix
            if state!='no':
                break
        idx = len(nodes)
        nodes.append([pos,list(trail),y,edges])
        if state=='no':
            closed[key] = idx
        return idx,state,win

    for t in range(k,0,-1):
        if t==k-1:
            remaining = limits[1]
        prefix = meta['prefix'][:t]
        begin,budget = len(nodes),remaining
        root,status,path = visit(prefix[-1][j],tuple(p[1-j] for p in prefix),meta['tried'] if t==k else None)
        uses = [dst for _,_,_,edges in nodes[begin:] for x,dst in edges if type(dst) is int]
        cut = dict(t=t,root=root,status=status,edges=budget-remaining,expanded=len(nodes)-begin,
                   reuse=len(uses)-max(0,len(nodes)-begin-1),cross=sum(i<begin for i in uses))
        if path:
            cut['witness'] = prefix+path
        cuts.append(cut)
        if status!='no':
            break
    return dict(line=meta['line'],nodes=nodes,cuts=cuts)


def search(root,cases):
    exp = root/'evidence'
    exp.mkdir()
    spent = 0
    for meta,b,opponent in cases:
        require(spent+sum(LIMITS)<=CAP,'Global limit')
        proof = solve(meta,b,opponent)
        spent += sum(c['edges'] for c in proof['cuts'])
        l.write(exp,str(meta['line'])+'.json',proof)
    return spent


def guard():
    old.guard()
    prev = sys.getprofile()
    blocked = {solve.__code__,search.__code__,r.training.__code__,r.play.__code__,r.evaluate.__code__,r.generate.__code__}
    def deny(frame,event,arg):
        if event=='call' and frame.f_code in blocked:
            raise ValueError('Read-only proofs only')
        prev(frame,event,arg)
    sys.setprofile(deny)


def main(root,key,mode):
    from harness import cutpoint_audit as audit
    if mode=='verify' or mode=='inspect':
        guard()
    else:
        old.guard()
    require(mode in ('run','verify','inspect') and digest((root/'design.sha256').read_bytes())==key,'Wrong seal')
    im.design(root)
    info,cases = inputs()
    require(encode(info)==(root/'inputs.json').read_bytes(),'Input drift')
    if mode=='run':
        require(not any((root/n).exists() for n in ['STOP.json','evidence','receipt.json']),'No retry')
        try:
            spent = search(root,cases)
            check = json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.cutpoints',str(root),key,'inspect']))
            require(check['edges']==spent<=CAP,'Budget disagreement')
            l.write(root,'receipt.json',check)
            return sha(check)
        except Exception as exc:
            l.write(root,'STOP.json',dict(error=str(exc),sealed=key))
            raise
    require(not (root/'STOP.json').exists(),'Stopped')
    summary,proofs = audit.verify(root,cases)
    receipt = dict(seal=key,inputs=sha(info),proofs=proofs,summary=sha(summary),edges=summary['edges'],
                   ledger=EXCLUDED,games=0,training=0,new_graphs=0,league_writes=0)
    if mode=='inspect':
        l.write(root,'summary.json',summary)
        return receipt
    require(encode(summary)==(root/'summary.json').read_bytes() and
            encode(receipt)==(root/'receipt.json').read_bytes(),'Receipt disagreement')
    return dict(receipt=sha(receipt),edges_checked=summary['edges'],searches=0,games=0,training=0,
                bounds={s:summary['sides'][s]['all']['bounds'] for s in SIDES})


if __name__=='__main__':
    print(json.dumps(main(Path(sys.argv[1]),*sys.argv[2:])))
