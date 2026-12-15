"""Pure CPU cross-check. No scheduler imports, game binaries, updates to the base or new draws."""
import ast
import hashlib
import math
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BRANCH = ROOT/'route_context'
PORT = ROOT/'route_context_port'
MODEL = '5bdc027f6b356d643c8874ad700537a1cacaa12b506b1679d863611b276fbf4c'
INPUT = 'f2b1eaf73fc8c595abf3ad445fcf391340f2cacd1aa8f041cff31912bfe975d5'


def pin(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('source drift '+path.name)
    return data


pin(PORT/'check.py','39a1d21c2fc63d0d87913969dd96721ea85229263105e79da997e3ab21cd2265')
pin(PORT/'RouteContextPort.cs','01edbc10a29545cabc1ef1f98d1554d52b73cd9d421e1f8c58bd21d27a73f565')
pin(ROOT/'probe109/Policy.cs','41eb77f590f64b5afefb477ac914832c691697b853cac40add6e45a78ecbeeb1')
pin(ROOT/'policy110/head.py','27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba')
pin(BRANCH/'branch.py','9bfeeec0d0f1a0fbce8b5a2272572c6b2a37cd0a7f53233aba2e89965f7113e8')
port = runpy.run_path(str(PORT/'check.py'))
decode, same = port['decode'], port['same']
sys.path.insert(0,str(BRANCH))
import branch
from branch import head, require


def examples():
    # Load the exact frozen hand example, not check.run or effect.bank (which checks gradients).
    path = BRANCH/'check.py'
    tree = ast.parse(pin(path,'97237b036fd53e578c76823679b70c636be0afa843ccb5d84978b79ec61a6457'))
    body = [n for n in tree.body if (isinstance(n,ast.FunctionDef) and
            n.name in ('hand_example','hand_update','forward')) or
            (isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and
             n.targets[0].id in ('PUBLICATION','ANCHOR'))]
    env = dict(math=math,branch=branch,head=head,require=require)
    exec(compile(ast.Module(body=body,type_ignores=[]),str(path),'exec'),env)
    return env


reference = examples()
ANCHOR = reference['ANCHOR']


def snapshots():
    name, digest = reference['PUBLICATION']
    publication = decode(pin(port['LIB']/name,digest))
    same(publication['head'],dict(state=ANCHOR,model=MODEL,step=95,cursor=5401),'published head')
    require(publication['status']=='PASS','publication')
    source = publication['archive']
    with port['archive'](source['file'],source['sha256']) as z:
        receipt = z.read('evidence/receipt.json')
        require(head.sha(receipt)==publication['receipt'] and
                decode(receipt)['training']['parent']==publication['head'],'receipt')
        parent = head.restore(decode(z.read(publication['member'])),ANCHOR)
    blank = branch.attach(parent,ANCHOR)
    sample, _ = reference['hand_update'](blank)
    versions = [blank,branch.widen(blank,16),sample,branch.widen(sample,16)]
    same([b['updates'] for b in versions],[0,0,6,6],'fixture steps')
    for b in versions:
        same(b['base'],parent,'frozen base')
        branch.restore(head.encode(b),head.digest(b),ANCHOR)
    return versions


def negative(b):
    # Exercise nested checks even when the outer hash has been recomputed by the harness.
    for field, value, reason in (
        ('feature','other/1','context version'),('schema','other/1','context version'),
        ('width',33,'width'),('width',16,'tensor length'),('theta',b['theta'][:-1],'tensor length'),
        ('velocity',[1e7]+b['velocity'][1:],'tensor range'),
        ('theta',[.75]+b['theta'][1:],'initial hidden'),
        ('theta',b['theta'][:-1]+[.1],'initial output'),('updates',1,'branch history'),
        ('anchor','0'*64,'checkpoint digest'),
        ('base',dict(b['base'],cursor=0),'checkpoint digest'),
        ('unexpected',True,'unexpected or duplicate key')):
        yield dict(value=dict(b,**{field:value}),reason=reason)


def cases():
    x, mask, reach = reference['hand_example']()
    for draw in (None,0.,.5,.515,math.nextafter(1.,0.),math.nextafter(.5,0.)):
        yield x,mask,reach,draw
    yield [],[],[],.8
    yield [x[0]],[True],[1.],.999
    yield x,[True,False],reach,.999
    yield x,[False,True],reach,0.
    yield x,mask,None,.515
    rows = [[i/63,1-i/63,0.,1/(1+i%6),1.,(i%5+1)/5] for i in range(64)]
    for bits in ([True]*64,[i%3==1 for i in range(64)],[False]*63+[True]):
        yield rows,bits,[(i+1)/64 for i in range(64)],.627


def feed(versions):
    data, records, _ = port['inputs']()
    same(head.sha(data),INPUT,'route input stream')
    lines = [head.encode(dict(anchor=ANCHOR,model=MODEL,branches=versions,
                              pins=list(map(head.digest,versions)),negative=list(negative(versions[0]))))]
    tests = list(cases())
    for x,m,z,u in tests:
        lines.append(head.encode(dict(rows=x,mask=m,reach=z,draw=u)))
    it = iter(port['ref']['projected']())
    records = iter(records)
    for raw in data.splitlines():
        row = decode(raw)
        if 'ids' not in row:
            game, _, _, counter, rows = next(records)
            (g,n,x,u), _, reach, _ = next(it)
            same([game,counter,rows],[g,n,x],'projection identity')
            same(row['rows'],x,'values')
            same(row['game'],head.digest(game),'game')
            mask = [True]*len(x)
            row.update(mask=mask,draw=u)
            tests.append((x,mask,reach,u))
        lines.append(head.encode(row))
    require(next(records,None) is None and next(it,None) is None,'unmatched reference')
    return b''.join(lines),tests


def run_cpu(data):
    dotnet = Path('/usr/local/share/dotnet/dotnet')
    csc = dotnet.parent/'sdk/11.0.101/Roslyn/bincore/csc.dll'
    refs = Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='route-cpu-') as path:
        env = dict(HOME=path,TMPDIR=path,DOTNET_CLI_HOME=path,PATH='/usr/bin:/bin',
                   DOTNET_PROCESSOR_COUNT='1',DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',
                   DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0')
        subprocess.run([dotnet,csc,'-nologo','-noconfig','-nostdlib+','-optimize+','-parallel-',
                        '-deterministic+','-langversion:latest','-target:exe','-out:Audit.dll',
                        *('-r:'+str(p) for p in sorted(refs.glob('*.dll'))),
                        ROOT/'probe109/Policy.cs',ROOT/'policy110/Residual.cs',PORT/'RouteContextPort.cs',
                        HERE/'RouteContextCpu.cs',HERE/'Audit.cs'],env=env,cwd=path,check=True,timeout=45)
        rt = dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))
        (Path(path)/'Audit.runtimeconfig.json').write_bytes(head.encode(dict(runtimeOptions=rt)))
        return subprocess.run([dotnet,'Audit.dll'],cwd=path,env=env,input=data,stdout=subprocess.PIPE,
                              check=True,timeout=60).stdout


