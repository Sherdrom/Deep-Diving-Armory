"""Review boundary for striped captures. No launcher, optimizer or code from incoming archives."""
import hashlib
import json
import math
import re
import sys
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'policy110'))
import head


BASE = '5cbaee7d9c6150cd232dd2bab04abf0f1064dbb6968d126710baeab7ac344c39'
ROOT = 'bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9'
POLICY = '5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01'
TREE = 'cbff7555077e482dd8ad35d844dac4541fcd434495a356c9ca8d4ba9fd9f2d50'
FIRST = '5257d0a0b975546c1969b057e0b16fd14cce75d64da8f40a0e8c6b64cb34563b'
GUARD = '4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
BATCH = 'p128-27255-pair-01'
KEYS = ['P1', 'P2']
need, encode, key, sha = head.need, head.encode, head.digest, head.sha


def raw(blob):
    return json.loads(blob, object_pairs_hook=head.strict,
                      parse_constant=lambda _: need(False, 'nonfinite'))


def canon(blob):
    doc = raw(blob)
    need(encode(doc) == blob, 'canonical JSON')
    return doc


def get(p):
    return canon(p.read_bytes())


def save(p, doc):
    with p.open('xb') as f:
        f.write(encode(doc))


def names(batch, games, fixture):
    need(type(games) is list and len(games) == 2, 'two jobs')
    ids = [batch, *games]
    need(all(type(x) is str and re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', x)
             and x.startswith('fixture-') == fixture for x in ids)
         and len(set(ids)) == 3, 'distinct identities or scope')
    return ids


def clean_name(s):
    need(s and '\\' not in s and not s.startswith('/') and '..' not in s.split('/')
         and str(PurePosixPath(s)) == s, 'member path')
    return s


@contextmanager
def archive(store, ref):
    name = clean_name(ref['file'])
    need('/' not in name and name.endswith('.zip'), 'archive name')
    p = store / name
    need(not p.is_symlink() and p.is_file(), 'archive file')
    stream = p.open('rb')
    try:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
        need(h.hexdigest() == ref['sha256'], 'archive pin')
        with ZipFile(stream) as z:
            need(len(z.namelist()) == len(set(z.namelist())), 'duplicate ZIP member')
            for info in z.infolist():
                clean_name(info.filename.rstrip('/'))
                need((info.external_attr >> 16) & 0o170000 != 0o120000, 'symlink')
            yield z
    finally:
        stream.close()


