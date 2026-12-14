"""Frozen-transfer verification. No phase here can generate games or fit a policy."""
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import sys

from harness import paired_update as u, paired_audit as stats, report_preflight as pre
from harness.paired_update import a,b,d,l,sha,digest,encode,read,require,SEEDS,SIDES,OTHER
from harness.named_report import Slot, Entry, Evidence, Book, Panel, Column

ARCHIVE = '5cc17b12d90bcdf39d8d10cf7849fd9142c917e30eb67704f69fc3add1e5b292'
SEAL = 'f941c81a072238abdd64662fc0242d401fd32c7da6f69c6f43b56df4cb8fa897'
FREEZE = '0f9154e65cd8a4242bb4806d387167036774c73e194ec9ef8d69fde61b700e89'
PRIOR = '04aca4e31c830641a15615d5870984a9bf72c77ba0aef5b775dbca0d2a5aba4c'
ZIP = u.STORE/'paired-update-20261214-I9c9eOXP.zip'


def guard():
    """Reject calls by code identity in this interpreter, without replacing old functions."""
    forbidden = {f.__code__ for f in (u.train,u.update,u.external,u.prepare,u.run,a.gen.game,a.duel.play,
                                      a.duel.openings,a.rg.play,l.play,l.train)}
    def check(frame,event,arg):
        if event=='call' and frame.f_code in forbidden:
            raise RuntimeError('Training and match generation disabled')
    sys.setprofile(check)


def audit_game(game,board,start,side,actor,opponent,stream):
    raw,path = game
    winner = pre.terminal(board.links,start,path)
    players = (opponent,actor) if side=='runners' else (actor,opponent)
    n = d.verify(game,board,tuple(start),*players,stream)
    require(raw=={'seekers':1,'draw':0,'runners':-1}[winner],'Wrong terminal')
    return (0 if winner=='draw' else 1 if winner==side else -1),n


