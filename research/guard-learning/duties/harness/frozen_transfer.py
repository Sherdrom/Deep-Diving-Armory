"""Fixed R72 readouts on a new panel. The old experiment remains stopped."""
from itertools import combinations
from pathlib import Path
from random import Random
import json
import subprocess
import sys

from harness import transfer_audit as audit, paired_update as u, report_preflight as pre
from harness.paired_update import a,b,d,l,sha,read,require,encode,digest,SEEDS,SIDES,OTHER,TRACKS
from harness.named_report import Evidence,Slot,Entry

SOURCE = '311f001903a8afdf0bcea246673bb719616100daa75ae6f12664af3178caca6c'


def child(mode,*args):
    data = subprocess.check_output([sys.executable,'-B','-m','harness.frozen_transfer',mode,*map(str,args)])
    return json.loads(data)


def check_source():
    source = child('import')
    require(sha(source)==SOURCE,'Changed independent reconstruction')
    return source


def make_panel(blocked):
    seen = set(blocked.values())
    graphs = []
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r73/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'73010/{name}/{attempt}')
                tree = {(rng.randrange(1,j),j) for j in range(2,n+1)}
                pool = sorted(set(combinations(range(1,n+1),2))-tree)
                extra = 2 if family=='two_cycles' else n//2
                edges = sorted(tree.union(rng.sample(pool,extra)))
                g = dict(name=name,family=family,n=n,edges=edges,attempt=attempt)
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('Cell exhausted')
            start, = a.duel.openings(a.sg.board(n,edges),'73011/'+name,1)
            graphs.append(dict(**g,signature=sig,start=start,streams=[f'73013/{len(graphs)}/{r}' for r in range(2)]))
    return graphs


def literals():
    board = pre.fixture()['board']
    return [dict(**board,name=f'literal/{family}/{n}',family=family,streams=['0','1'])
            for family in a.sg.FAMILIES for n in range(32,48)]


def prepare(root,fixture):
    require(not (root/'plan.json').exists() and not (root/'experiment').exists(),'No repeat')
    source = check_source()
    if fixture:
        audit.guard()
        graphs = literals()
        exclusion,attempts = None,0
    else:
        check_design(root)
        blocked = {k:v for table in source['tables'].values() for k,v in table.items()}
        graphs = make_panel(blocked)
        exclusion = sha(l.extend(blocked,graphs))
        attempts = sum(g['attempt']+1 for g in graphs)
    plan = dict(fixture=fixture,source=SOURCE,graphs=graphs,excluded=exclusion,attempts=attempts,
                seed=72030,order=u.ORDER,comparisons=['G-B','G-Z','B-Z'],roles=source['opponents']['test'])
    l.write(root,'source.json',source)
    l.write(root,'plan.json',plan)


def check_design(root):
    for line in (root/'design.sha256').read_text().splitlines():
        h,name = line.split()
        require(digest((root/name).read_bytes())==h,'Design drift')
    d.c.sources((root/'source.sha256').read_bytes())


def inputs(root,seal):
    plan,source = read(root/'plan.json'),read(root/'source.json')
    require(sha(source)==plan['source']==SOURCE and plan['roles']==source['opponents']['test']
            and plan['seed']==u.BOOT==72030 and plan['comparisons']==list(u.PAIRS)
            and plan['order']=={k:list(v) for k,v in u.ORDER.items()},'Source or design mismatch')
    if seal=='fixture':
        audit.guard()
        require(plan['fixture'] is True and plan['graphs']==literals(),'No games in process fixture')
    else:
        require(plan['fixture'] is False and digest((root/'sealed.sha256').read_bytes())==seal,'Wrong seal')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Plan drift')
        check_design(root)
        base = {k:v for table in source['tables'].values() for k,v in table.items()}
        require(sha(base)==audit.PRIOR and sha(l.extend(base,plan['graphs']))==plan['excluded']
                and plan['attempts']==sum(g['attempt']+1 for g in plan['graphs'])<=128,'Graph ledger')
        for j,g in enumerate(plan['graphs']):
            board = a.sg.board(g['n'],g['edges'])
            s,r,goal = g['start']
            require(g['name']==f"r73/{g['family']}/{g['n']}" and g['n']==32+j%16 and g['attempt'] in range(4)
                    and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2)
                    and g['streams']==[f'73013/{j}/{i}' for i in range(2)] and 2<=board.distance[s][r]<=6
                    and 3<=board.distance[r][goal]<=6 and abs(board.distance[r][goal]-board.distance[s][goal])<=1,
                    'Graph, opening or stream mismatch')
    return plan,source