def source(fetch, cp, chain, digest, fixture):
    """Rebuild the signed interval from the two ordered raw streams, never from an update."""
    docs = {k: canon(fetch(k+'.json')) for k in
            ('plan','jobs','permit','freeze','spent','bindings','signed','receipt')}
    o, b, s, r = [docs[k] for k in ('plan','bindings','signed','receipt')]
    a = docs['freeze']
    tag = 'fixture' if fixture else 'native'
    games = [j['episode'] for j in o['jobs']]
    names(o['batch'], games, fixture)
    need(o['scope'] == tag and o['schema'] == 'striped-capture/1' and o['guard'] == GUARD
         and o['scenario']['seed'] == 27255 and o['scenario']['lifeRule'] == 'n8-single-life/1'
         and o['native'] == o['training'] == [] and o['delayMs'] == 4000
         and o['lineage'] == key(chain) == b['lineage'] and o['depth'] == len(chain['links'])
         and o['state'] == b['state'] == key(cp) and o['model'] == b['policy'] == cp['policy']
         and (o['cursor'], o['seed'], o['step']) == (cp['cursor'],110,cp['step']), 'capture parent')
    need(s['hash'] == b['receipt'] == key(r) and s['bindings'] == key(b)
         and s['claim'] == key(docs['spent']) and r['status'] == ('FIXTURE' if fixture else 'PASS')
         and r['technicalPass'] is (not fixture) and r['trainingEligible'] is b['trainingEligible'] is (not fixture)
         and r['authorized'] is b['authorized'] is False and r['updates'] == b['updates'] == 0
         and not r['training'] and r['accepted'] == b['denominator'] == len(b['entries']) == len(r['units']) == 2
         and len(docs['jobs']) == len(a['slots']) == 2, 'pair acceptance')
    for k in ('plan','freeze','permit','jobs'):
        need(b[k] == key(docs[k]) == docs['spent'][k], 'group '+k)
        if k != 'jobs':
            need(b[k] == r[k], 'receipt '+k)
    need(a['plan'] == key(o) == docs['permit']['plan'] and a['permit'] == b['permit']
         and a['deployment'] == b['jobs'] and docs['spent']['slots'] == key(a['slots'])
         and a['fixture'] is fixture and docs['permit']['fixture'] is fixture
         and docs['permit']['jobDigests'] == list(map(key,o['jobs'])), 'deployment')
    counts, used, multi, flight, pids = [], [], [], [], set()
    for i, folder in enumerate(KEYS):
        job, ent, unit = o['jobs'][i], b['entries'][i], r['units'][i]
        need(ent['slot'] == job['ordinal'] == unit['ordinal'] == i and ent['folder'] == folder
             and ent['episode'] == games[i] == docs['jobs'][i]['episode'] and job['pair'] == o['batch']
             and job['model'] == cp['policy'] and job['arm'] == 'L' and job['scope'] == tag
             and job['stream'] == dict(seed=110, slot=i, start=cp['cursor'], stride=2), 'slot')
        files = {}
        for label, path in [('receipt','receipt.json'),('accepted','accepted.json'),('record','episode.json'),
                            ('round','round1.json'),('spent','spent.json'),('events','events.jsonl'),('runtime','runtime.jsonl')]:
            blob = fetch(folder+'/'+path)
            need(sha(blob) == ent[label] and blob.endswith(b'\n'), 'entry '+label)
            files[label] = [raw(x) for x in blob.splitlines()] if path.endswith('jsonl') else canon(blob)
        e, u, ac, ev, rt = [files[k] for k in ('record','receipt','accepted','events','runtime')]
        need(files['spent'] == dict(docs['spent'], ordinal=i, slot=key(a['slots'][i])) and
             ent['receipt'] == ac['receipt'] == unit['receipt'] and ac['end'] <= s['end']
             and u['record'] == unit['record'] == ent['record'] and u['pid'] == unit['pid'] == e['pid']
             and e['pid'] not in pids and e['slot'] == i and e['batch'] == o['batch']
             and e['source'] == ('fixture' if fixture else 'native-development') and e['episode'] == games[i]
             and e['schema'] == 'ordered-six-striped/1' and e['checkpoint'] == key(cp)
             and e['model'] == cp['policy'] and e['step'] == cp['step'] and e['seed'] == 110
             and e['stride'] == 2 and e['start'] == cp['cursor'] and not e['authorized'] and e['updates'] == 0
             and e['evidence'] == {k:ent[k] for k in ('round','events','runtime')}, 'source binding')
        pids.add(e['pid'])
        verdict = e['verdict']
        need(verdict['complete'] is True and 0 < verdict['ticks'] <= 5400 and verdict['ticks']%30 == 0
             and len(verdict['samples']) == 1+verdict['ticks']//30 and e['reward'] == (1 if verdict['win'] else -1)
             and ev[0]['kind'] == 'boot' and ev[-1]['kind'] == 'done' and rt[-1]['channel'] == 'positions'
             and all(x['pid'] == e['pid'] for x in ev) and all(x['episode'] == e['episode'] for x in rt)
             and [n for n,x in enumerate(ev,1) if x['kind']=='life_endpoint'] == [e['terminalLine']]
             and ev[e['terminalLine']-1]['tick'] == verdict['ticks'], 'endpoint')
        reservations = [n for n,x in enumerate(ev,1) if x['kind']=='reservation']
        need(len(reservations) == e['count'] == len(e['requests']) == u['draws']
             == files['round']['trainingDraws'] == ev[-1]['data']['requests'], 'truncated')
        tickets = set()
        for k, q in enumerate(e['requests']):
            c = cp['cursor']+2*k+i
            ticket, lines = q['ticket'], q['lines']
            n = reservations[k]
            need((q['slot'],q['k'],q['counter'],q['consumed']) == (i,k,c,True)
                 and ticket['game'] == games[i] and key(ticket) not in tickets
                 and [lines[x] for x in ('reservation','proposal','choice')] == [n,n+1,n+2]
                 and [x['kind'] for x in ev[n-1:n+2]] == ['reservation','proposal','choice']
                 and all(x['data']['ticket'] == ticket for x in ev[n-1:n+2])
                 and ev[n-1]['data'] == dict(batch=o['batch'],slot=i,k=k,counter=c,ticket=ticket,model=cp['policy'],state=key(cp))
                 and ev[n]['data']['sample']['counter'] == c and ev[n]['data']['mask'] == q['mask']
                 and ev[n+1]['data']['index'] == q['index'], 'reservation sequence')
            tickets.add(key(ticket))
            used.append(c)
        counts.append(e['count'])
        multi.append(sum(sum(q['mask']) > 1 for q in e['requests']))
        flight.append(e['inFlightFrames'])
    end = cp['cursor']+2*max(counts)
    ret = dict(batch=o['batch'],counts=counts,start=cp['cursor'],next=end,stride=2,
               model=cp['policy'],state=key(cp),multi=multi,inFlight=flight,committed=False,
               used=sorted(used),skipped=sorted(set(range(cp['cursor'],end))-set(used)))
    need(encode(ret) == encode(r['retirement']) == encode(b['retirement']) and r['draws'] == len(used)
         and end < 2**63-1, 'retirement')
    need(sum(multi)>0, 'no multi-choice update')
    return dict(kind=tag, episode=o['batch'], games=games, job=chain['links'][0]['source']['job'],
                archive=digest, receipt=key(r), record=key(b), signed=key(s), plan=key(o), freeze=key(a),
                state=key(cp),policy=cp['policy'],start=cp['cursor'],draws=len(used),counts=counts,
                retired=ret['skipped'],next=end,records=[x['record'] for x in b['entries']])