def reconstruct(plan,logs,fits,models):
    """Derive all role ids from signed paths before consulting the supplied version bank."""
    src = plan['source']
    require(len(logs)==72 and len(src['dev'])==16,'Archive coverage')
    boards = {k:a.duel.Board.load(k) for k in a.duel.MAPS}
    bank,rosters = {},{}
    actions = games = zeros = 0
    for j,seed in enumerate(SEEDS):
        rosters[seed] = []
        for ix,side in enumerate(('runners','seekers')):
            rival = OTHER[side]
            foes = [l.policy(src,rival,k) for k in src['train'][side]]
            rows = logs[18*j+9*ix:18*j+9*ix+9]
            rng = Random(seed+'/'+side)
            ws = [[0]*7]
            for _ in range(4):
                v = [rng.randrange(-8,9) for _ in range(7)]
                ws.extend([v,[-e for e in v]])
            require(ws==plan['trials'][seed][side],'Perturbation mismatch')
            scores = []
            for t,(row,w) in enumerate(zip(rows,ws)):
                require((row['seed'],row['side'],row['trial'],row['weights'])==(seed,side,t,w)
                        and len(row['games'])==32,'Bad training assignment')
                model = dict(rules='room-duel/1',side=side,weights=w)
                actor = b.actor(model,sha(model))
                score = 0
                for k,game in enumerate(row['games']):
                    name,start = src['dev'][k//2]
                    stream = f'72012/{seed}/{k//2}'
                    require(plan['streams'][seed][k//2]==stream,'Training stream changed')
                    val,n = audit_game(game,boards[name],start,side,actor,foes[k%2],stream)
                    score += val
                    games += 1
                    actions += n
                    if not any(w):
                        zeros += n//2
                scores.append(score)
            first = scores.index(max(scores))
            full = [sum(s*w[i] for s,w in zip(scores,ws)) for i in range(7)]
            parts = []
            for t in (1,3,5,7):
                gap = scores[t]-scores[t+1]
                parts.append(dict(gap=gap,vector=[gap*x for x in ws[t]]))
            fit = dict(scores=scores,best=first,parts=parts,records=list(map(sha,rows)),plan=sha(plan))
            require(fit==fits[seed][side] and full not in ws,'Arithmetic, provenance or candidate mismatch')
            for tag,weights in [('Z',ws[0]),('B',ws[first]),('G',full)]:
                m = dict(method=tag,side=side,rules='room-duel/1',seed=seed,weights=weights,fit=sha(fit))
                key = sha(m)
                bank[key] = m
                rosters[seed].append([side,tag,key,stats.identity(side,m)])
    require(encode(bank)==encode(models) and len(bank)==24 and games==2304,'Wrong frozen models')
    return rosters,dict(games=games,actions=actions,zero_actions=zeros,first=sha(logs[0]))


def import_records():
    guard()
    require(digest(ZIP.read_bytes())==ARCHIVE,'Unexpected R72 ZIP')
    with ZipFile(ZIP) as z, TemporaryDirectory() as tmp:
        for line in z.read('SHA256SUMS').decode().splitlines():
            h,name = line.split(maxsplit=1)
            require(digest(z.read(name))==h,'Archive changed')
        z.extractall(tmp)
        root = Path(tmp)
        original,prior = u.sealed(root,SEAL)  # also checks R69 receipt, R71 source and R70 ledgers only
        stop = read(root/'stop.json')
        folder = root/'experiment/main'
        require(stop['status']=='STOP' and stop['external']==stop['replay']==0
                and stop['freeze']==u.frozen(folder)==FREEZE and {p.name for p in folder.parent.iterdir()}=={'main'}
                and {p.name for p in folder.iterdir()}=={'training.jsonl','fits.json','models.json','preflight.json'}
                and 'verify() takes 2 positional arguments but 7 were given' in (root/'execution.log').read_text(),
                'Not the frozen pre-test STOP')
        tables = {k:read(root/'accounting'/(k+'.json')) for k in ('retired','reserved','unused')}
        prior['unused'] = l.extend(prior['unused'],original['graphs'])
        joint = {k:v for t in tables.values() for k,v in t.items()}
        require(prior==tables and [len(t) for t in tables.values()]==[1248,32,96]
                and len(joint)==len(set(joint.values()))==1376 and sha(joint)==PRIOR,'Accounting drift')
        models = read(folder/'models.json')
        directory,counts = reconstruct(original,stats.rows(folder/'training.jsonl'),read(folder/'fits.json'),models)
        src = original['source']
        expected = {'runners':['b3537c9b','492d41d7'],'seekers':['26528c14','640f6554']}
        require(all([k[:8] for k in src['test'][side]]==expected[side] for side in SIDES),'Wrong roster')
        return dict(archive=ARCHIVE,seal=SEAL,freeze=FREEZE,plan=sha(original),receipt=src['receipt'],
                    current=src['current'],models=models,directory=directory,checked=counts,tables=tables,
                    opponents=dict(test=src['test'],models={s:{k:src['models'][s][k] for k in src['test'][OTHER[s]]}
                                                            for s in SIDES}))


def inspect_paths(folder,plan,source):
    versions = source['models']
    rivals = source['opponents']
    dummy = plan['fixture']
    graphs = {g['name']:g for g in plan['graphs']}
    boards = {k:a.sg.board(g['n'],g['edges']) for k,g in graphs.items()}
    games = stats.rows(folder/'matches.jsonl')
    refs = stats.rows(folder/'index.jsonl')
    require(len(refs)==1024 and len(games)<=2304,'External budget')
    physical,lookup,values = {},{},{}
    actions = 0
    for index,row in enumerate(games):
        side,name,stream = row['side'],row['graph'],row['stream']
        foe = OTHER[side]
        key = (side,name,stream,row['content'],row['opponent'])
        require(key not in physical and row['start']==graphs[name]['start'],'Repeat or wrong opening')
        physical[key] = index
        if dummy:
            winner = pre.terminal(boards[name].links,row['start'],row['game'][1])
            values[index] = 0 if winner=='draw' else 1 if winner==side else -1
        else:
            rival, = [k for k in rivals['test'][side] if stats.identity(foe,rivals['models'][foe][k])==row['opponent']]
            k = next(k for k,m in versions.items() if m['side']==side and stats.identity(side,m)==row['content'])
            values[index],n = audit_game(row['game'],boards[name],row['start'],side,b.actor(versions[k],k),
                                          l.policy(rivals,foe,rival),stream)
            actions += n
    for ref in refs:
        key = tuple(ref[k] for k in ('side','seed','graph','foe','stream'))
        require(key not in lookup and set(ref['ids'])=={'Z','B','G'},'Repeated or malformed reference')
        lookup[key] = ref['ids']
    used,zero = set(),set()
    matrices,observed = {},{}
    for seed in SEEDS:
        rows,panels = [],[]
        for side in SIDES:
            foe = OTHER[side]
            roster = {tag:(k,c) for s,tag,k,c in source['directory'][seed] if s==side}
            panels.append(Panel(side,tuple(Column(tag,*roster[tag]) for tag in ('Z','G','B')),
                                tuple(rivals['test'][side])))
            for g in plan['graphs']:
                for rival in rivals['test'][side]:
                    for stream in g['streams']:
                        ids = lookup[side,seed,g['name'],rival,stream]
                        slot = Slot(side,g['family'],g['name'],tuple(g['start']),stream,rival)
                        cells,entries = {},[]
                        for tag in ('Z','G','B'):
                            index = ids[tag]
                            origin,content = roster[tag]
                            other = stats.identity(foe,rivals['models'][foe][rival])
                            require(type(index) is int and index==physical[side,g['name'],stream,content,other],
                                    'Reused mismatched execution')
                            used.add(index)
                            if tag=='Z':
                                zero.add(index)
                            path = games[index]['game']
                            cells[tag] = values[index],path[1]
                            entries.append(Entry(origin,content,str(index),path))
                        rows.append((slot,tuple(entries)))
                        observed[seed,slot] = cells
        matrices[seed] = pre.independent(Book('contrasts','Z','G','B',tuple(panels),72030),
                                         Evidence(graphs,tuple(x for x,_ in rows),tuple(rows)))['contrasts']
    require(len(zero)==256 and len(used)==len(games) and len(observed)==1024,'Coverage or cache drift')
    return matrices,stats.independent(observed),len(games),actions


def check_material(folder,plan,source):
    require(read(folder/'bindings.json')==source['directory'],'Roster drift')
    by_seed,combined,count,actions = inspect_paths(folder,plan,source)
    gate = dict(interval=combined['G-B']['interval'][0]>0,
                seeds=sum(sum(by_seed[s]['G-B']['blocks'])>0 for s in SEEDS)>=3)
    same = {}
    for side in SIDES:
        total = combined['G-B']['sides'][side]['strata']['total']
        gate[side+'_net'] = total['target']['net']>=total['base']['net']
        gate[side+'_wins'] = total['target']['wins']>=total['base']['wins']
        gate[side+'_zero'] = combined['G-Z']['sides'][side]['net']>0
    for seed in SEEDS:
        same[seed] = {}
        for side in SIDES:
            ids = {tag:c for s,tag,_,c in source['directory'][seed] if s==side}
            same[seed][side] = {k:ids[k[0]]==ids[k[2]] for k in ('G-B','G-Z','B-Z')}
    expected = dict(by_seed=by_seed,combined=combined,identical=same,gates=gate,support=all(gate.values()),
                    budget=dict(training=0,logical=3072,opened=count,reused=3072-count))
    require(encode(expected)==(folder/'report.json').read_bytes(),'Raw results disagree with the named report')
    if not plan['fixture']:
        require(stats.rows(folder/'opened.jsonl')==[[g['name'],g['signature']] for g in plan['graphs']],
                'Exposure mismatch')
        for k,base in source['tables'].items():
            value = l.extend(base,plan['graphs']) if k=='retired' else base
            require(read(folder/(k+'.json'))==value,'Ledger mismatch')
    return dict(actions=actions,models=sha(source['models']),plan=sha(plan),files=a.hashes(folder))
