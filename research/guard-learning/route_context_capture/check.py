"""Exercise the two exact N8 entry texts with the committed BCL surface only."""
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DUTIES = ROOT/'duties'
sys.path[:0] = [str(HERE),str(DUTIES)]
from project import project, once


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def text(path, digest):
    data = (ROOT/path).read_bytes()
    check(sha256(data).hexdigest()==digest,path)
    return data.decode()


def original():
    # Reconstruct R107 -> R109 -> R113 -> R120 in memory. Import no runner.
    from patrol.runtime_source import common
    cwd = Path.cwd()
    try:
        os.chdir(DUTIES)
        files = common()
    finally:
        os.chdir(cwd)
    tree = ast.parse(text('probe109/prepare.py','fadaf41a9d456696451bd9f8304238b747a1e0349d0ab0f45490daa7c4d61d4d'))
    code = files['ChoiceBridge']
    signature, = [ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='CALL']

    def literal(node):
        if isinstance(node,ast.JoinedStr):
            return ''.join(literal(v) for v in node.values)
        if isinstance(node,ast.FormattedValue):
            check(getattr(node.value,'id',None)=='CALL','unexpected format')
            return signature
        return ast.literal_eval(node)

    bridge, = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='bridge']
    for step in bridge.body:
        node = step.value
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='write_text':
            files['HunterPatrol'] = once(files['HunterPatrol'],*map(ast.literal_eval,node.args[0].args[1:]))
        elif isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='once':
            code = once(code,*map(literal,node.args[1:]))
    text('probe113/adapter.py','0cc98c816912c083db4b188cddc412f16f5704d0e2301fbddc98a54d54594380')
    code = runpy.run_path(str(ROOT/'probe113/adapter.py'))['bridge'](code)
    tree = ast.parse(text('probe120/build.py','a20ea7a2717bae0b792ad49ddaafc0114eaad7981fe18077c3c3c4525e154525'))
    patch, = [n for n in ast.walk(tree) if isinstance(n,ast.Call) and getattr(n.func,'id',None)=='once'
              and isinstance(n.args[1],ast.Constant) and 'pick=pick with' in n.args[1].value]
    files['ChoiceBridge'] = once(code,*map(ast.literal_eval,patch.args[1:])).rstrip()+'\n'
    return files


def fixture_sources():
    # Keep the published L Evaluate, HotPolicy.Choose and detach functions. Omit deployment and process code.
    r = text('probe122/Resident.cs','6d1c02efa8145c23c5dc596d3dbc23d3972513750412e5637d244d8e4d191a63')
    tree = ast.parse((ROOT/'hotcheck/prepare.py').read_bytes())
    native, = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='native']
    edits, = [ast.literal_eval(n.args[1]) for n in ast.walk(native) if isinstance(n,ast.Call)
              and getattr(n.func,'id',None)=='alter']
    for old, new in edits:
        r = once(r,old,new)
    r = r[:r.index('    internal static JsonDocument Load')] + '''
    internal Resident(string game,int index,Action<string,object> publish) {
        this.game=game;
        this.publish=publish;
        Check(Slots.All(s=>App.GetData(s)==null),"stale callback");
        policy=new HotPolicy(game,index);
        App.SetData("eval120.learned",true);
        App.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)Evaluate);
    }
''' + r[r.index('    int Evaluate('):r.index('    internal static void Collect()')]+'}\n'
    g = text('probe121/Binding.cs','9f5a8d34e1c29124f36e9b5fa818dcd89aa810683ec7e498177842787f8649d1')
    g = g[:g.index('using static Residual;')]+'using static Resident;\nstatic class Binding {\n'+g[g.index('    internal static object Graph'):]
    g = g.replace('Trust121.Baseline','"ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1"')
    types = text('duties/training/LinkProbe.cs.in','16d46eb762d195f1b95cd2e1ef749c25d8143c8762b170dae426caf2d8c746ae')
    return dict(Resident=r,Binding=g,
                WorldTypes=once(types.split('// Same additive taps')[0],
                                'public bool IsDead => false;', 'public bool IsDead { get; set; }'),
                HotPolicy=text('hotcheck/HotPolicy.cs','c79e9fcd0e64cd3b063d0e81d340e05a77b1e271e92087fb57cff34233d72963'),
                Life=text('probe113/Life.cs','390cb0c14bf5b3dafa4ae7dbafadd90409811cf314d710bd19970d600ef13a2d'),
                Scorer=text('policy110/Residual.cs','d108f86db8557e2e98d1cea3a6ebefe04a1c09795326964a421ab307aedd0691').split('// Use one adapter')[0])


