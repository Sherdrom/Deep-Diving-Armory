"""Run from the external package's code directory. The public verifier starts nothing."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
OUT=HERE.parent
sys.path.insert(0,str(HERE))
from evidence import BASE, FILES, PINS, Fault, need, digest, raw, read, sha, load, readonly


def save(name,value):
    with (OUT/name).open('xb') as f:
        f.write(raw(value))


def get(name):
    return read((OUT/name).read_bytes())


def run_child(which):
    import subprocess
    p=subprocess.run([sys.executable,'-I','-B',str(HERE/'audit.py'),which],capture_output=True)
    if p.returncode:
        raise Fault('child',which,p.stderr.decode().strip().splitlines()[-1][:500])
    return read(p.stdout)


def protocol(test):
    return dict(spec='n8-inflight/127V-1',base=BASE,source=PINS,
        budget=dict(signed=3,main=1,cross=1,handwritten=24,noNewGames=True,noTraining=True),
        clocks='integer t in [0, first sampled 107 stop); count events at T but omit T from duration; 60 Hz',
        new='multi consumed at t marks [t,t+1), clipped to horizon; omit empty, single and cache',
        flight='same seat/episode/sequence first actual callback to close [issued,end); include verified restoration',
        merged='union of h0 and h1, no double counting; all maximum ties; gap witness enter/seek/callback',
        scope='p115,p117,p119; complete living roster and signed raw sidecars required; stop on first mismatch',
        acceptance='exact bytes, including tickets, endpoints, closes, every covered and uncovered interval',
        verification='ordered issue-closure merge vs indexed inverse joins and independent post-frame live set',
        sources={k:sha((HERE/k).read_bytes()) for k in FILES},fixtures=digest(test),
        originals='zip and receipt pinned; original verify.sh matched receipt.json via pipefail separately')


def seal():
    import fixtures
    need(HERE.name=='code' and not (OUT/'design.json').exists(),'fresh package required')
    test=fixtures.preflight()
    need(run_child('samples')==test['positive'],'reader samples')
    save('fixtures.json',test)
    plan=protocol(test)
    save('design.json',plan)
    with (OUT/'design.sha256').open('x') as f:
        f.write(digest(plan)+'  design.json\n')


def check():
    plan=protocol(get('fixtures.json'))
    need(raw(plan)==(OUT/'design.json').read_bytes() and
         (OUT/'design.sha256').read_text()==digest(plan)+'  design.json\n','seal')
    return digest(plan)


def equal(a,b,path):
    need(type(a)==type(b),'type',path)
    if isinstance(a,dict):
        need(a.keys()==b.keys(),'keys',path)
        for k in sorted(a):
            equal(a[k],b[k],path+'/'+k)
    elif isinstance(a,list):
        need(len(a)==len(b),'length',path,len(a),len(b))
        for j,(x,y) in enumerate(zip(a,b)):
            equal(x,y,path+'/'+str(j))
    else:
        need(a==b,'value',path,str(a)[:96],str(b)[:96])


def verify():
    import sweep
    need('intervals' not in sys.modules,'non-independent reader')
    seal_id=check()
    need(get('once.json')==dict(design=seal_id,started=True),'ledger')
    episodes={}
    for spec in PINS:
        g=spec[0]
        result=sweep.analyze(load(spec))
        disk=(OUT/(g+'.json')).read_bytes()
        if disk!=raw(result):
            equal(read(disk),result,g)
            raise Fault('serialization',g)
        agg=result['stats']['both']
        episodes[g]=dict(result=sha(disk),game=result['game'],T=result['end']['T'],endpointE=result['end']['E'],
                         counts=agg['counts'],coverage=agg['flight']['frames'],
                         gaps=[w['range'] for w in agg['flight']['longest']],
                         longest=agg['flight']['maxGap'],tail=agg['flight']['tail'],
                         noNew=agg['new']['maxGap'])
    return dict(design=seal_id,spec='n8-inflight/127V-1',status='AUDIT_MATCH',episodes=episodes,
                methods=['interval union','event sweep'],consumedOldEpisodes=3,starts=0,training=0,
                synthetic=len(get('fixtures.json')['positive'])+len(get('fixtures.json')['rejected']))


def once():
    import intervals
    phase='lock'
    save('once.json',dict(design=check(),started=True))
    try:
        for spec in PINS:
            phase='main-'+spec[0]
            save(spec[0]+'.json',intervals.analyze(load(spec)))
        phase='read-only sweep'
        save('receipt.json',run_child('verify'))
    except Exception as e:
        import traceback
        save('STOP.json',dict(phase=phase,error=type(e).__name__,firstDifference=str(e)[:600],
             at=[[Path(t.filename).name,t.lineno] for t in traceback.extract_tb(e.__traceback__)],
             bound='unknown; 0..T only when T independently known',retry=False))
        raise


if __name__=='__main__':
    op,=sys.argv[1:]
    if op in ('verify','samples'):
        sys.addaudithook(readonly)
        if op=='samples':
            import fixtures,sweep
            out=fixtures.positive(sweep.analyze)
        else:
            out=verify()
        sys.stdout.buffer.write(raw(out))
    elif op=='seal':
        seal()
    elif op=='once':
        once()
    else:
        raise SystemExit('verify | samples | seal | once')
