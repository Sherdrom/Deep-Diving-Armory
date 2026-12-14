"""Independent prefix scorer: only original, digest-bound wing definitions and development rows."""
import ast
from collections import Counter
from functools import lru_cache
import gzip
from itertools import product
import json
from pathlib import Path
import random
import re
import sys
from types import SimpleNamespace,FunctionType
from xml.etree import ElementTree
from zipfile import ZipFile

from harness import native, maps, pair_budget as pb
from patrol import handoff, route_native
from harness.wing_increment import BUILD,TRAIN,WEIGHTS,digest,key,encode,need

DEFINITIONS = dict(trial='89f4be10c41f1c9fe475142f603bd57a7119b23176e0d5e948b1d71b5877aab3',
                   matches='ed4562fa253e8a269125cfc144e2bedb6bbdf98e3d70a4c8f625600a5ebdeae7',
                   wing='1dd8a9b04446d344649348ac3d33752aa1ac819f78e1edbc35247b4abbeb63ba')


def reference(z):
    def extract(file,names,constants,**env):
        raw = z.read(file+'.py')
        need(digest(raw)==DEFINITIONS[file],'changed archive code')
        for node in ast.parse(raw).body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                name = node.targets[0].id
                if name in constants:
                    env[name] = eval(compile(ast.Expression(node.value),file,'eval'),{'__builtins__':{'range':range,'dict':dict}})
            if isinstance(node,ast.FunctionDef) and node.name in names:
                exec(compile(ast.Module([node],type_ignores=[]),file,'exec'),env)
        return SimpleNamespace(**{n:env[n] for n in names+constants})
    trial = extract('trial',['graph','destination'],['MISSION','CAST'],MOD=native.MOD,ET=ElementTree,
                    rooms=maps.rooms,lru_cache=lru_cache,random=random,gzip=gzip)
    arena = extract('matches',['check'],['BUILD','ARMS','SEEDS','MEASURE_EFFECTS'],
                    verify_encounter=handoff.verify_encounter,ENTRANT=route_native.ENTRANT)
    arena.trial = trial
    wing = extract('wing',['opening','tables','verify','reward','fit'],['BUILD','TRAIN','TEST','FORCED','REFERENCES'],
                   ROOMS=native.ROOMS,layouts=handoff.layouts,encounter_fixture=handoff.encounter_fixture,
                   arena=arena,lru_cache=lru_cache,re=re,Counter=Counter,product=product)
    need(wing.BUILD==digest(z.read('wing.dll'))==BUILD and wing.TRAIN==range(16832,16856),'reference build')
    return wing


def read(p):
    return json.loads(p.read_bytes())


def evaluate(dest,index):
    """No incremental scorer, strategy picker or report is used for the full reference."""
    with ZipFile(pb.ARCHIVE) as z:
        wing = reference(z)
        raw = z.read('train.jsonl')
        need(digest(raw)==TRAIN,'training source')
        rows = list(map(json.loads,raw.splitlines()))
    by = {(r['seed'],r['arm']):r for r in rows}
    need(len(by)==len(rows)==96 and set(by)==set(product(wing.TRAIN,wing.FORCED)),'cohort')
    bits,ends = {},{}
    for s in wing.TRAIN:
        armrows = [by[s,k] for k in wing.FORCED]
        need(key(armrows)==index[str(s)] and len({key(pb.loadout(r)) for r in armrows})==1,'opening or eligibility')
        bits[s] = [''.join(str(x) for x in wing.verify(r,None)[0]) for r in armrows]
        ends[s] = {r['arm']:int(r['end'] in ('wipe','withdraw')) for r in armrows}
    summary = []
    previous,first = None,None
    for n in (8,16,24):
        folder = dest/str(n)
        prefix = list(wing.TRAIN[:n])
        # Identical original function body. Only its coverage set varies, never the opening function.
        fit = FunctionType(wing.fit.__code__,dict(wing.fit.__globals__,TRAIN=range(16832,16832+n)))
        full = fit([r for r in rows if r['seed'] in prefix])
        exported = (json.dumps(full,sort_keys=True,indent=2)+'\n').encode()
        cp = read(folder/'checkpoint.json')
        parent = key(previous)
        if not first:
            first = full['tables']
        need(cp['line']=='historical' and cp['generation']==n//8 and cp['parent']==parent and
             cp['anchor']==first and cp['openings']=={str(s):index[str(s)] for s in prefix} and
             encode(cp['weights'])==encode(full) and cp['version']==digest(exported) and
             (folder/'weights.json').read_bytes()==exported,'prefix, lineage or export')
        selected,evaluated = [],[]
        boundary = prefix[-8:]
        for s in boundary:
            if previous and s in full['stable']:
                bit = bits[s][0]
                def pick(t):
                    return ''.join(str(t[i][int(b)]) for i,b in enumerate(bit))
                before,control = pick(previous['weights']['tables']),pick(first)
                selected.append([s,bit,before,control])
                evaluated.append([s,before,ends[s][before],control,ends[s][control]])
        expected = dict(parent=parent,inputs=key([[s,bits[s]] for s in boundary]),choices=selected)
        need(read(folder/'preview.json')==expected and cp['selection']==key(expected),'blind choices')
        delta = read(folder/'delta.json')
        need(delta==dict(head=key(cp),added=8,scored=16*len(set(boundary)&set(full['stable'])),
                         generations=1,results=evaluated),'delta evidence')
        scores = full['scores']
        best = '/'.join(full['tables'])
        def wins(t):
            return sum(ends[s][t[0][int(bits[s][0][0])]+t[1][int(bits[s][0][1])]] for s in full['stable'])
        need(wins(full['tables'])==scores[best][0],'selected wins')
        summary.append(dict(n=n,version=cp['version'],checkpoint=key(cp),prior=parent,selected=best,
            stable=len(full['stable']),inputs=full['inputs'],score=scores[best],all_scores=key(scores),
            segment=None if not previous else dict(denom=len(evaluated),parent=sum(r[2] for r in evaluated),
                first=sum(r[4] for r in evaluated),changed=sum(r[1]!=r[3] for r in evaluated),
                net=sum(r[2]-r[4] for r in evaluated)),
            first8_wins=wins(first),best_wins=max(v[0] for v in scores.values()),
            tied_wins=sum(v[0]==scores[best][0] for v in scores.values()),
            hindsight=sum(max(ends[s].values()) for s in full['stable'])))
        previous = cp
    with ZipFile(pb.ARCHIVE) as z:
        original = z.read('weights.json')
    need(digest(original)==WEIGHTS and original==exported,'original bytes')
    return dict(reference=summary,rows=len(by),full_scores=sum(16*r['stable'] for r in summary),
                approval=dict(original=WEIGHTS,member=TRAIN,index=key(index)))


if __name__=='__main__':
    need(__debug__,'assertions required')
    def deny(frame,event,arg):
        if event=='call' and frame.f_code in forbidden:
            raise RuntimeError('native execution disabled')
    forbidden = {f.__code__ for f in (handoff.encounter,route_native.episode,native.start,native.native_states)}
    sys.setprofile(deny)
    root = Path(sys.argv[1])
    sys.stdout.buffer.write(encode(evaluate(root/'history',read(root/'index.json'))))
