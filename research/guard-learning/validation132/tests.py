"""Offline fixtures. Uses no native data, real parent, production lock, or native approval."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

CODE = Path(__file__).resolve().parent
NAMES = ['pair_tx.py','recheck.py','read_pair.py']


def need(x,msg):
    if not x:
        raise AssertionError(msg)


def enc(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def h(x):
    return sha(enc(x))


def build(skip=False):
    m = dict(schema='fixture-model/132',base=[0]*6,parent=h('base'),step=3,theta=[i/67 for i in range(64)])
    c = dict(schema='fixture-checkpoint/132',step=3,model=m,policy=h(m),seed=110,cursor=47,
             optimizer=dict(name='momentum-ascent/1',momentum=.5,rate=.24,outputOnly=2),
             velocity=[(-1)**i/100 for i in range(64)])
    s = dict(step=3,start=47,parent=dict(state=h(c),model=h(m)),games=['a','b'],records=[h('a'),h('b')],
             batch='fixture-two',pins=dict(bindings=h('synthetic')))
    rows,units = [],[]
    for i,n in enumerate([3,1]):
        for k in range(n):
            size = (k%2 if skip else 3+k)
            rows.append(dict(slot=i,k=k,counter=47+2*k+i,binding=h([i,k]),candidates=size,
                             gradient=[((j%5)-2)*(1+i+k)/7 if size>1 else 0 for j in range(64)]))
        signed = [(-1)**i*sum(t['gradient'][j] for t in rows if t['slot']==i) for j in range(64)]
        units.append(dict(game=s['games'][i],slot=i,record=s['records'][i],reward=(-1)**i,draws=n,
                          multi=0 if skip else n,signed=signed))
    full = dict(start=47,next=53,gradient=[(a+b)/2 for a,b in zip(*(u['signed'] for u in units))],
                denominator=2,feedback='SKIP' if skip else 'SIGNAL')
    ind = dict(denominator=2,reference=full['gradient'],retirement=dict(used=[47,48,49,51],skipped=[50,52],next=53,counts=[3,1]))
    b = dict(batch=s['batch'],games=s['games'],records=s['records'],anchor=h(c),policy=h(m),
             source='fixture',grant=s['pins']['bindings'],independent=h(ind),**s['pins'])
    proof = dict(binding=b,terms=rows,perEpisode=units,full=full)
    return dict(scope=s,domain='fixture',grant=dict(binding=b['grant'],kind='fixture-only',limit=1,
                start=47,end=53,step=4,batch=s['batch']),fixtureData=dict(independent=ind,parent=c,proof=proof))


def invoke(d,cmd,pin,failure=None):
    p = subprocess.run([sys.executable,'-I','-B','-S',str(d/'code/pair_tx.py'),cmd,pin],
                       cwd=d,env=dict(os.environ,PYTHONPATH=str(d/'history.zip')),
                       capture_output=True,timeout=15)
    if failure:
        need(p.returncode!=0 and failure in p.stderr.decode(),(cmd,failure,p.stdout,p.stderr))
        return json.loads(p.stderr)
    need(p.returncode==0,(cmd,p.stdout,p.stderr))
    return json.loads(p.stdout)


def check_case(d,name,reject):
    (d/'code').mkdir()
    for x in NAMES:
        shutil.copyfile(CODE/x,d/'code'/x)
    trap = "raise RuntimeError('wrong writer import')\n"
    (d/'code/step.py').write_text(trap)
    with ZipFile(d/'history.zip','x') as z:
        z.writestr('step.py',trap)
        z.writestr('protocol.py',trap)
    cfg = build(name=='skip')
    proof = cfg['fixtureData']['proof']
    if name=='wrong-parent':
        cfg['fixtureData']['parent']['step']=7
    if name=='duplicate':
        proof['terms'][1]['binding']=proof['terms'][0]['binding']
    if name=='sign':
        proof['perEpisode'][1]['reward']=1
    if name=='wrong-slot':
        proof['terms'][3]['slot']=0
    if name=='foreign':
        cfg['fixtureData']['parent']['schema']='six-checkpoint/1'
        cfg['scope']['parent']['state']=h(cfg['fixtureData']['parent'])
    (d/'request.json').write_bytes(enc(cfg))
    pin = invoke(d,'seal',h(cfg))['design']
    lock = d/('test-lock-'+cfg['scope']['parent']['state'])
    if name=='dependency':
        (d/'code/read_pair.py').write_text(trap)
    if name=='partial':
        lock.write_bytes(enc({'partial':True}))
    if name in ('blocked-write','blocked-logger'):
        (d/'independent.json').mkdir()
    if name=='blocked-logger':
        (d/'STOP.json').mkdir()
    if name=='blocked-logger':
        # A preexisting STOP prevents dispatch. Exercise the error sink separately
        # by having it reject an exclusive open after the prelaunch state check.
        (d/'STOP.json').rmdir()
        (d/'STOP.json').symlink_to('absent-incident-target')
    out = invoke(d,'run',pin,reject)
    if reject:
        need(not (d/'spent.json').exists() and not (d/'claim.json').exists() and
             (lock.exists()==(name=='partial')),name+' advanced')
        if name=='blocked-logger':
            need(out['type']=='FileExistsError' and 'independent.json' in out['message'] and
                 out['secondary']=='FileExistsError','first failure replaced')
        elif name!='partial':
            need(json.loads((d/'STOP.json').read_bytes())==out,'first failure missing')
        return dict(case=name,rejected=reject,stage=out['stage'],updates=0)
    receipt = json.loads((d/'receipt.json').read_bytes())
    need(out['updates']==int(name!='skip') and out['receipt']==h(receipt) and
         receipt['cursor']==53 and receipt['domain']=='fixture' and receipt['reentryUpdates']==0,'success')
    need(lock.read_bytes()==(d/'claim.json').read_bytes() and receipt['reload']['checked']==64,'lock')
    before = {p.name:sha(p.read_bytes()) for p in d.glob('*.json')}
    again = invoke(d,'run',pin)
    need(again['updates']==again['consumed']==again['forwards']==0 and
         before=={p.name:sha(p.read_bytes()) for p in d.glob('*.json')},'repeat')
    return dict(case=name,step=out['step'],updates=out['updates'],sameNameTraps=True,reentry=again['updates'],
                writer=sha((d/'code/pair_tx.py').read_bytes()),cursor=53)


if __name__=='__main__':
    cases = [('unequal',None),('skip',None),('blocked-write','independent.json'),
             ('blocked-logger','independent.json'),('partial','partial commitment'),
             ('wrong-parent','ValueError: parent'),('duplicate','duplicate or moved'),
             ('sign','episode reward'),('wrong-slot','denominator'),('foreign','domain crossing'),
             ('dependency','dependency origin')]
    results = []
    for name,reason in cases:
        with tempfile.TemporaryDirectory(prefix='v132-test-',dir='/private/tmp') as t:
            results.append(check_case(Path(t),name,reason))
    sys.stdout.buffer.write(enc(dict(passed=True,cases=results,
        files={'code/'+x:sha((CODE/x).read_bytes()) for x in NAMES})))
