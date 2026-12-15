"""Read-only admission of a preselected native fit or execution-check ZIP."""
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from decisions import (D, P, Z, DESIGN, audit, branch, encode, fields, game_records, key, need,
                       number, same, published)

RUN = {'fit':'fit'+D['fit']['suffix'], 'check':'chk'+D['check']['suffix']}
SOURCE = {'fit':'frozen-six/1', 'check':'frozen-branch/1'}
STATUS = {'fit':'FIT_CAPTURE_ONLY', 'check':'CHECK_EXECUTION_ONLY'}
COLLECTOR = 'ed06be14bded2a421988b12721a7a0af97c5936c959ec1c164cd652ce6b59379'
APIS = {'fit':'f9cbbe36ac189e713a1f31dc79f774286c203539ab501a8c5c1564e428cdfd31',
        'check':'132383be0096704c144e85064af4bda0e7731e31e52a2c2cc8428a744a66aa7b'}


def scope(mode, v, e, expires):
    return dict(schema=f'route-branch-{mode}-approval/1', run=RUN[mode], request=key(v),
                observation=v['observation'], evaluation=key(e), study=e['study'], collector=e['collector'],
                allow=e['allow'], seeds=D['seeds'], lanes=e['lanes'], engineStarts=2, games=4,
                delay=4, retries=0, training=False, holdout=False, updates=0, expires=expires)


def draft(mode, e, cp, receipt, branches):
    need(mode in RUN, 'unexpected window')
    fields(e, 'window', run=RUN[mode], schema=f'route-branch-{mode}-draft/1',
           training=False, updates=0, holdout=False, engineRandomnessLocked=False, seeds=D['seeds'],
           allow=audit.ALLOW, collector=COLLECTOR)
    same(key(e['registry']),audit.ALLOW,'registry')
    pub = dict(P)
    del pub['cursor']
    pub['receipt'] = '49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03'
    same(e['lanes'], {k:dict(role='L',published=pub) for k in 'ab'}, 'frozen pair')
    same(e['extension']['initial'], branch.attach(cp,P['state'],8), 'initial branch')
    same(e['extension']['receipt'], receipt, 'update receipt')
    if mode=='fit':
        need(receipt is None and not branches, 'mixed fit roles')
        states = {}
        arms = {k:dict(input='six', branch=Z) for k in 'ab'}
    else:
        need(receipt is not None and set(branches)=={'R','C'}, 'absent update')
        states = {lane:branches[role] for lane,role in D[mode]['slots'].items()}
        arms = {lane:dict(input=role, branch=key(states[lane])) for lane,role in D[mode]['slots'].items()}
        same(receipt['arms'],arms,'crossed arms')
    same(e['extension']['snapshots'], states, 'reloaded snapshots')
    same(e['study'], dict(window=mode, domain=D[mode]['domain']+'/', seed=D['seed'], start=0,
                           parent=P['state'], initial=Z, arms=arms, constant=.25 if mode=='check' else None,
                           receipt=key(receipt) if receipt else None),'design drift')


def header(z, mode, anchors, cp, receipt, branches):
    name, tag = RUN[mode], 'route-branch-'+mode
    r, h = z.receipt, z.hashes
    need(set(anchors)=={'zip','request','approval','receipt'}, 'incomplete external anchors')
    for x in anchors.values():
        audit.pin(x)
    same(z.outer['evidence/receipt.json'],anchors['receipt'],'collector receipt')
    same(key(r),anchors['receipt'],'collector encoding')
    need(not any(path.startswith(('unit-','bcl/','failed.json','pending/offline.json','eval-claim.json',
                                  'context-claim.json')) for path in h), 'mixed scope')
    inventory = audit.under(h, 'pending/')
    same(inventory.pop('request.json'),anchors['request'],'external request')
    v,e,m,build,engine = [z.get('pending/'+x+'.json') for x in ('request','eval','observation','build','engine')]
    draft(mode,e,cp,receipt,branches)
    fields(v,'scope',schema=tag+'-release/1', model=tag+'/1', cap=2, mode='pair', delay=4, groups=[['a','b']],
           evaluation=key(e),observation=key(m),files=inventory,training=False,updates=0)
    same(key(v),anchors['request'],'canonical request')
    fields(m, 'observer', schema=tag+'-source/1', evaluation=key(e), fixture=False, training=False,
           authorized=False, updates=0, managed=audit.under(inventory,'projected/'),
           readers=audit.under(inventory,'source/'))
    same(key(m['api']),APIS[mode],'collector API')
    same(key(m['api']['trial']['sources']),e['collector'],'collector source')
    same(z.outer['evidence/verify.py'], m['readers']['verify.py'], 'sealed verifier')
    fields(build,'build', entry=engine['Probe.dll'], registered=m['managed'], observer=v['helper'])
    need('fixture' not in build and e['template']['build']==m['api']['dda'], 'native build')
    for xs in (v['table'],m['workers'],r['arms']):
        need(set(xs)=={'a','b'},'lane coverage')
    claims = [p for p in h if p.endswith('-claim.json') and '/' not in p]
    same(claims,[name[:-12]+'-claim.json'],'claim inventory')
    claim = z.get(claims[0])
    expiry = claim['expires']
    need(type(expiry) is int and number(claim['at']) and 0<claim['at']<expiry,'consumption time')
    same(claim,dict(schema=tag+'-consumption/1',run=name,request=key(v),at=claim['at'],
                    expires=expiry,approval=anchors['approval']),'native claim')
    same(key(scope(mode,v,e,expiry)),anchors['approval'],'approval')
    fields(r,'scope receipt',schema=tag+'-audit/1', status=STATUS[mode],study=e['study'],
           collector=e['collector'],evaluation=key(e),request=key(v),observation=key(m),api=APIS[mode],
           authorized=False,trainable=False,trainingEligible=False,holdout=False,updates=0,trainingDraws=0)
    fields(r['native'],'native receipt',claim=key(claim),entry=build['entry'],approval=anchors['approval'])
    audit.pin(r['native']['summary'])
    return v,e,m,build,engine


