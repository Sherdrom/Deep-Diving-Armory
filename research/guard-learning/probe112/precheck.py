"""Development mutations apply to isolated, explicitly synthetic files only."""
import copy, json, shutil, sys, traceback
from pathlib import Path
from assemble import root,put,sha,need,read,hashes,TEST,ARCHIVE,PRIOR
import fixture,audit,package


def rejected(label,fn,expected):
    try:fn()
    except ValueError as e:
        need(expected in str(e),label+' wrong reason '+str(e))
        return str(e)
    raise ValueError(label+' accepted')


def negatives(p):
    results={}
    event=p/'fixture/events.jsonl'
    original=event.read_bytes()
    def mutation(key,op,reason):
        events=audit.rows(event)
        op(events)
        try:
            fixture.journal(event,events)
            results[key]=rejected(key,lambda:audit.accept(p,True),reason)
        finally:event.write_bytes(original)
    def first(a,k):return next(e for e in a if e['kind']==k)
    mutation('111-order',lambda a:a.insert(0,a.pop(1)),'owned stream')
    mutation('missing',lambda a:a.pop(1),'multiplicity binding')
    mutation('duplicate',lambda a:a.insert(1,a[1]),'multiplicity binding')
    mutation('late',lambda a:a.insert(4,a.pop(1)),'phase order')
    mutation('cursor',lambda a:a[1]['data'].update(cursor=159),'binding identity')
    mutation('foreign-pid',lambda a:a[1].update(pid=0),'identity')
    mutation('foreign-game',lambda a:a[1]['data'].update(episode='other'),'binding identity')
    mutation('checkpoint',lambda a:a[1]['data'].update(state='other'),'binding identity')
    mutation('seat',lambda a:first(a,'neural')['data']['ticket'].update(seat='h1'),'receipt identity')
    mutation('draw',lambda a:first(a,'neural')['data'].update(counter=161),'receipt identity')
    mutation('probability',lambda a:first(a,'neural')['data']['evaluation']['probabilities'].extend([.2]),'distribution width')
    mutation('endpoint',lambda a:a.remove(first(a,'endpoint')),'multiplicity endpoint')
    mutation('tail',lambda a:a.pop(),'owned stream')
    for name in ['episode.json','receipt.json']:
        f=p/name
        data=f.read_bytes()
        try:
            obj=json.loads(data)
            if name=='episode.json':obj['requests'].pop()
            else:obj['status']='PASS'
            put(f,obj)
            results[name]=rejected(name,lambda:audit.accept(p,True),name+' mismatch')
        finally:f.write_bytes(data)
    results['promote']=rejected('promote',lambda:audit.accept(p,False),'release identity')
    return results


def zero(p,t):
    # A separate purely synthetic no-request team still reaches exactly one verdict.
    q=t/('zero-'+p.name)
    shutil.copytree(p,q)
    d=q/'fixture'
    ev=[e for e in audit.rows(d/'events.jsonl') if e['kind'] not in ('choice','neural')]
    for e in ev:
        if e['kind']=='done':e['data']['cursor']=160
        if e['kind']=='endpoint':e['data']['decisions']=0
    fixture.journal(d/'events.jsonl',ev)
    tape=[x for x in audit.rows(d/'runtime.jsonl') if x['channel'] in ('starts','closure','senses','positions')]
    for i,x in enumerate(tape,1):
        x['ordinal']=i
        if x['channel']=='closure':x['data']['counts']={'h0':0,'h1':0}
    fixture.journal(d/'runtime.jsonl',tape)
    for k in 'route_inputs ranks actions closure'.split():
        fixture.journal(d/(k+'.jsonl'),[x['data'] for x in tape if x['channel']==k])
    for name in ['episode.json','receipt.json']:(q/name).unlink()
    r=audit.issue(q,True)
    audit.accept(q,True)
    need(r['stats']['episodes']==1 and r['stats']['requests']==0 and r['result']['states']['terminal'],'zero denominator')
    return r['stats']


def run(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists() and not (p/'precheck.json').exists(),'closed')
    f=fixture.make(t)
    report=audit.issue(f,True)
    need(report==audit.accept(f,True) and report['status']=='FIXTURE_ONLY' and
         [report['stats'][k] for k in ('requests','pg','valid','chains','empty','singleton')]==[10,8,7,5,1,1],
         'full receiver')
    negative=negatives(f)
    empty=zero(f,t)
    dest=t/(f.name+'.zip')
    package.pack(f,dest,fixture=True)
    check=package.check(dest,t/('test-'+f.name),fixture=True)
    # The admission proof is frozen along with the exact full-flow synthetic specimen.
    source={k:v for k,v in hashes(f).items() if k.startswith(('source/','probe111/'))}
    need(source=={k:v for k,v in hashes(p).items() if k.startswith(('source/','probe111/'))},'different readers')
    summary=dict(verified=True,negative=negative,zero=empty,fixture=report['stats'],source=source,entry=read(p/'engine.json')['Probe.dll'],
                 check=check,fixtureReceipt=sha(f/'receipt.json'),fixtureArchive=sha(dest),
                 fixtureAssembly=sha(t/'bin/Flow.dll'),groups=6+10+len(negative)+1+2+2,children=7,
                 stop111=dict(package=ARCHIVE,diagnostic=sha(t/PRIOR/'diagnostic.json'),freeze=sha(t/PRIOR/'freeze.json')))
    need(summary['groups']<=40,'groups')
    shutil.copytree(f,p/'testflow')
    put(p/'precheck.json',summary)
    print(summary['fixture'],summary['zero'],len(negative),check,summary['groups'])


if __name__=='__main__':
    t=root(sys.argv[1])
    try:run(t)
    except BaseException:
        with (t/'development.txt').open('a') as f:f.write(traceback.format_exc())
        raise
