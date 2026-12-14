"""Review pins from HANDOFF at 463dbb4c. No mutable approval table."""
import os
from pathlib import Path
from frozen import encode, key, parse, require, sha, PARENT, PINS, Refused
from native import FIXED, RECORD, SOURCE, HOLES

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
# A copied archive must never become a fresh training root.
ORIGIN=Path('/private/tmp/native-pair-130V-S062jZVa/native-pair-130V-S062jZVa')
CODE='README.md checks.py frozen.py intake.py native.py oracle.py pair.py protocol.py regress.py review.py run.py step.py verify.sh'.split()
GRAD='a000a8a4a721ef3042cc2d1823b35fe78871acea43038bf3ac1bc83a81e1559b'
GOLD='38019508604d111ed3c47c35b5514529cd1a54648bc7ac0bfce8973076852aa3'
AUDIT='3c195fbacbb82126fd984b140aa4345087e6afdd5d2a943cc6fbad6a8d30fe4f'
PROOF='d69e63350bb1f0b540a9f411a12f4900cb1fcb44a9342159a583293aa0d726f0'


def write(name,data,root=ROOT):
    path=root/(name+'.json')
    with path.open('xb') as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())
    fd=os.open(root,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read(name,root=ROOT):
    return parse((root/(name+'.json')).read_bytes())


def files():
    return {n:sha((HERE/n).read_bytes()) for n in CODE}


def guard(source,cp,a,p):
    require(encode(source)==encode(SOURCE) and encode(a['source'])==encode(source),'external pair only')
    require(key(cp)==PARENT['state'] and cp['cursor']==229 and cp['step']==11 and cp['seed']==110
            and key(cp['model'])==PARENT['model'],'ancestor')
    require([e['record'] for e in a['ordered']]==RECORD and [e['slot'] for e in a['ordered']]==[0,1]
            and p['binding']['grant']==FIXED['bindings'] and p['binding']['signed']==FIXED['signed'],'ordered pair')
    require(p['full']['denominator']==2 and [x['reward'] for x in p['perEpisode']]==[-1,-1]
            and p['full']['start']==229 and p['full']['next']==279 and p['full']['feedback']=='SIGNAL','reward')
    require(len(p['terms'])==37 and [q['counter'] for q in p['terms']]==
            list(range(229,279,2))+list(range(230,254,2)) and a['retirement']['skipped']==HOLES
            and p['terms'][-1]['outcome']=='censored' and p['terms'][-1]['end']==5400,'all consumed')
    require(len(p['full']['gradient'])==64 and key(p['full']['gradient'])==GRAD,'signed gradient')
    require(key(a)==AUDIT and key(p)==PROOF and p['binding']['independent']==AUDIT,'audit seal')


def manifest():
    return dict(schema='paired-step/130-V',base='463dbb4c',source=SOURCE,files=files(),pins=PINS,
                regression=key(read('regression')),audit=AUDIT,proof=PROOF,gradient=GRAD,
                limits=dict(steps=1,starts=0,realGames=0,syntheticMax=64,repeat=0),
                tolerance=2e-12,step=[11,12],cursor=[229,279],slots=[0,1])


def validate_design():
    d=read('design')
    require(encode(d)==encode(manifest()) and key(read('regression')['vectors'])==GOLD,'design')
    return key(d)


def once_or_cached(binding,root=ROOT):
    """Atomic exclusive claim. A failure never frees a batch or its consumed numbers."""
    if not (root/'claim.json').exists():
        try:
            write('claim',binding,root)
            return None
        except FileExistsError:
            pass
    require(read('claim',root)==binding,'different claim')
    require(not (root/'STOP.json').exists() and (root/'spent.json').is_file(),'locked')
    spent=read('spent',root)
    require(spent['claim']==key(binding) and spent['updates']==1 and
            all(sha((root/n).read_bytes())==h for n,h in spent['artifacts'].items()),'commit integrity')
    return dict(claim=key(binding),model=spent['model'],checkpoint=spent['checkpoint'],cursor=279,
                obtained='existing',forwards=0,updates=0,consumed=0)


def gate_tests(cp,a,p):
    from copy import deepcopy
    from tempfile import TemporaryDirectory
    failures={}
    guard(SOURCE,cp,a,p)
    def bad(name,reason,fn):
        try:
            fn()
        except Refused as exc:
            require(exc.args[0]==reason,'refusal reason',name,exc.args[0])
            failures[name]=reason
            return
        raise Refused('unexpected acceptance',name)
    for f in ['batch','archive','signed','bindings','receipt','jobs','records']:
        bad(f,'external pair only',lambda:guard(dict(SOURCE,**{f:None}),cp,a,p))
    bad('state','ancestor',lambda:guard(SOURCE,dict(cp,step=12),a,p))
    bad('one slot','ordered pair',lambda:guard(SOURCE,cp,dict(a,ordered=a['ordered'][:1]),p))
    bad('two slot zero','ordered pair',lambda:guard(SOURCE,cp,dict(a,ordered=[a['ordered'][0]]*2),p))
    bad('denominator','reward',lambda:guard(SOURCE,cp,a,dict(p,full=dict(p['full'],denominator=37))))
    bad('last removed','all consumed',lambda:guard(SOURCE,cp,a,dict(p,terms=p['terms'][:-1])))
    bad('gradient','signed gradient',lambda:guard(SOURCE,cp,a,dict(p,full=dict(p['full'],gradient=[0]*64))))
    bad('approval changed','audit seal',lambda:guard(SOURCE,cp,dict(a,authorized=True),p))
    toy=dict(scope='pure-hand-test')
    with TemporaryDirectory() as d:
        root=Path(d)
        require(once_or_cached(toy,root) is None,'claim')
        bad('unfinished','locked',lambda:once_or_cached(toy,root))
        bad('other identity','different claim',lambda:once_or_cached({},root))
        write('spent',dict(claim=key(toy),model='test',checkpoint='test',artifacts={'claim.json':key(toy)},
                           updates=1),root)
        require(once_or_cached(toy,root)['updates']==0,'hand replay')
    return dict(negative=failures,claimAndCache=True,extraCount=len(failures)+1)