def lane_records(z, mode, lane, release, cp, branches):
    v,e,m,build,engine = release
    p = 'output/'+lane+'/'
    cap = p+'capture/'
    arm = z.receipt['arms'][lane]
    table = v['table'][lane]
    docs = {k:z.by_digest(p,table[k]) for k in ('plan','jobs','permit','freeze')}
    jobs,deployments = docs['plan']['jobs'],docs['jobs']
    names = [j['episode'] for j in jobs]
    fields(docs['freeze'], 'frozen entry', name=lane, engineStarts=1, engine=key(engine),
           **{k:build[k] for k in ('host','entry','observer')})
    worker = dict(keys=names, **{k:key(docs[k]) for k in ('plan','jobs','permit')})
    same(worker,m['workers'][lane],'worker')
    same(dict(worker,freeze=key(docs['freeze'])),table,'frozen worker')
    decisions = z.get(p+'result.json')['decisions']
    need(len(set(names))==len(names)==len(deployments)==len(decisions)==len(arm['rounds'])==2,
         'two rounds per process')
    raw = audit.under(z.hashes,cap)
    same(raw,arm['raw'],'raw streams')
    pid = decisions[0]['evaluation']['pid']
    need(type(pid) is int and pid>0,'native pid')
    hosts = audit.host_rounds(z.lines(cap+'events.jsonl'),names,pid)
    streams = audit.raw_rounds(z.lines(cap+'runtime.jsonl'),names)
    games, proofs = [], []
    for i,j in enumerate(jobs):
        game = names[i]
        need(game.endswith(f'-{RUN[mode]}-{lane}-{i}-L'),'episode key')
        fields(j,'job',schema=f'route-branch-{mode}-job/1',ordinal=i,arm='L',source=SOURCE[mode],
               trainable=False,authorized=False)
        dep = deployments[i]
        fields(dep,'deployment',seed=D['seeds'][i],episode=game,opening=j['opening'],geometry=j['geometry'])
        need(key(dict(dep,episode=None))==audit.DEPLOYED[i] and
             engine[dep['start']['sub_path']]==dep['sub'],'W107 geometry')
        domain = D[mode]['domain']+'/'+game
        packet = dict(domain=domain, game=game, index=i, model=P['model'], step=P['step'],
                      schema=f'route-branch-{mode}-weights/1', weights=encode(cp['model']).decode())
        if mode=='check':
            role = D[mode]['slots'][lane]
            packet.update(column=role,branch=key(branches[role]),snapshot=encode(branches[role]).decode())
        same(z.get(p+f'packet{i}.json'),packet,'packet')
        fields(j,'packet identity',packet=key(packet),stream=dict(domain=domain,start=0))
        ev,d = next(hosts),decisions[i]
        need(d['evaluation']['pid']==pid and not d['retained'] and not d['guard']['fault'],'clearance')
        same(d['reach'],arm['rounds'][i],'native join')
        fields(ev[0]['data'],'binding',episode=game,index=i,job=key(j),deployment=key(dep),
               permit=worker['permit'],plan=worker['plan'],cursor=0,source=j['source'],
               packet=j['packet'],authorized=False)
        side = f'reach{i}.jsonl'
        data, proof = game_records(mode,lane,cp,branches,j,ev,next(streams),list(z.lines(cap+side)),
                                   raw[side],d,z.receipt['api'])
        games.append(data)
        proofs.append(proof)
    need(next(hosts,None) is None and next(streams,None) is None,'unbound round')
    return pid,games,proofs


def review(path, mode, anchors, receipt=None, branches=None):
    cp = published()
    p = Path(path)
    need(p.is_file() and p.resolve()==p.absolute(), 'ZIP path')
    games,proofs,pids = [],[],[]
    with p.open('rb') as stream:
        same(audit.digest(stream),anchors['zip'],'native ZIP')
        with zipfile.ZipFile(stream) as opened:
            z = audit.Evidence(opened)
            release = header(z,mode,anchors,cp,receipt,branches)
            for lane in 'ab':
                pid,items,rows = lane_records(z,mode,lane,release,cp,branches)
                games.extend(items)
                proofs.extend(rows)
                pids.append(pid)
    need(len(set(pids))==2 and len(set(g['game'] for g in games))==4,'identity overlap')
    record = dict(schema='paired-window-review/1',window=mode,run=RUN[mode],source=anchors,design=DESIGN,
                  publication=P['pin'],update=key(receipt) if receipt else None,inputs=key(games),
                  rounds=proofs,updates=0,officialUpdates=0)
    return cp,games,record