def edge(prev, s, cp, model, archive_hash, pins):
    """Verify an existing transition, without computing the optimizer or reading receipt-specific fields."""
    head.restore(cp, key(cp))
    need(all(type(v) in (float,int) and math.isfinite(v) for v in cp['velocity'])
         and type(cp['velocity']) is list and len(cp['velocity']) == 64
         and type(cp['seed']) is int and cp['seed'] == prev['seed'] == 110
         and encode(cp['optimizer']) == encode(prev['optimizer']), 'optimizer state')
    need(key(cp['model']) == key(model) == cp['policy'] == pins['model'] and key(cp) == pins['state']
         and cp['step'] == prev['step']+1 and cp['step'] < 2**31
         and cp['previous'] == key(prev) == s['state'] and model['parent'] == prev['policy'] == s['policy']
         and encode(model['base']) == encode(prev['model']['base']), 'parent or step')
    counts = s['counts']
    need(len(counts) == 2 and all(type(n) is int and 0 <= n <= 1000000 for n in counts)
         and s['draws'] == sum(counts) and s['start'] == prev['cursor']
         and s['draws'] > 0 and s['next'] == cp['cursor'] == s['start']+2*max(counts) < 2**63-1
         and s['retired'] == [s['start']+2*k+counts.index(min(counts))
                             for k in range(min(counts),max(counts))], 'stripe boundary')
    need(all(y == x + cp['optimizer']['rate']*v
             for x,y,v in zip(prev['model']['theta'],model['theta'],cp['velocity'])), 'velocity vs child')
    need(set(pins) == {'model','state','receipt','proof'} and len(set(pins.values())) == 4
         and all(head.valid_sha(h) for h in [archive_hash,*pins.values()]), 'member pins')
    u = dict(kind=s['kind'], archive=archive_hash,receipt=pins['receipt'],proof=pins['proof'],
             source=key(s),previous=key(prev),parent=prev['policy'],oldVelocity=key(prev['velocity']),
             state=key(cp),policy=cp['policy'],velocity=key(cp['velocity']),optimizer=key(cp['optimizer']),
             step=cp['step'],seed=cp['seed'],start=prev['cursor'],next=cp['cursor'],updates=1)
    return dict(source=s,update=u,model=model,state=cp)


def validate(tree, review):
    req = review['request']
    fixture = req['scope'] == 'fixture'
    hops = review['hops']
    need(len(hops) == len(req['pairs']) and review['root'] == ROOT and
         review['schema'] == 'pair-review/1' and req['scope'] in ('native','fixture'), 'review')
    cut = len(tree['links'])-len(hops)
    need(cut > 0 and key(dict(tree,links=tree['links'][:cut])) == TREE, 'historical spine')
    cp = tree['links'][cut-1]['state']
    head.restore(cp, ROOT)
    need(cp['policy'] == POLICY, 'step eleven root')
    seen = {d['source']['episode'] for d in tree['links'][:cut]}
    for i,(item,w,h) in enumerate(zip(req['pairs'],hops,tree['links'][cut:])):
        s, u = h['source'], h['update']
        need(s['kind'] == req['scope'] and s['archive'] == item['capture']['sha256']
             and u['archive'] == item['update']['sha256'] and w['source'] == s and w['update'] == u
             and w['memberHashes']['proof'] == u['proof'] and w['updates'] == 1, 'review anchor')
        if not fixture and i == 0:
            need(s['archive'] == BASE and s['signed'] == FIRST and s['episode'] == BATCH, 'first native source')
        identity = names(s['episode'],s['games'],fixture)
        ids = [*identity, s['archive'], s['signed'],s['receipt'],s['record'],u['receipt'],u['archive'],*s['records']]
        need(len(set(ids)) == len(ids) and seen.isdisjoint(ids), 'reused source')
        seen.update(ids)
        expected = edge(cp,s,h['state'],h['model'],u['archive'],w['memberHashes'])
        need(encode(h) == encode(expected) and key([s,u]) == w['edge'], 'edge binding')
        cp = h['state']
    need(fixture or hops, 'no new grant for original parent')
    need(seen.isdisjoint(names(req['batch'],req['episodes'],fixture)), 'repeated batch or game')
    return cp


