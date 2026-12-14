"""Exclusive, bounded BCL-only fixture runner."""
import os,sys,subprocess,shutil,traceback,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import *
from build import DOT,environment,copy

def run(t,p,j,dev):
    binary=t/('debug-bin' if dev else 'fixture-bin')
    need(hashes(binary)==read(p/'build.json')['artifacts'],'assembly')
    plan=schedule(p,dev)
    gate(read(p/'plan.json'),plan)
    need(j==plan['jobs'][j['ordinal']] and j['scope']==SCOPE and not j['authorized'],'unapproved job')
    f=p/j['episode']
    f.mkdir()
    write(f/'job.json',j)
    write(f/(j['episode']+'.registration'),dict(game=j['episode'],opening=j['opening'],geometry=j['geometry']))
    if j['arm']=='L':
        copy(p/'history/model.json',f/'model.json')
        copy(p/'probe109/policy.json',f/'original.json')
    ledger=t/'children.jsonl'
    with ledger.open('ab') as stream:stream.write(encode(j['episode']))
    need(len(ledger.read_bytes().splitlines())<=12,'child cap')
    start=time.monotonic_ns()
    with subprocess.Popen([DOT/'dotnet',binary/'RouteTest.dll'],cwd=f,env=environment(f),
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as child:
        try:out=child.communicate(timeout=12)[0]
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate(timeout=3)
            raise
        if child.returncode or out:
            raise RuntimeError((child.returncode,out[:900].decode(errors='replace')))
    write(f/'exit.json',dict(job=key(j),pid=child.pid,exit=child.returncode,start=start,end=time.monotonic_ns(),ordinal=j['ordinal']))
    print(j['episode'],child.pid,flush=True)

def receipt_once(p,receipt):
    need(receipt['status']=='OFFLINE_ONLY' and not receipt['authorized'] and receipt['updates']==0,'evaluation only')
    write(p/'receipt.json',receipt)

def seal(t):
    import reader
    p=t/'evidence'
    plan=schedule(p)
    gate(read(p/'plan.json'),plan)
    need(set(FILES)=={f.name for f in HERE.iterdir() if f.name!='README.md'},'source inventory')
    for k in FILES:need(pin(HERE/k)==pin(p/('' if k=='verify.sh' else 'source')/k),'source drift '+k)
    need(hashes(t/'fixture-bin')==read(p/'build.json')['artifacts'],'build')
    # Evidence from the two already finished development children only.
    dev=t/'debug'
    before=read(dev/'build.json')
    build=read(p/'build.json')
    for name,h in before['source'].items():
        if name.endswith('.cs') and name!='FixtureTrust.cs':need(h==build['source'][name],name)
    dm=reader.history(dev)
    development=schedule(dev,True)
    need((t/'children.jsonl').read_bytes()==b''.join(encode(j['episode']) for j in development['jobs']),'development ledger')
    runs=[]
    for j in development['jobs']:
        x=reader.read_arm(dev,j)
        r=reader.arm(dev,j,x,dm)
        runs.append(dict(episode=j['episode'],pid=r['pid'],stats=r['stats'],journal=key(x)))
    trial=dict(status='OFFLINE_ONLY',authorized=False,updates=0,fixture=True)
    receipt_once(dev,trial)
    try:receipt_once(dev,trial)
    except FileExistsError:need(read(dev/'receipt.json')==trial,'write guard')
    else:raise ValueError('receipt overwritten')
    write(p/'development.json',dict(children=runs,precheck='exclusive receipt creation refused duplicate',
        first='reader parse error at reserved Python keyword global in stage check',
        next='head.restore returned the full checkpoint where nested model digest was expected',
        fix='compare explicit stage mapping and use returned model field. Original input and optimizer memory hashes unchanged.',
        compiler='nullable annotations enabled for final BCL build',devBinary=before['binary'],engine=0))
    reader.history(p)
    write(p/'freeze.json',dict(schema='evaluation-freeze/1',files=hashes(p),plan=key(plan),build=pin(p/'build.json'),
        jobs=[key(x) for x in plan['jobs']],native=[],updates=0,children=9,attempts=1))
    print('sealed',pin(p/'freeze.json'))

def formal(t,expected):
    import reader
    p=t/'evidence'
    need(pin(p/'freeze.json')==expected and not (p/'STOP.json').exists(),'freeze')
    write(p/'spent.json',dict(freeze=expected,attempts=1))
    try:
        spec=read(p/'freeze.json')
        for k,h in spec['files'].items():need(pin(p/k)==h,k)
        for name in FILES:need(pin(HERE/name)==pin(p/('' if name=='verify.sh' else 'source')/name),'frozen source')
        plan=schedule(p)
        gate(read(p/'plan.json'),plan)
        reader.unique(spec['jobs'])
        need(spec['jobs']==[key(j) for j in plan['jobs']] and spec['native']==[],'approved fixtures only')
        model=reader.history(p)
        for j in plan['jobs']:
            run(t,p,j,False)
            reader.arm(p,j,reader.read_arm(p,j),model)
        files,receipt=reader.assess(p)
        for k,obj in files.items():write(p/k,obj)
        receipt_once(p,receipt)
        print('offline only',pin(p/'receipt.json'),receipt['counts'],receipt['evaluation'],receipt['errors'])
    except BaseException:
        write(p/'STOP.json',dict(first=traceback.format_exc().replace(str(Path.home()),'$HOME'),
             ledger=(t/'children.jsonl').read_text().splitlines()))
        raise

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    t=scratch(sys.argv[1])
    if sys.argv[2:]==['seal']:seal(t)
    else:
        need(len(sys.argv)==4 and sys.argv[2]=='formal','ROOT seal | ROOT formal FREEZE')
        formal(t,sys.argv[3])
