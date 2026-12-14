"""Run only a sealed synthetic ledger. The separate judge alone reads comparison vectors."""
import argparse
import sys, pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from pair import *


def build(work):
    work.mkdir()
    refs = Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0')
    cmd = [client.DOTNET,client.SDK/'Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+',
           '-optimize+','-deterministic+','-langversion:latest','-target:exe','-out:Striped.dll',
           *['-r:'+str(f) for f in sorted(refs.glob('*.dll'))],
           h.BASE/'Policy.cs',h.ROOT/'Residual.cs',HERE/'Striped.cs']
    subprocess.run(cmd,cwd=work,env=client.environment(work),timeout=30,check=True)
    h.write(work/'Striped.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))


def installation(work):
    return {p.name:sha(p.read_bytes()) for p in sorted(work.glob('Striped.*'))}


def seal(root,work):
    load(root)
    tests = read(root/'checks.json')
    smoke = read(root/'smoke.json')
    need(tests['cases']+smoke['cases']<=32 and smoke['pendingRejected'] and tests['updates']==0 and tests['lockedReopen'],'preflight')
    need(len(installation(work))==2,'build')
    for p in (root/'code/policy126').iterdir():
        need(p.is_file() and p.read_bytes().endswith(b'\n') and not p.read_bytes().endswith(b'\n\n'),'LF')
    plan = dict(schema='striped-claim/126',domain=DOMAIN,authorized=False,native=[],evaluation=[],
                realUpdates=0,drawWrites=0,inputs=PINS,parent=PARENT,budget=dict(tests=32,processes=16,
                schedules=9,updates=3,reload=1),tol=2e-12,edges=[229,247,253,253,257],
                programs=hashes(root/'code'),checks=sha((root/'checks.json').read_bytes()),
                smoke=digest(smoke),binary=installation(work),order=['0A','0B','0S','1A','1B','2A','2B','3A','3B'],
                updateOnly=['0A','0B','0S'],reloadFrom='0S',reloadMatrix=[0,0,0],
                archives={'striped-125V-2vRFtf5e.zip':'3f4bfb581f35d624b886585978b797957db53e3a5ff52c1e905a3dd2e328461b',
                          'native-positive-120V-YpbbsEEG.zip':'7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a'})
    persist(root/'freeze.json',plan)
    print(digest(plan))


def gate(judge,label,phase):
    judge.stdin.write((label+' '+phase+'\n').encode())
    judge.stdin.flush()
    need(select.select([judge.stdout],[],[],10)[0] and judge.stdout.readline()==b'OK\n',
         'independent '+label+' '+phase)


def execute(root,work,plan,cp,tape,raw):
    # The checker is a separate process. Its sole feedback to this program is continue / stop.
    judge = subprocess.Popen([sys.executable,'-I','-B',HERE/'inspect126.py','gate',root],
                             stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        cursors = dict.fromkeys('ABS',cp['cursor'])
        spent = set()
        with Port(work,cp['model'],PARENT['model']) as port:
            persist(raw/'parent.json',port.boot)
            for name in plan['order']:
                j,key = int(name[0]),name[1]
                t = tape['trials'][j]
                hdr = t['header']
                need((key,hdr['batch']) not in spent,'duplicate batch')
                spent.add((key,hdr['batch']))
                order = None if key=='S' else tape['orders'][j]['AB'.index(key)]
                path = raw/name
                batch = collect(path,hdr,cursors[key],schedule(t,order),port)
                gate(judge,name,'batch')
                cursors[key] = batch['next']
                if name in plan['updateOnly']:
                    private = read(root/'input/state-11.json')
                    persist(path/'update-intent.json',dict(parent=digest(private),batch=digest(batch)))
                    atomic(path/'synthetic.json',child(private,batch))
                    gate(judge,name,'child')
                need(digest(cp)==PARENT['state'],'parent mutation')
            count = port.count
        frozen = read(raw/plan['reloadFrom']/'synthetic.json')
        need(frozen['scope']==DOMAIN and frozen['authorized'] is False,'reload domain')
        nxt = frozen['checkpoint']
        h.restore(nxt,digest(nxt))
        e = tape['trials'][0]['streams'][0][0]
        with Port(work,nxt['model'],nxt['policy']) as post:
            observed = post.choose(nxt['cursor'],0,0,e['rows'],e['mask'])
            persist(raw/'reload.json',dict(boot=post.boot,response=observed,checkpoint=digest(nxt),
                                           domain=DOMAIN,continuationOnly=True))
        gate(judge,'0S','reload')
        judge.stdin.close()
        need(judge.wait(timeout=10)==0,'judge exit')
        return dict(cursors=cursors,parentForwards=count,childForwards=post.count,
                    updates=len(list(raw.glob('*/synthetic.json'))))
    finally:
        if judge.poll() is None:
            judge.kill()
            judge.wait(timeout=5)


def once(root,work,pin):
    plan = read(root/'freeze.json')
    need(digest(plan)==pin and plan['programs']==hashes(root/'code')
         and plan['checks']==sha((root/'checks.json').read_bytes())
         and plan['smoke']==digest(read(root/'smoke.json')),'seal')
    ledger,final = root/'ledger',root/'result.json'
    claim = dict(freeze=pin,scope=DOMAIN,inputs=PINS)
    if ledger.exists():
        def block(event,args):
            if event in ('subprocess.Popen','os.system','socket.__new__'):
                raise PermissionError(event)
        sys.addaudithook(block)
        need(final.is_file() and not (ledger/'error.json').exists(),'unfinished ledger locked')
        need(read(ledger/'claim.json')==claim and all(sha((root/'input'/n).read_bytes())==p
             for n,p in PINS.items()),'reentry binding')
        result = read(final)
        need(result['freeze']==pin and hashes(ledger)==result['files'],'changed ledger')
        return dict(pid=os.getpid(),cached=True,result=digest(result),forwards=0,updates=0)
    need(installation(work)==plan['binary'] and not final.exists(),'deployment')
    ledger.mkdir()
    persist(ledger/'claim.json',claim)
    try:
        cp,tape = load(root)
        raw = ledger/'runs'
        raw.mkdir()
        stats = execute(root,work,plan,cp,tape,raw)
        need(stats==dict(cursors=dict(A=257,B=257,S=247),parentForwards=51,childForwards=1,updates=3),'budget')
        result = dict(freeze=pin,scope=DOMAIN,files=hashes(ledger),stats=stats,authorized=False)
        atomic(final,result)
        return dict(pid=os.getpid(),cached=False,result=digest(result),forwards=52,updates=3)
    except BaseException as err:
        persist(ledger/'error.json',dict(error=type(err).__name__,reason=str(err)[:200],locked=True))
        raise


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode',choices=['build','check','smoke','seal','once'])
    parser.add_argument('root',type=Path)
    parser.add_argument('work',type=Path)
    parser.add_argument('pin',nargs='?')
    args = parser.parse_args()
    root,work = args.root.resolve(),args.work.resolve()
    def no_answers(event,detail):
        if event=='open' and isinstance(detail[0],(str,bytes)):
            name = Path(os.fsdecode(detail[0]))
            if name.name=='vectors.json' or 'oracle' in name.parts or name.suffix=='.zip':
                raise PermissionError('comparison data is judge-only')
    sys.addaudithook(no_answers)
    need(HERE==(root/'code/policy126').resolve(),'run from staged sources')
    if args.mode=='build':
        build(work)
    elif args.mode=='check':
        import cases
        persist(root/'checks.json',cases.check(root,work))
    elif args.mode=='smoke':
        import cases
        persist(root/'smoke.json',cases.smoke(root,work,once))
    elif args.mode=='seal':
        seal(root,work)
    else:
        sys.stdout.buffer.write(encode(once(root,work,args.pin)))
