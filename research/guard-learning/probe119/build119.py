"""Only the temporary tree is generated. Reuse the complete guard, decision stream and v2 reader."""
import shutil,sys,subprocess
from types import FunctionType
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release119 import *
from inputs119 import originals,h,OLD
sys.path.insert(0,str(HERE.parent/'probe116'))
import build116 as b
import adapt116 as a
from adapt116 import once

def session():
    s=(OLD/'Session118.cs').read_text().replace('Session118','Session116').replace('Pure policy host only.','Native and isolated flow builds.')
    s=once(s,'authority.GetProperty("native").GetArrayLength()==0',
        'authority.GetProperty(Trust118.Other).GetArrayLength()==0 && authority.GetProperty(Trust118.Scope).GetArrayLength()==1')
    s=once(s,'Check(test,"fixture ancestry required");','''Check(!test && n>0 && authority.GetProperty("edges").EnumerateObject().Count()==n,"native ancestry required");''')
    s=once(s,'authority.GetProperty("fixture").EnumerateArray().Any(x=>x.GetString()==Plan)',
           'authority.GetProperty(Trust118.Scope)[0].GetString()==Plan')
    s=once(s,'S(p,"scope")=="fixture" && S(p,"source")=="fixture-handwritten"',
           'S(p,"scope")==Trust118.Scope && S(p,"source")==Trust118.Source')
    s=once(s,'game.StartsWith("fixture-",StringComparison.Ordinal)',
           'game.StartsWith("fixture-",StringComparison.Ordinal)==(Trust118.Scope=="fixture")')
    return once(s,'"fixture grant"','"distribution grant"')

def trust():
    return f'''static class Trust118 {{
    internal const string Root="{h.ROOT}", Known="{h.KNOWN}", Job="{h.JOB}";
#if OFFLINE116
    internal const string Scope="fixture", Other="native", Source="fixture-handwritten", Authority="{F['authority']}";
#else
    internal const string Scope="native", Other="fixture", Source="native-reviewed", Authority="{N['authority']}";
#endif
}}
'''

def reader():
    s=(OLD/'lineage.py').read_text()
    s=once(s,"    need((HERE/'authority.sha256').read_text()==digest(trust)+'\\n','untrusted authority')",
        """    import release119 as installed
    scope='fixture' if trust.get('fixture') else 'native'
    spec=installed.R[scope]
    need(digest(trust)==spec['authority'] and trust[scope]==[spec['plan']],'untrusted authority')""")
    s=once(s,"and trust['native']==[],'offline release')",
        """and not (trust['native'] and trust['fixture']) and
         trust['edges']=={e['pin']:'native' for e in installed.R['edges']},'reviewed release')""")
    s=once(s,"    return tree,parent,old,seen,test,proof","""    need(not test and len(trust['edges'])==len(tree['links']),'native edges only')
    need({x.name for x in (p/'receipts').iterdir()}=={k+'.json' for k in proof},'receipt inventory')
    return tree,parent,old,seen,bool(trust['fixture']),proof""")
    s=once(s,"    need(fixture and pin in authority(p)['fixture'],'no execution grant')",
           "    need(authority(p)[r['scope']]==[pin],'no execution grant')")
    s=s[:s.index('def draft(')]+s[s.index('def inspect('):]
    s=s[:s.index('def cli(')]+'''if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    need(len(sys.argv)==4 and sys.argv[1]=='gate' and sys.argv[3] in ('native','fixture'),'gate DIR SCOPE')
    print(gate(Path(sys.argv[2]),sys.argv[3]=='fixture')[1])
'''
    return once(s,'import head',"sys.path.insert(0,str(HERE))\nimport head")

def stage():
    s=(a.HERE/'port116.py').read_text()
    s=once(s,"from plan116 import need,read,sha","from plan116 import need,get as read,sha\nfrom release119 import pins,chain")
    s=once(s,"'policy.json')","'policy.json','lineage.json','authority.json')")
    s=once(s,"    for name in INPUTS:","""    expected=pins(src,fixture)
    chain(src)
    for name in INPUTS:""")
    s=s[:s.index("        need(sha(data)")]+"""        need(sha(data)==expected[name[:-5]],'stage '+name)
        path.write_bytes(data)
    import shutil
    if not (p/'receipts').exists():shutil.copytree(src/'receipts',p/'receipts')
    chain(p)
"""+s[s.index("    plans.check(p,fixture)"):]
    return s

