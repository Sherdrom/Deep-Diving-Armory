"""Private BCL-only cache experiment. No game build, job, approval or optimizer."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
ROOT = HERE.parent
PORT = ROOT/'intent_port'
HIGH = '8b16d16080d354834cb10cc9b8fffa353e7f7d11093eba863945cbf1894f3f95'
ROUTE = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
PORT_PIN = 'dbaa024733a77b7af057e5df13ea5465fe58c8cf20afb616d3bd2f19c9005e5f'
GAME = 'intentfixture'
# Name -> (hand layout, one-shot test mode, intent head). Never choose a case from the results.
LAYOUTS = ('line','arrive','interrupt','empty','forced')
CASES = {
    'off': ('line','off','none'),
    'shadow': ('line','shadow','fit'),
    'fit': ('line','trial','fit'),
    'missing': ('line','trial','none'),
    'noKeep': ('line','noKeep','positive'),
    'noRank': ('line','noRank','positive'),
    'busy': ('line','busy','positive'),
    'wrongTicket': ('line','wrongTicket','positive'),
    'denied': ('line','denied','positive'),
    'noRenew': ('line','trial','absent'),
    'keep': ('line','trial','negative'),
    'renew': ('line','trial','positive'),
    'forced': ('forced','trial','zero'),
    'interrupt': ('interrupt','trial','positive'),
    'arrive': ('arrive','trial','positive'),
    'empty': ('empty','trial','positive'),
}


def need(value, reason):
    if not value:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def pinned(p, expected):
    b = p.read_bytes()
    need(sha(b)==expected,'identity '+p.name)
    return b


def sources():
    port = {p.name:sha(p.read_bytes()) for p in PORT.iterdir() if p.is_file()}
    need(sha(encode(port))==PORT_PIN,'intent_port including selected guard')
    pinned(ROOT/'policy110/head.py','27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba')
    return {p.name:sha(p.read_bytes()) for p in HERE.iterdir() if p.suffix in ('.cs','.py')}


def lower():
    lib = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
    item = json.loads(pinned(lib/'resident-finished-0348-bacca8d8af84b586.json',
                             'd16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0'))
    # Read precisely one published checkpoint member. No replay, match, evaluation or update data.
    with ZipFile(lib/item['archive']['file']) as z:
        raw = z.read(item['member'])
    need(sha(raw)==item['head']['state']=='ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393','parent')
    weights = json.loads(raw)['model']
    need(weights['step']==219 and sha(encode(weights))==item['head']['model']==ROUTE,'frozen route')
    return weights


def models(fit):
    # Constant heads have a separate, completely synthetic trunk. Never edit the fit model.
    weights = {k:[[0.]*(17 if k=='encoder' else 33) for _ in range(16)]
               for k in ('encoder','reset','update','proposal')}
    bank = {'fit':pinned(fit,HIGH)}
    for name,bias in [('positive',1.),('zero',0.),('negative',-1.),('absent',None)]:
        heads = dict(move=[[0.]*17])
        if bias is not None:
            heads['renew'] = [[0.]*16+[bias]]
        bank[name] = encode(dict(schema='patrol-intent/1',features='enter-prefix/1',
                                route=ROUTE,width=16,weights=weights,heads=heads))
    return bank


def inputs():
    sources()
    sys.path.insert(0,str(PORT))
    import project_intent as api
    shared = api.inputs()['fixture_sources']()
    need(sha(shared['Resident'].encode())=='5a03477629897d83893940de53ebec14b6a3e467cbbc4053c835b38643541575',
         'Resident evaluator')
    old = api.original()
    active = api.project(old)
    need(active['HunterPatrol']==old['HunterPatrol'],'old observer scope')
    # The only changed instruction of the chooser. All existing guards short-circuit first.
    guard = 'if (destination >= 0 && (destination != room || survey && !AtWaypoint()) && now < deadline)'
    active['HunterPatrol'] = api.once(active['HunterPatrol'],guard,
        guard[:-1]+''' &&
            !PatrolBridge.SandboxRenew(actor,map!.Rooms[destination].ID,
                map.Distance[room,destination],map.Links[destination].Length))''')
    active['OfflineChoice'] = (PORT/'OfflineChoice.cs').read_text()
    active['CacheGate'] = (HERE/'CacheGate.cs').read_text()
    common = dict(shared,Fixture=(HERE/'Fixture.cs').read_text())
    return dict(old,**common),dict(active,**common)


def plan(texts,bank):
    return dict(schema='intent-bcl/1',game=GAME,scope='synthetic-choices-only',port=PORT_PIN,
                source=sources(),order=list(CASES),cases=CASES,base=LAYOUTS,lower=ROUTE,
                condition=dict(seat='h0',call=2,frame=2,previous=1,atMost=1),
                models={k:sha(v) for k,v in bank.items()},counters='sample/110/2k offline only',
                units=[{k:sha(s.encode()) for k,s in group.items()} for group in texts])


def exercise(w, evidence, bank, weights, programs, fit):
    from build import DOT, compile_bcl, env
    for k in bank.keys()-{'fit'}:
        (w/k).write_bytes(bank[k])
    resource = ROOT/'duties/route-v6.json'
    pinned(resource,'ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1')
    for n, files in enumerate(programs):
        code = w/('bcl'+str(n))
        code.mkdir()
        for name,s in files.items():
            (code/(name+'.cs')).write_text(s)
        dll = code/'Fixture.dll'
        compile_bcl(dll,sorted(code.glob('*.cs')),['-define:INTENT_BCL'+(';SANDBOX' if n else ''),
                    '-resource:'+str(resource)+',DDA.HunterPatrolWeights'])
        manifest = []
        if n:
            for name,(layout,mode,kind) in CASES.items():
                params = ['-','-'] if kind=='none' else [str(fit if kind=='fit' else w/kind),sha(bank[kind])]
                manifest.append([name,layout,mode,*params])
        else:
            manifest = [['base-'+layout,layout,'off','-','-'] for layout in LAYOUTS]
        (code/'list').write_bytes(b''.join(map(encode,manifest)))
        (code/'packet0.json').write_bytes(encode(dict(index=0,game=GAME,start=0,slot=0,
                        weights=encode(weights).decode(),model=ROUTE)))
        subprocess.run([DOT,dll,code/'list'],env=dict(env(code),N8_RESEARCH_OUTPUT=str(code/'capture')),
                       cwd=code,timeout=30,check=True)
        for line in manifest:
            name = line[0]
            (code/name).rename(evidence/name)


def main():
    os.umask(0o077)
    if not ((len(sys.argv)==3 and sys.argv[1]=='run') or (len(sys.argv)==5 and sys.argv[1]=='verify')):
        raise SystemExit('usage: sandbox.py run MODEL | sandbox.py verify MODEL ZIP SHA')
    fit = Path(sys.argv[2]).resolve(strict=True)
    bank = models(fit)
    programs,weights = inputs(),lower()
    import audit
    if sys.argv[1]=='verify':
        data = pinned(Path(sys.argv[3]),sys.argv[4])
        return audit.recheck(data,plan(programs,bank),bank,weights)
    temp = Path(tempfile.gettempdir()).resolve()
    need(not temp.is_relative_to(ROOT.parents[1]),'temporary directory must be outside repository')
    job = Path(tempfile.mkdtemp(prefix='intent-sandbox-',dir=temp))
    print('private result',job,flush=True)
    evidence = job/'evidence'
    evidence.mkdir()
    frozen = encode(plan(programs,bank))
    (evidence/'plan.json').write_bytes(frozen)
    with tempfile.TemporaryDirectory(dir=temp,prefix='intent-bcl-test-') as tmp:
        exercise(Path(tmp),evidence,bank,weights,programs,fit)
    need(encode(plan(inputs(),models(fit)))==frozen,'source drift')
    raw = {p.relative_to(evidence).as_posix():p.read_bytes() for p in evidence.glob('*/*') if p.is_file()}
    receipt = audit.verify(raw,bank,weights)
    (evidence/'receipt.json').write_bytes(encode(receipt))
    pack = job/'evidence.zip'
    with ZipFile(pack,'x',compression=ZIP_DEFLATED) as z:
        for path in sorted(evidence.rglob('*')):
            if path.is_file():
                z.write(path,'evidence/'+path.relative_to(evidence).as_posix())
    print('zip',pack,sha(pack.read_bytes()))
    return audit.recheck(pack.read_bytes(),json.loads(frozen),bank,weights)


if __name__=='__main__':
    sys.modules['sandbox'] = sys.modules[__name__]
    print(json.dumps(main(),sort_keys=True,indent=2))
