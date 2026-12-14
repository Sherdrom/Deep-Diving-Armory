"""One immutable wing checkpoint and one authorized batch per stdin-only worker."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
import re
import sys

ARMS = ('00','01','10','11')
TABLES = tuple(a+'/'+b for a,b in product(ARMS,repeat=2))
BUILD = '8e078324e9ae0852e374b015d45e6a60848b19aa9b7c3c718b8c3007ff33fac4'
TRAIN = '28c0606693a81229bbde30312a4cd0b4776b8a037f2b7442cafcfcf9e5350815'
WEIGHTS = 'ba6403b3a2f7ab35f2c562a1c23827a72af2873710ade63f066c4e13929ae0d3'
IDENTITY = dict(api='crew-wing/1',build=BUILD,mission='deep_destory_grizzlies_base_hard',
                roles=['outpost','hunter'],input='own visible teammate bit',source=TRAIN,
                rule='wins/-cleared/-still_in/-overrides/min_table')


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def encode(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def digest(b):
    return sha256(b).hexdigest()


def key(v):
    return digest(encode(v))


def export(w):
    return (json.dumps(w,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def group(rows):
    out = {}
    for r in rows:
        s,a = r['seed'],r['arm']
        need(type(s) is int and s>=0 and s not in range(17024,17056) and s not in range(17152,17168)
             and a in ARMS,'development only')
        need(r['build']==BUILD and r['fixture']['mission']==IDENTITY['mission'],'build or mission')
        need(a not in out.setdefault(s,{}),'duplicate arm')
        out[s][a] = r
    for batch in out.values():
        need(set(batch)==set(ARMS),'incomplete opening')
        need(len({key(r['fixture']) for r in batch.values()})==1,'fixture mismatch')
    need(out,'empty')
    return {s:[out[s][a] for a in ARMS] for s in sorted(out)}


def observe(row):
    bits = []
    for i,(name,role) in enumerate(zip(('resident','hunter'),IDENTITY['roles'])):
        m = re.search(r'DDAWING id=(\d+) role=(\w+) bit=([01]) bias=([01]) weight=(-?\d+) patrol=([01])',
                      row['receipts'][name])
        need(m and int(m[1])==row['ids'][i] and m[2]==role and m[4]==m[6]==row['arm'][i]
             and int(m[5])==0,'role or forced duty')
        bits.append(m[3])
    return ''.join(bits)


def inputs(rows):
    return [[s,[observe(v) for v in batch]] for s,batch in group(rows).items()]


def choose(weights,bit):
    return weights[int(bit)]


def action(tables,bits):
    return choose(tables[0],bits[0])+choose(tables[1],bits[1])


def rank(scores):
    top = max(scores.values())
    return min(k for k in TABLES if scores[k]==top).split('/')


def validate(cp,expected):
    need(key(cp)==expected,'parent digest')
    if cp is None:
        return
    w = cp['weights']
    need(cp['identity']==IDENTITY and digest(export(w))==cp['version'] and set(w['scores'])==set(TABLES)
         and all(len(v)==4 and all(type(z) is int for z in v) for v in w['scores'].values())
         and rank(w['scores'])==w['tables'] and len(w['stable'])==sum(w['inputs'].values())>=8
         and w['stable']==sorted(set(w['stable'])) and all(str(s) in cp['openings'] for s in w['stable'])
         and set(w['inputs'])<=set(ARMS) and len(cp['anchor'])==2 and set(cp['anchor'])<=set(ARMS),
         'checkpoint format')


def preview(cp,pin,bits):
    validate(cp,pin)
    selected = []
    for seed,values in bits:
        need(len(values)==4 and set(values)<=set(ARMS),'visibility inputs')
        if cp and str(seed) in cp['openings']:
            continue
        if len(set(values))==1 and cp:
            pair = values[0]
            selected.append([seed,pair,action(cp['weights']['tables'],pair),action(cp['anchor'],pair)])
    return dict(parent=pin,inputs=key(bits),choices=selected)


def score(r):
    end = r['end']
    need(end in ('wipe','withdraw','cleared','draw'),'end')
    final = r['trace'][-1][1]
    active = sum(not (s['dead'] or s['removed'] or s['down']) and bool(s['hull']) and s['hull']!=r['exit']
                 for s in (final[str(i)] for i in r['entrants']))
    return [int(end in ('wipe','withdraw')),-int(end=='cleared'),-active,-r['arm'].count('1')]


def append(cp,pin,rows,approved,sealed):
    validate(cp,pin)
    groups = group(rows)
    known = cp['openings'] if cp else {}
    fresh = {}
    proofs = dict(known)
    for s,batch in groups.items():
        k,h = str(s),key(batch)
        need(k not in known or h==known[k],'committed conflict')
        need(approved.get(k)==h,'unapproved opening')
        if k not in known:
            fresh[s] = batch
            proofs[k] = h
    if not fresh:
        return dict(added=0,scored=0,generations=0,head=pin)
    require_seal = preview(cp,pin,inputs(rows))
    need(sealed==require_seal,'unsealed choices')
    w = json.loads(encode(cp['weights'])) if cp else dict(stable=[],inputs={},scores={k:[0]*4 for k in TABLES})
    counts = Counter(w['inputs'])
    seen = 0
    outcomes = []
    for s,batch in fresh.items():
        pair = {observe(r) for r in batch}
        if len(pair)!=1:
            continue
        bits, = pair
        counts[bits] += 1
        w['stable'].append(s)
        labels = {r['arm']:score(r) for r in batch}
        for name,z in w['scores'].items():
            r = labels[action(name.split('/'),bits)]
            for i,v in enumerate(r):
                z[i] += v
            seen += 1
        if cp:
            seed,b,pick,anchor = sealed['choices'][len(outcomes)]
            need((seed,b)==(s,bits),'choice alignment')
            outcomes.append([s,pick,labels[pick][0],anchor,labels[anchor][0]])
    w.update(inputs=dict(counts),stable=sorted(w['stable']),tables=rank(w['scores']))
    need(len(w['stable'])>=8,'too few stable openings')
    state = dict(identity=IDENTITY,parent=pin,version=digest(export(w)),weights=w,openings=proofs,
                 line=cp['line'] if cp else 'historical',generation=cp['generation']+1 if cp else 1,
                 anchor=cp['anchor'] if cp else w['tables'],selection=key(sealed))
    return dict(added=len(fresh),scored=seen,generations=1,head=key(state),state=state,results=outcomes)


def migrate(weights,openings,ticket):
    # The frozen native file already includes every table's aggregates.
    need(key(openings)=='6c2ea6d51d680727b3a745efef705769741ad02f8ba1608d2de877431cf52968' and
         digest(export(weights))==WEIGHTS and ticket==dict(original=WEIGHTS,member=TRAIN,index=key(openings))
         and set(openings)==set(map(str,range(16832,16856))),'migration evidence')
    state = dict(identity=IDENTITY,parent=WEIGHTS,version=WEIGHTS,weights=weights,openings=openings,
                 line='native',generation=0,anchor=weights['tables'],approval=key(ticket))
    validate(state,key(state))
    return state


def worker():
    def forbid(event,args):
        if event in ('open','subprocess.Popen','socket.connect','os.system'):
            raise RuntimeError('worker accepts only the supplied payload')
    sys.addaudithook(forbid)
    request = json.load(sys.stdin)
    mode = request.pop('mode')
    response = {'preview':preview,'append':append,'migrate':migrate}[mode](**request)
    sys.stdout.buffer.write(encode(response))


if __name__=='__main__':
    worker()
