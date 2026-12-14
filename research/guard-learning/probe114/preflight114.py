"""Run only a no-engine .NET assembly, then exercise the same receivers through sealed ZIPs."""
import sys, shutil, traceback
from types import FunctionType
from make114 import a,root,source,fixture_source,HERE,FILES,need,read,put,sha,hashes,base
import fixture,package
import reader114 as reader
from reader114 import TEST,rows

def pin(t):
    p=t/'evidence'
    s=source(t)
    need((p/'entry.cs').read_text()==s and (p/'Fixture.cs').read_text()==fixture_source(s),'generated source')
    (p/'source').mkdir(exist_ok=True)
    for k in FILES:shutil.copyfile(HERE/k,p/'source'/k)
    shutil.copyfile(HERE/'reader114.py',p/'source/audit.py')

def specimen(t,empty):
    # Use the 112 synthetic roster, descriptors, independent callback tape and process envelope.
    # Neither the script nor the placeholder process envelope is native evidence.
    def bind(fn,**kw):
        return FunctionType(fn.__code__,dict(vars(fixture),TEST=TEST,**kw))
    def script(p,job):
        obj=bind(fixture.script)(p,job)
        obj['frames']=[f for f in obj['frames'] if f['kind']!='endpoint' and not(empty and f['kind']=='request')]
        for f in obj['frames']:
            if f['kind'] in ('motion','sample'):f['data']={}
        return obj
    def runtime(p,events):
        if not empty:return bind(fixture.runtime)(p,events)
        def row(i,t,k,**data):return dict(episode=TEST,ordinal=i,frame=t,channel=k,data=dict(episode=TEST,**data))
        return [row(1,0,'starts',ids=fixture.IDS[:2],initial=read(p/'reference.json')[0]['initial']),
                row(2,30,'closure',end=30,sampled=30,counts=dict(h0=0,h1=0),lost=False,fallbacks=0),
                row(3,30,'senses'),row(4,30,'positions')]
    saved=t/('script-zero' if empty else 'script-flow')
    if saved.exists():
        # Offline development only. Recheck unmodified C# output after a receiver edit.
        need(read(saved/'script.json')==script(t/'evidence',read(saved/'jobs.json')[0])
             and sha(t/'bin/Flow.dll')==read(saved/'generated.json')['assembly']
             and sha(saved/'events.jsonl')==read(saved/'generated.json')['journal'],'fixture replay')
        shutil.copytree(saved,t/'synthetic')
    else:
        bind(fixture.simulate,script=script)(t)
        put(t/'synthetic/generated.json',dict(assembly=sha(t/'bin/Flow.dll'),journal=sha(t/'synthetic/events.jsonl')))
        shutil.copytree(t/'synthetic',saved)
    f=bind(fixture.make,runtime=runtime,pin=pin)(t)
    (t/'synthetic').rename(t/('inputs-'+f.name))
    return f

def reject(f):
    result={}
    def fails(label,fn,reason):
        try:fn()
        except ValueError as e:
            need(reason in str(e),label+': '+str(e))
            result[label]=str(e)[:110]
            return
        raise ValueError('accepted '+label)
    ev=f/'fixture/events.jsonl'
    original=ev.read_bytes()
    def change(name,kind,edit,why):
        journal=rows(ev)
        row=next(x for x in journal if x['kind']==kind)
        edit(journal,row)
        try:
            fixture.journal(ev,journal)
            fails(name,lambda:reader.accept(f,True),why)
        finally:ev.write_bytes(original)
    change('boot','boot',lambda a,x:a.pop(0),'owned stream')
    change('missing','binding',lambda a,x:a.remove(x),'multiplicity binding')
    change('duplicate','binding',lambda a,x:a.insert(1,x),'multiplicity binding')
    change('cursor','binding',lambda a,x:x['data'].update(cursor=161),'binding identity')
    change('wrong seat','neural',lambda a,x:x['data']['ticket'].update(seat='h1'),'receipt identity')
    change('probability','neural',lambda a,x:x['data'].update(probability=.9),'chosen probability')
    change('qualification','eligibility',lambda a,x:x['data'].update(member=True),'qualification contradiction')
    change('death','life_end',lambda a,x:x['data']['state'].update(dead=False),'unconfirmed death')
    change('identity','life_end',lambda a,x:x['data']['key'].update(id=0),'unconfirmed death')
    change('missing endpoint','life_endpoint',lambda a,x:a.remove(x),'multiplicity life_endpoint')
    change('tail','done',lambda a,x:a.pop(),'owned stream')
    fails('scope',lambda:reader.accept(f,False),'release identity')
    fails('fixture admission',lambda:reader.admission.admit(read(f/'episode.json'),read(f/'receipt.json')),'fixture isolation')
    for k in ['assembled.json','episode.json','receipt.json']:
        path=f/k
        old=path.read_bytes()
        try:
            put(path,dict(read(path),trainingEligible=True))
            fails(k,lambda:reader.accept(f,True),k+' mismatch')
        finally:path.write_bytes(old)
    return result

def run(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists() and not (p/'precheck.json').exists(),'closed')
    pin(t)
    reader.prior.edges(p)
    proof=hashes(p)
    flows=[]
    archives=[]
    for empty in (False,True):
        f=specimen(t,empty)
        s=reader.issue(f,True)
        need(reader.accept(f,True)==s and s['status']=='FIXTURE_ONLY' and not s['trainingEligible'],'test-only receipt')
        st=s['stats']
        need(st['requests']==(0 if empty else 10) and st['pg']==(0 if empty else 8) and
             s['result']['states']['removed'][0]['delay']==7 and s['decoded']['next']==(160 if empty else 170),'case')
        if not empty:
            q=read(f/'episode.json')['requests']
            need(q[-1]['seat']=='h1' and q[-1]['frame']==19 and st['beforeDeath']>0 and st['chains']>0,'teammate continues')
            errors=reject(f)
        z=t/(f.name+'.zip')
        package.pack(f,z,fixture=True)
        elapsed=package.check(z,t/('verify-'+f.name),fixture=True)
        flows.append(f)
        archives.append(dict(sha=sha(z),elapsed=elapsed))
    for f,k in zip(flows,['testflow','testzero']):shutil.copytree(f,p/k)
    summary=dict(verified=True,source=proof,entry=sha(t/'tree/Probe.dll'),fixtureAssembly=sha(t/'bin/Flow.dll'),
        receipts=[sha(f/'receipt.json') for f in flows],negative=errors,packages=archives,
        groups=10+1+len(errors)+2+6+1,children=4,legacySafety='112 small 1..6, rechecked only',native=0)
    need(summary['groups']<=40 and summary['children']<=10,'budget')
    put(p/'precheck.json',summary)
    print(summary['groups'],summary['children'],summary['receipts'])

if __name__=='__main__':
    t=root(sys.argv[1])
    try:run(t)
    except BaseException:
        with (t/'precheck-failures.txt').open('a') as f:f.write(traceback.format_exc())
        raise
