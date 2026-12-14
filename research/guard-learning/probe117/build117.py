"""Generate only in the scratch root. No game invocation."""
import shutil,sys,subprocess
from types import FunctionType
from zipfile import ZipFile
from release117 import *
HERE=Path(__file__).resolve().parent
PREV=HERE.parent/'probe116'
sys.path.insert(0,str(PREV))
import build116 as b
import adapt116 as a
import plan116 as h
from adapt116 import once

def generate(p,old):
    # Supply a private copy of the release constants to the unmodified trust generator.
    other=FunctionType(a.trust.__code__,dict(vars(a),NATIVE=frozenset([PIN]),TESTS={'fixture':FPIN}))
    FunctionType(a.generate.__code__,dict(vars(a),trust=other))(p,old)
    src=p/'source'
    text=(PREV/'plan116.py').read_text()
    text=text[:text.index('TESTS=')]+f"TESTS={{'fixture':'{FPIN}'}}\nNATIVE=frozenset(['{PIN}'])\n"+text[text.index('B=SimpleNamespace()'):]
    (src/'plan116.py').write_text(text)
    shutil.copyfile(PREV/'port116.py',src/'port116.py')
    s=(src/'verify115.py').read_text()
    s=once(s,'from reader114 import need,','from reader114 import compare_file,need,')
    s=once(s,'    d,w,finish,job,ref=legacy_inputs(p,fixture)','''    import release117
    release117.identity(p,fixture)
    d,w,finish,job,ref=legacy_inputs(p,fixture)''')
    # Replay the four failed fixture barriers with the fixture's exact scope. Never change
    # the active reader or allow switching a live session's bound plan.
    s=once(s,'    try:validate(d,w,TEST,True)',f'''    from types import SimpleNamespace
    negative=SimpleNamespace(**dict(vars(B),episode='{TEST}',pin='{FPIN}',scope='fixture'))
    call=FunctionType(validate.__code__,dict(globals(),tail=FunctionType(tail.__code__,dict(globals(),B=negative))))
    try:call(d,w,negative.episode,True)''')
    for k in ('verify115.py','audit.py'):(src/k).write_text(s)
    for f in src.glob('*.py'):compile(f.read_text(),str(f),'exec')

def build(t):
    pins(t/'request',False)
    for k,hsh in PACKS.items():
        arc=b.base.ARCH/(k+'.zip')
        need(sha(arc)==hsh and sha(t/k/'receipt.json')==RECEIPTS[k],k)
        with ZipFile(arc) as z:
            need(z.read(k+'/receipt.json')==(t/k/'receipt.json').read_bytes(),k+' receipt')
            if k==E:
                for f in PREV.iterdir():
                    name=f.name if f.name in ('README.md','verify.sh') else 'source/'+f.name
                    need(f.read_bytes()==z.read(k+'/'+name),name)
    need(not (t/'build.lock').exists(),'fresh')
    (t/'build.lock').touch(exist_ok=False)
    FunctionType(b.prepare.__code__,dict(vars(b),generate=generate))(t)
    p=t/'evidence'
    g=t/'tree'
    src=p/'source'
    for k in ('release117.py','reload117.py'):shutil.copyfile(HERE/k,src/k)
    subprocess.run(['clang','-arch','x86_64','-I',p/'probe108','-DNEGATIVE',src/'host115.c','-o',t/'bin/Negative',
        '-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror'],check=True,cwd=t)
    shutil.copyfile(t/'bin/Flow116.dll',t/'bin/Flow.dll')
    (p/'chain').mkdir()
    for k in PACKS:shutil.copyfile(t/k/'receipt.json',p/'chain'/(k+'.json'))
    data=read(p/'source.json')
    put(p/'source.json',dict(data,baseCommit=COMMIT,archives={**data['archives'],**PACKS}))
    files='entry.cs Fixture.cs probe109/Policy.cs policy110/Residual.cs probe113/Life.cs source/Session116.cs source/Trust116.cs source/Checks116.cs source/host115.c source/observe115.c probe108/host.c source/plan116.py source/port116.py source/verify115.py source/audit.py source/monitor115.py probe112/batch.py probe112/audit.py probe114/reader114.py probe111/proof.py'.split()
    put(p/'build117.json',dict(inputs={k:sha(p/k) for k in files},productionDefines=[],fixtureDefines=['OFFLINE116'],
        entry=sha(g/'Probe.dll'),fixture=sha(t/'bin/Flow.dll'),host=sha(g/'Probe'),dda=data['dda'],realPlan=PIN,fixturePlan=FPIN))
    for cmd in (['plan116.py','gate',t/'request'],['port116.py','stage',t/'request',p,PIN]):
        output=subprocess.check_output([sys.executable,'-I','-B',src/cmd[0],*cmd[1:]],timeout=10)
        need(output.decode().strip()==PIN,cmd[0])
    pins(p,False)
    f=t/'fixture-request'
    f.mkdir()
    for k in ('policy','parent','state'):shutil.copyfile(p/(k+'.json'),f/(k+'.json'))
    jobs=[dict(read(p/'jobs.json')[0],episode=TEST)]
    put(f/'jobs.json',jobs)
    put(f/'plan.json',h.plan('fixture','117/fixture',jobs,read(f/'state.json')))
    pins(f,True)
    need(not (g/'script.json').exists() and not (g/'Flow.dll').exists(),'native tree')
    print('gated, staged',PIN,'entry',sha(g/'Probe.dll'))

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'python3 -B')
    build(root(sys.argv[1]))
