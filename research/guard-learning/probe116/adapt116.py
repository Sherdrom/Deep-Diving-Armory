"""Exact, checked substitutions over the authenticated 115 sources. Only private outputs."""
from pathlib import Path
import re,shutil
from plan116 import TESTS,NATIVE,ANCHOR,SYNTHETIC,need

HERE=Path(__file__).resolve().parent

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a)
    return s.replace(a,b)

def managed(s):
    s=once(s,'state=Session111.State','state=port.State')
    s=once(s,'static Session111 port;','static Session116 port;')
    s=once(s,'''port=new Session111(bytes,File.ReadAllBytes("state.json"),File.ReadAllBytes("original.json"),
                job.GetProperty("episode").GetString());''','''port=new Session116(bytes,File.ReadAllBytes("state.json"),File.ReadAllBytes("original.json"),
                job.GetProperty("episode").GetString(),File.ReadAllBytes("plan.json"),File.ReadAllBytes("parent.json"),
                File.ReadAllBytes("jobs.json"));''')
    s=once(s,'worlds,policy=policyHash,cursor=port.Cursor','''worlds,policy=policyHash,cursor=port.Cursor,
                 plan=port.Plan,state=port.State,start=port.Start,step=port.Step,seed=port.Seed''')
    return s.replace('Session111 and DecisionPort','Session116 and DecisionPort')

def trust():
    def literals(items):return ','.join('"'+x+'"' for x in sorted(items))
    return f'''static class Trust116 {{
    internal const string Anchor="{ANCHOR}", Synthetic="{SYNTHETIC}";
#if OFFLINE116
    internal const string Scope="fixture";
    internal static readonly string[] Approved=new string[]{{{literals(TESTS.values())}}};
#else
    internal const string Scope="native";
    internal static readonly string[] Approved=new string[]{{{literals(NATIVE)}}};
#endif
}}
'''

def generate(p,old):
    dest=p/'source'
    dest.mkdir()
    for k in ('monitor115.py','host115.c','observe115.c'):
        shutil.copyfile(old/'source'/k,dest/k)
    for k in ('Session116.cs','plan116.py','Checks116.cs'):
        shutil.copyfile(HERE/k,dest/k)
    (dest/'Trust116.cs').write_text(trust())
    for k in ('entry.cs','Fixture.cs'):
        s=managed((old/k).read_text())
        if k=='Fixture.cs':
            s=once(s,'            Boot(job.GetProperty','''            Checks116.Run(job,Script);
            Boot(job.GetProperty''')
        (p/k).write_text(s)
    # Bind once before importing legacy functions. The original modules cannot see another case.
    def change(k,fn):
        f=p/k
        s=fn((old/k).read_text())
        s,n=re.subn(r'\b160\b','B.cursor',s)
        need(n>0,k+' cursor anchors')
        s=("if __name__=='__main__':\n    import sys, pathlib\n    sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))\n" if k.startswith("source/") else "")+"from plan116 import B\n"+s
        compile(s,k,'exec')
        f.write_text(s)
    def proof(s):
        s=re.sub(r"^MODEL='[0-9a-f]{64}'$", 'MODEL=B.model',s,flags=re.M)
        s=re.sub(r"^STATE='[0-9a-f]{64}'$", 'STATE=B.state',s,flags=re.M)
        s=once(s,"cp['seed']==110 and cp['step']==8","cp['seed']==B.seed and cp['step']==B.step")
        return once(s,'    head.restore(cp,STATE)', '''    import plan116
    plan116.check(p,B.scope=='fixture')
    head.restore(cp,STATE)''')
    def receiver(s):
        s=once(s,"KEY='p114-27255-01'","KEY=B.episode")
        s=once(s,"TEST='fixture-only-114'","TEST=B.episode")
        s=once(s,"need(intent['fixture'] is fixture","need(intent['behaviorPlan']==B.pin and intent['fixture'] is fixture")
        s=once(s,"    frozen=read(p/'freeze.json')","""    import plan116
    plan116.check(p,fixture)
    frozen=read(p/'freeze.json')
    need(frozen['behaviorPlan']==B.pin and frozen['behaviorStep']==B.step,'plan freeze')""")
        s=once(s,'def products(p,fixture):',"""def behavior_binding():
    return dict(state=proof.STATE,policy=proof.MODEL,start=B.cursor)

def products(p,fixture):""")
        s=once(s,"state=proof.STATE,policy=proof.MODEL,start=160,entries=[entry]","entries=[entry],**behavior_binding()")
        return once(s,'assembled=digest(assembled),freeze=', 'behaviorPlan=B.pin,behaviorStep=B.step,assembled=digest(assembled),freeze=')
    def verify(s):
        s=once(s,"KEY='p115-27255-01'","KEY=B.episode if B.scope=='native' else None")
        s=once(s,"TEST='fixture-only-115'","TEST=B.episode if B.scope=='fixture' else None")
        s=once(s,"    clear,done=events[-2:]","""    clear,done=events[-2:]
    need((B.scope=='fixture') is fixture and B.episode==game and
         all(done['data'][k]==x for k,x in dict(plan=B.pin,state=B.state,start=B.cursor,seed=B.seed,step=B.step).items()),
         'terminal plan')""")
        return once(s, 'from pathlib import Path', """from pathlib import Path
if __name__=='__main__':
    import plan116
    plan116.bind(Path.cwd(),sys.argv[1:]==['fixture'])""")
    change('probe111/proof.py',proof)
    change('probe112/audit.py',lambda s:s[:s.index('def compute(p,fixture):')]+s[s.index('def compare_file('):s.index('def issue(')])
    change('probe114/reader114.py',receiver)
    change('source/verify115.py',verify)
    # CLI wrapper installed separately. Keep both historical reader identity files identical.
    shutil.copyfile(dest/'verify115.py',dest/'audit.py')
    def batch(s):
        # As in run115, only a reviewed runner may supply preflight and the 115 monitor.
        s=s[:s.index('from assemble import')]+"""def gate(t):
    raise RuntimeError('requires a separately reviewed 115 preflight and monitor')

"""+s[s.index('def seal(t):'):]
        s=once(s,"'policy.json','original.json','state.json','jobs.json'","'policy.json','original.json','state.json','jobs.json','plan.json','parent.json'")
        s=once(s,'sandbox=sha(p/\'sandbox.sb\'),model=MODEL','sandbox=sha(p/\'sandbox.sb\'),behaviorPlan=B.pin,behaviorStep=B.step,model=B.model')
        s=once(s,'state=STATE,cursor=','state=B.state,cursor=')
        s=once(s,'POLICY_SHA256=MODEL','POLICY_SHA256=B.model')
        s=once(s,'policy=MODEL,entry=', 'behaviorPlan=B.pin,policy=B.model,entry=')
        s=s.replace('    check(t,w)','''    check(t,w)
    import plan116
    plan116.check(p,False)
    for k in ('plan.json','parent.json'):need(sha(g/k)==sha(p/k),k)''')
        return s[:s.index("if __name__=='__main__':")]
    change('probe112/batch.py',batch)
    # Historical Session111 and 115 fixture assembly are not compilation inputs.
    need('Session111' not in (p/'entry.cs').read_text(),'old session')
    for k in ['probe111/proof.py','probe112/audit.py','probe114/reader114.py','source/verify115.py','probe112/batch.py']:
        s=(p/k).read_text()
        need(not re.search(r'\b160\b|845c2264fd5c|46a6b90bd767|step.\]==8',s),'fixed binding '+k)