DOT = Path('/usr/local/share/dotnet/dotnet')


def build(tmp, src, tapped):
    dest = tmp/('tap' if tapped else 'base')
    dest.mkdir()
    for k,v in {**src, **fixture_sources()}.items():
        (dest/(k+'.cs')).write_text(v)
    extra = []
    if tapped:
        port = ROOT/'route_context_port/RouteContextPort.cs'
        text(port,'01edbc10a29545cabc1ef1f98d1554d52b73cd9d421e1f8c58bd21d27a73f565')
        extra = ['-define:TAP',HERE/'Capture.cs',port]
    refs = Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    env = dict(HOME=str(tmp),TMPDIR=str(tmp),DOTNET_CLI_HOME=str(tmp),PATH='/usr/bin:/bin',
               DOTNET_PROCESSOR_COUNT='1',DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',
               DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0')
    cmd = [DOT,DOT.parent/'sdk/11.0.101/Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+',
           '-optimize+','-parallel-','-nullable:annotations','-langversion:latest','-deterministic+',
           '-target:exe','-out:Test.dll','-resource:'+str(DUTIES/'route-v6.json')+',DDA.HunterPatrolWeights',
           *('-r:'+str(f) for f in sorted(refs.glob('*.dll'))),*sorted(dest.glob('*.cs')),HERE/'Fixture.cs',*extra]
    check(subprocess.run(cmd,cwd=dest,env=env,timeout=40).returncode==0,'BCL compilation')
    rt = dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))
    (dest/'Test.runtimeconfig.json').write_text(json.dumps(dict(runtimeOptions=rt)))
    return dest,env


def drive(compiled, mode):
    dest,env = compiled
    out = dest/mode/'capture'
    out.mkdir(parents=True)
    head = runpy.run_path(str(ROOT/'policy110/head.py'))
    model = head['migrate']()
    for index in (0,1):
        item = dict(index=index,game='fixture'+str(index),start=0,slot=index,
                    weights=head['encode'](model).decode(),model=head['digest'](model))
        (out.parent/f'packet{index}.json').write_bytes(head['encode'](item))
    subprocess.run([DOT,dest/'Test.dll',mode],env=dict(env,N8_RESEARCH_OUTPUT=str(out)),cwd=out.parent,
                   check=True,timeout=20)
    return out