def generate(p,old):
    a.generate(p,old)
    src=p/'source'
    for k in ('release119.py','release.json','reload119.py'):shutil.copyfile(HERE/k,src/k)
    (src/'Session116.cs').write_text(session())
    (src/'Trust116.cs').write_text(trust())
    (src/'Checks116.cs').write_text('// Fixture uses the same lineage walker as the native entry.\n')
    (src/'plan116.py').write_text(reader())
    (src/'port116.py').write_text(stage())
    ref=old.parent/R['template']
    for name in ('entry.cs','Fixture.cs','probe111/proof.py','probe114/reader114.py','probe112/batch.py'):
        need(sha(p/name)==sha(ref/name),name)
    f=p/'Fixture.cs'
    f.write_text(once(f.read_text(),'            Checks116.Run(job,Script);\n',''))
    s=(ref/'source/verify115.py').read_text().replace('release117','release119')
    i=s.index('    negative=SimpleNamespace(')
    s=s[:i]+'''    from release119 import TEST as test_key,FPIN
    negative=SimpleNamespace(**dict(vars(B),episode=test_key,pin=FPIN,scope='fixture'))
'''+s[s.index('    call=FunctionType',i):]
    for k in ('verify115.py','audit.py'):(src/k).write_text(s)
    batch=p/'probe112/batch.py'
    s=batch.read_text()
    need(s.count("'plan.json','parent.json'")==3,'scheduler anchors')
    batch.write_text(s.replace("'plan.json','parent.json'","'plan.json','parent.json','authority.json','lineage.json'"))
    for f in src.glob('*.py'):compile(f.read_text(),str(f),'exec')

def build(t):
    originals(t,R)
    pins(t/'request',False)
    pins(t/'fixture-request',True)
    (t/'build.lock').touch(exist_ok=False)
    FunctionType(b.prepare.__code__,dict(vars(b),generate=generate))(t)
    p=t/'evidence'
    g=t/'tree'
    src=p/'source'
    subprocess.run(['clang','-arch','x86_64','-I',p/'probe108','-DNEGATIVE',src/'host115.c','-o',t/'bin/Negative',
        '-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror'],check=True,cwd=t)
    shutil.copyfile(t/'bin/Flow116.dll',t/'bin/Flow.dll')
    data=read(p/'source.json')
    put(p/'source.json',dict(data,baseCommit=R['commit'],archives={**data['archives'],**PACKS}))
    files='entry.cs Fixture.cs probe109/Policy.cs policy110/Residual.cs probe113/Life.cs source/Session116.cs source/Trust116.cs source/Checks116.cs source/host115.c source/observe115.c probe108/host.c source/plan116.py source/port116.py source/verify115.py source/audit.py source/monitor115.py probe112/batch.py probe112/audit.py probe114/reader114.py probe111/proof.py source/release119.py source/release.json'.split()
    put(p/'build119.json',dict(inputs={k:sha(p/k) for k in files},productionDefines=[],fixtureDefines=['OFFLINE116'],
        entry=sha(g/'Probe.dll'),fixture=sha(t/'bin/Flow.dll'),host=sha(g/'Probe'),dda=data['dda']))
    for cmd in (['plan116.py','gate',t/'request','native'],['port116.py','stage',t/'request',p,PIN]):
        output=subprocess.check_output([sys.executable,'-I','-B',src/cmd[0],*cmd[1:]],timeout=10)
        need(output.decode().strip()==PIN,cmd[0])
    pins(p,False)
    need(not (g/'script.json').exists() and not (g/'Flow.dll').exists(),'native tree')
    print('gated, staged',PIN,'entry',sha(g/'Probe.dll'))

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    external(sys.argv[2])
    build(root(sys.argv[1]))