def main():
    versions = snapshots()
    data, tests = feed(versions)
    out = run_cpu(data)
    header, *results = map(decode,out.splitlines())
    same(len(results),len(tests),'output count')
    same(header,dict(negatives=47),'negative coverage')
    errors = dict(scores=0.,probabilities=0.,probability=0.)
    digest = hashlib.sha256()
    for i, ((rows,mask,z,u), actual) in enumerate(zip(tests,results)):
        same(actual['order'],i,'order')
        # System.Text.Json writes the binary64 value 1.0 as the number 1.
        col = actual['reach']
        if col is not None:
            require(all(map(head.real,col)),'numeric column')
            col = list(map(float,col))
        same(col,z,f'call {i} column')
        old = head.forward(versions[0]['base']['model'],rows,mask)[:3]
        old += (head.pick(old[1],old[2],u),)
        for j, col in ((0,z),(1,z),(2,None),(3,None),(2,z),(3,z)):
            expected = reference['forward'](versions[j],rows,mask,col,u)
            label = f'call {i} model {j} reach {col is not None}'
            if j < 2 or col is None:
                require(expected==old,label+' Python fallback')
                got = actual['baseline']
            else:
                got = actual['expanded']
            scores, p, greedy, (index,probability) = expected
            same([got['greedy'],got['index']],[greedy,index],label+' action')
            for k, a, b in (('scores',scores,got['scores']),('probabilities',p,got['probabilities']),
                            ('probability',[probability],[got['probability']])):
                require(len(a)==len(b),label+' shape')
                for x,y in zip(a,b):
                    err = abs(x-y)
                    require(err<=2e-12,label+' '+k)
                    errors[k] = max(errors[k],err)
        digest.update(head.encode(actual))
    same([results[3][k]['index'] for k in ('baseline','expanded')],[1,1],'draw .515')
    same([results[5][k]['index'] for k in ('baseline','expanded')],[0,1],'same draw change')
    same([results[0][k]['greedy'] for k in ('baseline','expanded')],[0,1],'greedy tie change')
    same(head.digest(versions[0]['base']),ANCHOR,'state changed')
    print(head.encode(dict(status='PASS_OFFLINE',frozen=ANCHOR,branches=list(map(head.digest,versions)),
                           sealedCalls=624,positions=21233,fixtures=len(tests)-624,negative=header['negatives'],
                           comparisons=len(tests)*6,maxAbsError=errors,actionMismatches=0,
                           outputSha256=digest.hexdigest())).decode(),end='')


if __name__ == '__main__':
    main()