def plan(template, tree, review, dry=False):
    req = review['request']
    cp = validate(tree, review)
    test = dry or req['scope'] == 'fixture'
    tag = 'fixture' if test else 'native'
    prefix = 'fixture-' if dry and req['scope'] == 'native' else ''
    batch = prefix + req['batch']
    jobs = [dict(j,ordinal=i,episode=prefix+req['episodes'][i],scope=tag,pair=batch,model=cp['policy'],
                 stream=dict(seed=cp['seed'],start=cp['cursor'],stride=2,slot=i))
            for i,j in enumerate(template['jobs'])]
    return dict(template,jobs=jobs,batch=batch,parent=cp['model']['parent'],previous=cp['previous'],
                model=cp['policy'],state=key(cp),cursor=cp['cursor'],step=cp['step'],scope=tag,
                source='fixture' if test else 'native-reviewed',depth=len(tree['links']),lineage=key(tree))


def permit(o, tree):
    last = tree['links'][-1]
    test = o['scope'] == 'fixture'
    return dict(schema='striped-capture-permit/1',plan=key(o),batch=o['batch'],
                jobDigests=list(map(key,o['jobs'])),state=o['state'],model=o['model'],guard=GUARD,
                lineage=key(tree),prior=last['source']['receipt'],source=last['update']['receipt'],
                seed=110,start=o['cursor'],stride=2,engineStarts=0 if test else 2,maxParallel=2,
                maxGames=2,gamesPerProcess=1,delayMs=4000,retries=0,training=False,updates=0,fixture=test)


def base(store):
    ref = dict(file='probe128-pass-20261214-27RESgwW.zip',sha256=BASE)
    with archive(store, ref) as z:
        files = {name[9:]:z.read(name) for name in z.namelist()
                 if name.startswith('evidence/') and not name.endswith('/')}
    tree = canon(files['chain/lineage.json'])
    cp = tree['links'][-1]['state']
    need(key(tree) == TREE and key(cp) == ROOT and cp['policy'] == POLICY
         and Path(head.__file__).read_bytes() == files['policy110/head.py'], 'root or reader')
    return files, tree


def draft(store, request, code):
    files, tree = base(store)
    template = canon(files['native/plan.json'])
    need(set(request) == {'scope','batch','episodes','pairs'} and type(request['pairs']) is list, 'request')
    review = dict(schema='pair-review/1', root=ROOT, base=BASE, request=request, code=code, hops=[])
    fixture = request['scope'] == 'fixture'
    for item in request['pairs']:
        capture, update = item['capture'], item['update']
        cp = tree['links'][-1]['state']
        need(set(item) == {'capture','update'} and set(capture) == {'file','sha256','path'}
             and set(update) == {'file','sha256','paths'}, 'archive descriptor')
        with archive(store, capture) as z:
            prefix = clean_name(capture['path'])+'/'
            s = source(lambda k:z.read(prefix+k), cp, tree, capture['sha256'], fixture)
            source_plan = canon(z.read(prefix+'plan.json'))
            expected = dict(template, scope=s['kind'], batch=s['episode'], source='fixture' if fixture else 'native-reviewed',
                            model=cp['policy'], state=key(cp), depth=len(tree['links']), lineage=key(tree),
                            parent=cp['model']['parent'], previous=cp['previous'], step=cp['step'], cursor=cp['cursor'],
                            jobs=[dict(j, episode=s['games'][i], pair=s['episode'], scope=s['kind'], model=cp['policy'],
                                       stream=dict(seed=110,slot=i,start=cp['cursor'],stride=2))
                                  for i,j in enumerate(template['jobs'])])
            need(encode(source_plan)==encode(expected), 'changed scenario')
        paths = update['paths']
        need(set(paths) == {'model','state','receipt','proof'} and len(set(paths.values())) == 4, 'members')
        with archive(store, update) as z:
            need(("fixture-only" in z.namelist()) == fixture, "update domain")
            blobs = {k:z.read(clean_name(v)) for k,v in paths.items()}
        pins = {k:sha(v) for k,v in blobs.items()}
        for k in ('receipt','proof'):
            need(isinstance(raw(blobs[k]), dict) and raw(blobs[k]), 'empty external evidence')
        h = edge(cp, s, canon(blobs['state']),canon(blobs['model']),update['sha256'],pins)
        tree['links'].append(h)
        review['hops'].append(dict(source=s,update=h['update'],memberHashes=pins,updates=1,
                                   edge=key([s,h['update']])))
    o = plan(template,tree,review)
    review.update(plan=key(o),permit=key(permit(o,tree)),lineage=key(tree))
    return review, tree, o


def authority(tree,o):
    a = dict(schema='lineage-release/1',root=key(tree['root']),fixture=[],native=[],
             edges={key([h['source'],h['update']]):h['source']['kind'] for h in tree['links']})
    a[o['scope']] = [key(o)]
    return a