def evaluate(folder,plan,source):
    bank = source['models']
    roster = source['opponents']
    graphs = {g['name']:g for g in plan['graphs']}
    def run_checked(readers):
        require(tuple(readers)==SEEDS,'Missing bound report')
        probes = {s:pre.probe(c.engine.book) for s,c in readers.items()}
        canary = u.summarize({s:c(probes[s])['contrasts'] for s,c in readers.items()},bank,2304)
        require([canary['combined'][k]['net'] for k in u.PAIRS]==[576,512,-64],'Incorrect aggregate direction')
        l.write(folder,'bindings.json',source['directory'])
        rows = {s:[] for s in SEEDS}
        cache = {}
        logical = 0
        with (folder/'opened.jsonl').open('xb') as opened, (folder/'matches.jsonl').open('xb') as tape, \
             (folder/'index.jsonl').open('xb') as index:
            for j,g in enumerate(plan['graphs']):
                board = a.sg.board(g['n'],g['edges'])
                if not plan['fixture']:
                    opened.write(encode([g['name'],g['signature']]))
                    opened.flush()
                for seed,checked in readers.items():
                    for panel in checked.engine.book.panels:
                        side,foe = panel.side,OTHER[panel.side]
                        for stream in g['streams']:
                            for key in panel.opponents:
                                slot = Slot(side,g['family'],g['name'],tuple(g['start']),stream,key)
                                rival = l.policy(roster,foe,key)
                                ids,entries = {},[]
                                for ix,col in enumerate(panel.columns):
                                    require(logical<3072,'Logical cap')
                                    logical += 1
                                    spec = dict(side=side,graph=g['name'],start=g['start'],stream=stream,
                                                content=col.content,opponent=u.execution(foe,roster['models'][foe][key]))
                                    token = sha(spec)
                                    if token not in cache:
                                        require(len(cache)<2304,'Physical cap')
                                        if plan['fixture']:
                                            pos = (128*SIDES.index(side)+4*j+2*int(stream)+panel.opponents.index(key))
                                            game = probes[seed].rows[pos][1][ix].game
                                        else:
                                            actor = b.actor(bank[col.source],col.source)
                                            game = a.gen.game(board,slot.start,*d.matchup(side,actor,rival),stream)
                                        tape.write(encode(dict(**spec,game=game)))
                                        cache[token] = len(cache),game
                                    idx,game = cache[token]
                                    ids[col.name] = idx
                                    entries.append(Entry(col.source,col.content,str(idx),game))
                                index.write(encode(dict(side=side,seed=seed,graph=g['name'],stream=stream,foe=key,ids=ids)))
                                rows[seed].append((slot,tuple(entries)))
        require(logical==3072 and len(cache)==2304,'Unexpected physical or logical count')
        results = {s:readers[s](Evidence(graphs,tuple(x for x,_ in rows[s]),tuple(rows[s])))['contrasts']
                   for s in SEEDS}
        report = u.summarize(results,bank,len(cache))
        report['budget'] = dict(training=0,logical=logical,opened=len(cache),reused=logical-len(cache))
        if plan['fixture']:
            require(report['combined']==canary['combined'],'Fixture execution drift')
        else:
            for k,ledger in source['tables'].items():
                l.write(folder,k+'.json',l.extend(ledger,plan['graphs']) if k=='retired' else ledger)
        l.write(folder,'report.json',report)
        return sha(report)
    return u.bound(dict(source=roster),bank,source['directory'],run_checked)


def agree(dest,proofs):
    require(proofs[0]==proofs[1],'Independent proofs disagree')
    first,second = [dest/t for t in TRACKS]
    require({p.name for p in first.iterdir()}=={p.name for p in second.iterdir()} and
            all(p.read_bytes()==(second/p.name).read_bytes() for p in first.iterdir()),'Replica drift')
    return proofs[0]


def experiment(root,seal):
    plan,source = inputs(root,seal)
    require(check_source()==source,'Independent training evidence mismatch')
    dest = root/'experiment'
    dest.mkdir()
    proofs = []
    for track in TRACKS:
        (dest/track).mkdir()
        child('evaluate',root,seal,track)
        proofs.append(child('audit',root,seal,track))
    receipt = dict(seal=seal,source=sha(source),proof=agree(dest,proofs),fixture=plan['fixture'])
    l.write(dest,'receipt.json',receipt)
    return sha(receipt)


def verify_bundle(root,seal):
    audit.guard()
    plan,source = inputs(root,seal)
    require(check_source()==source,'Source drift')
    dest = root/'experiment'
    proofs = [audit.check_material(dest/track,plan,source) for track in TRACKS]
    expected = dict(seal=seal,source=sha(source),proof=agree(dest,proofs),fixture=plan['fixture'])
    require(read(dest/'receipt.json')==expected,'Receipt mismatch')
    return dict(matched=True,receipt=sha(expected),fixture=plan['fixture'])


def dispatch(mode,*args):
    if mode=='import':
        return audit.import_records()
    root = Path(args[0])
    if mode in ('prepare','literal'):
        prepare(root,mode=='literal')
        return 'prepared'
    seal = args[1]
    if mode=='verify':
        return verify_bundle(root,seal)
    if mode=='run':
        return experiment(root,seal)
    require(mode in ('evaluate','audit') and args[2] in TRACKS,'Bad command')
    if mode=='audit':
        audit.guard()
    plan,source = inputs(root,seal)
    folder = root/'experiment'/args[2]
    if mode=='audit':
        return audit.check_material(folder,plan,source)
    return evaluate(folder,plan,source)


if __name__=='__main__':
    print(json.dumps(dispatch(*sys.argv[1:]),sort_keys=True))