def audit(base, out):
    from copy import deepcopy
    from review import review,decode,digest
    files = {p.name:p.read_bytes() for p in base.iterdir()}
    same = {p.name:p.read_bytes() for p in out.iterdir() if p.name!='columns.jsonl'}
    check(files==same,'observer changed original bytes')
    jobs = [dict(episode='fixture'+str(i),opening='same',geometry='line') for i in range(2)]
    streams = [[decode(line) for line in (out/(f+'.jsonl')).read_bytes().splitlines()]
               for f in ('events','runtime','columns')]
    stats = review(jobs,*streams)
    check(stats==[dict(requests=3,noRankReturns=2,resumed=1),dict(requests=4,noRankReturns=1,resumed=1)],
          'fixture coverage')
    events, runtime, rows = streams
    proposals = [e['data']['sample'] for e in events if e['kind']=='proposal']
    counters = [p['counter'] for p in proposals]
    check(counters==[0,2,4,1,3,5,7],'draw sequence')
    check([len(r['reach']) for r in rows]==[6,6,6,0,6,0,6],'empty calls')
    options = [decode(e['data']['wire']) for e in runtime if e['channel']=='route_inputs']
    check(options[1]['packet']==options[4]['packet'] and rows[1]['reach']!=rows[4]['reach'] and
          rows[1]['graph']!=rows[4]['graph'],'same descriptors, different far edge')
    check(any(e['channel']=='actions' and e['data']['reason']=='native_deadline' and
              e['frame']==362 for e in runtime),'same-frame expiry')
    refused = []

    def reject(label, mutate):
        copy = deepcopy(streams)
        mutate(*copy)
        try:
            review(jobs,*copy)
        except (ValueError,KeyError):
            refused.append(label)
            return
        raise AssertionError('accepted '+label)

    for k,v in dict(seat='h1',frame=2,seq=2,call=2,ordinal=2,game='fixture1',
                    binding=rows[1]['binding'],graph=rows[4]['graph'],reach=rows[4]['reach']).items():
        reject('wrong '+k,lambda e,r,c:c[0].update({k:v}))
    reject('missing column',lambda e,r,c:c[0].pop('reach'))
    reject('empty instead of absent',lambda e,r,c:c[0].update(reach=[]))
    reject('lost empty',lambda e,r,c:c.pop(3))
    reject('duplicate',lambda e,r,c:c.insert(1,c[0]))
    reject('reorder',lambda e,r,c:c.insert(0,c.pop(1)))
    reject('cache row',lambda e,r,c:c.insert(2,dict(c[0],frame=2,ordinal=3)))
    reject('no graph',lambda e,r,c:e.pop(0))
    reject('wrong proposal',lambda e,r,c:next(x for x in e if x['kind']=='proposal')['data']['ticket'].update(call=2))
    reject('no endpoint',lambda e,r,c:e.remove(next(x for x in e if x['kind']=='life_endpoint')))
    reject('rank identity',lambda e,r,c:next(x for x in r if x['channel']=='ranks')['data'].update(id=52))

    def shuffle(e,r,c):
        offer = next(x for x in r if x['channel']=='route_inputs')['data']
        w = decode(offer['wire'])
        w['packet']['rows'].reverse()
        offer['wire'] = json.dumps(w,separators=(',',':'))
        offer['binding'] = digest(offer['wire'].encode())
    reject('rebound row ids',shuffle)
    return dict(stats=stats,negative=len(refused),sameFiles=len(files),counters=counters,
                columns=digest((out/'columns.jsonl').read_bytes()),original=digest(files['runtime.jsonl']),
                events=digest(files['events.jsonl']))


def main():
    original_files = original()
    updated = project(original_files)
    changed = {k:sha256(v.encode()).hexdigest() for k,v in updated.items() if v!=original_files[k]}
    check(set(changed)=={'HunterPatrol','ChoiceBridge'},'projection scope')
    for k in changed:
        try:
            project(dict(original_files,**{k:original_files[k]+' '}))
        except ValueError:
            continue
        raise AssertionError('source identity')
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='context-tap-') as tmp:
        control = drive(build(Path(tmp),original_files,False),'pair')
        observed = build(Path(tmp),updated,True)
        report = audit(control,drive(observed,'pair'))
        faults = dict(far=1,dead=2,wrong=0,clock=0)
        for mode,n in faults.items():
            capture = drive(observed,mode)
            check(len((capture/'columns.jsonl').read_bytes().splitlines())==n,mode+' partial rows')
            check((capture/'events.jsonl').read_bytes().count(b'"kind":"choice"')==n,mode+' partial choices')
    print(json.dumps(dict(report,status='PASS_BCL_ONLY',projected=changed,fixtureFaultPrefixes=faults,
                          sourceFaults=2),sort_keys=True,separators=(',',':')))


if __name__=='__main__':
    main()
