"""Static C1/C2 projection and additional per-round evidence checks. No I/O to a run."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
RESERVE = ROOT/'train_openings'
PINS = dict(c1='17d6a1641a4db5e5c151428f84137917c17552545819271914850f7cddb4506b',
            c2='be31e44b7155c73d5bf6a5177b04a105a8fa5ca4216e76c4e112ba33cf7d68ce')
MANIFEST = '74315af7f1ceadabdd8534a5850c7792504bd84815986db0fe434e73be9f5311'
BASELINE = 'ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1'
DDA = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
LANES = ('a', 'b')
SOURCE = {
    'train_openings/reserve.py': '4a8328ff9e052ad828faf8f3bdc390d5338486d571fd911ca4a54e11c88f097f',
    'native_eval/evalspec.py': 'b7ebd85c195b6b05924bf5a818def6a99315ed2be02c39c5517bcda3511c920e',
    'policy110/head.py': '27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba',
    'hotcheck/hot.py': '9fdf38b072f22dbfc1aa53aea2a04ef549ad3c08bda95cf6f6fb366cd3ea2926',
}
for path, pin in SOURCE.items():
    if hashlib.sha256((ROOT/path).read_bytes()).hexdigest() != pin:
        raise ValueError('source drift '+path)
saved = sys.path[:]
try:
    sys.path[:0] = [str((ROOT/path).parent) for path in SOURCE]
    import reserve, evalspec, head, hot
finally:
    sys.path[:] = saved
need, exact, key = head.need, evalspec.exact, head.digest
for path in SOURCE:
    need(Path(sys.modules[Path(path).stem].__file__).resolve() == ROOT/path, 'wrong helper '+path)


def approved_pairs():
    return [json.loads(reserve.pinned(RESERVE/(k+'.json'), pin), object_pairs_hook=head.strict)
            for k, pin in PINS.items()]


def _nodes(doc, rects, shifted):
    # HullList may contain rooms without any eligible Path node. Keep isolated
    # Path rooms, too: removing one changes the index used in the native tie.
    result = set()
    for w in doc.findall('WayPoint'):
        if (w.get('spawn', 'Path' if shifted else '').lower() != 'path'
                or w.get('IsDisabled', '').lower() == 'true'):
            continue
        x, y = float(w.get('x')) + 8*shifted, float(w.get('y')) - 8*shifted
        for i, (l, t, width, height) in rects.items():
            if l <= x <= l+width and t-height <= y <= t:
                result.add(i)
                break
    return sorted(result)


def topology(meta, desc):
    name = desc['layout']
    layout = reserve.Layout(meta, name)  # filelist, XML type/name and .sub digest
    doc = ET.fromstring(gzip.decompress(reserve.layout_bytes(meta, name)))
    obj = sorted(int(x.get('ID')) for x in doc if int(x.get('ID', '0')) > 0)
    need(obj == list(range(1, len(obj)+1)), 'non-contiguous source IDs')
    ids = _nodes(doc, layout.rect, False)
    need(ids == _nodes(doc, layout.rect, True) and layout.raw == layout.center, 'ambiguous graph')
    for label, g in [('raw', layout.raw), ('centered', layout.center)]:
        exact(reserve.graph_stats(g)[0], desc[label], 'static domain')
    pos = {h:i for i, h in enumerate(ids)}
    need(all(h in pos or not edges for h, edges in layout.raw.items()), 'lost edges')
    graph = dict(ids=ids, links=[sorted(pos[j] for j in layout.raw[h]) for h in ids],
                 weights=BASELINE)
    # Reproduce Submarine's grid-aligned translation. C# % truncates towards zero.
    rects = layout.rect
    x = min(l for l,t,w,h in rects.values()) + max(l+w for l,t,w,h in rects.values())
    y = max(t for l,t,w,h in rects.values()) + min(t-h for l,t,w,h in rects.values())
    cx, cy = int(x/32)*16, int(y/32)*16
    rooms = [[i,l-cx,t-cy,w,h] for i,(l,t,w,h) in sorted(rects.items())]
    return layout, dict(type='BeaconStation', offset=1, rooms=rooms, graph=graph)


def domain(graph, origin):
    """Return ordered (room, column 4, column 6), using zero-based Links."""
    ids, links = graph['ids'], graph['links']
    need(type(origin) is int and origin in ids, 'unmapped origin')
    dist = {ids.index(origin): 0}
    for depth in range(6):
        for i in [k for k,v in dist.items() if v == depth]:
            for j in links[i]:
                dist.setdefault(j, depth+1)
    return [(h, 1/dist[i], min(5, len(links[i]))/5) for i,h in enumerate(ids)
            if links[i] and dist.get(i, 0) > 0]


def project_entry(text):
    """Return source only. Apply to a future private Entry.cs before sealing."""
    changes = [
        ('.OrderBy(d=>int.Parse(d["id"])).ToArray();',
         '.OrderBy(d=>Array.IndexOf(ids,int.Parse(d["id"]))).ToArray();'),
        ('        Command("enablecheats");', '''        var main=Submarine.MainSub;
        var rooms=Hull.HullList.Where(h=>h.Submarine==main).OrderBy(h=>h.ID)
            .Select(h=>new int[]{h.ID,h.Rect.X-(int)main.HiddenSubPosition.X,
                h.Rect.Y-(int)main.HiddenSubPosition.Y,h.Rect.Width,h.Rect.Height}).ToArray();
        Emit("layout_witness",new {type=main.Info.Type.ToString(),offset=main.IdOffset,rooms});
        Need(main.Info.Type==SubmarineType.BeaconStation && main.IdOffset==1,"training layout");
        Command("enablecheats");''')]
    for old, new in changes:
        need(text.count(old) == 1, 'missing or duplicate Entry anchor '+old)
        text = text.replace(old, new)
    return text


def project(template, engine, nonce, wave, pairs):
    """Return the assignment and deployment vectors, not executable permissions."""
    need(key([template]) == evalspec.TEMPLATE and engine.get(DDA) == template['build'], 'N8 template')
    need(re.fullmatch('[A-Za-z0-9]{8}', nonce) and re.fullmatch('w[0-9]{3,5}', wave), 'window')
    exact(pairs, approved_pairs(), 'only both registered training pairs, in order')
    manifest = json.loads(reserve.pinned(RESERVE/'manifest.json', MANIFEST))
    meta = reserve.registry()
    lanes = {label:dict(assignments=[], jobs=[]) for label in LANES}
    maps = []
    for i, (k, pair) in enumerate(zip(PINS, pairs)):
        desc = manifest['maps'][k]
        need(pair['schema'] == reserve.SCHEMA and pair['set'] == 'n8train'+k
             and desc['sha256'] == PINS[k] and len(pair['openings']) == 2, 'pair')
        layout, scene = topology(meta, desc)
        maps.append(scene)
        for slot, label in enumerate(LANES):
            x = pair['openings'][slot]
            f, seed = x['fixture'], x['seed']
            row = desc['pair'][slot]
            exact(f, dict(layout.draw(seed), layout=desc['layout']), 'fixture')
            path = evalspec.PREFIX+f['layout']+'.sub'
            need(seed == row['seed'] and x['sub'] == desc['sub'] == engine.get(path), 'engine map')
            home, target = f['home'], f['target']
            rooms = [home,home,target]
            choices = domain(scene['graph'], home)
            need(row['rooms'] == rooms and layout.compatible(home,target,f['hops'])
                 and row['homeK'] == [len(choices)]*2 and any(
                     h == target and d == 1/f['hops'] for h,d,_ in choices), 'pair domain')
            opening = 'dda-duty-'+str(seed)
            game = f'res-{nonce}-{wave}-{label}-{i}-L'
            geometry = f"{f['layout']}:{home}:{target}"
            job = dict(template, **x, episode=game, opening=opening, geometry=geometry, rooms=rooms,
                       start=dict(template['start'], level_seed=opening, sub_path=path))
            lanes[label]['jobs'].append(job)
            lanes[label]['assignments'].append(dict(
                schema='train-layout-job/1', scope='resident-training', pair=nonce+'-'+wave+'-'+str(i),
                ordinal=i, episode=game,
                opening=opening, geometry=geometry, scenario=key(dict(job,episode=None)),
                topology=key(scene), arm='L', source='hot/1', model='hot/1', stream=dict(slot=slot),
                authorized=False, trainable=False))
    return json.loads(head.encode(dict(schema='train-layout-preview/1', authorized=False, updates=0,
                                       registry=MANIFEST, template=evalspec.TEMPLATE, maps=maps, lanes=lanes)))


def _one(events, kind):
    item, = [r['data'] for r in events if r['kind'] == kind]
    return item


def _spawn(ev, raw, job, scene):
    loaded = _one(ev, 'loaded')
    need(loaded['level'] == job['opening'] and loaded['sub'] == job['fixture']['layout']
         and loaded['round'] == loaded['difficulty'] == 0 and not any(loaded['old']), 'loaded scene')
    witness = _one(ev, 'layout_witness')
    exact(witness, {k:scene[k] for k in ('type','offset','rooms')}, 'type / runtime hull map')
    exact(_one(ev, 'graph'), scene['graph'], 'runtime Path graph')
    stage = _one(ev, 'stage')
    ids = stage['ids']
    need(stage['inactive'] == 0, 'stale entity')
    exact(stage['profile'], [dict(p,id=str(i)) for p,i in zip(job['profile'],ids)], 'N8 cast')
    commands = {e['data']['cmd']:' '.join(e['data']['answer']) for e in ev if e['kind']=='command'}
    evalspec.placement(ev, job)
    evalspec.roster(ev, ids, stage['profile'])
    evalspec.roles(ev, ids, commands, 'L')
    game = job['episode']
    need('ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive']
         and commands['stage actions '+game+' N'] == 'DDAACTIONS '+game, 'deployment')
    life = _one(ev, 'life_start')
    exact([life['episode'],life['ids'],life['rule']], [game,ids,job['lifeRule']], 'life roster')
    start = raw[0]['data']
    need(raw[0]['channel']=='starts' and raw[0]['frame']==0 and start['episode']==game and start['ids']==ids[:2], 'bridge')
    # Stage.Ready may poll incomplete placements. Its last two observations are
    # the first complete roster in the right rooms and the post-settle recheck.
    placements = [i for i,e in enumerate(ev) if e['kind']=='placement']
    need(len(placements)>=2, 'missing placement witness')
    begin, end = placements[-2:]
    early, final = ev[begin], ev[end]
    release, = [i for i,e in enumerate(ev) if e['kind']=='command' and e['data']['cmd']=='stage release 3']
    graph, = [i for i,e in enumerate(ev) if e['kind']=='graph']
    need(early['tick']==0 and final['worlds']-early['worlds'] in range(180,481,6)
         and any(e['kind']=='command' and e['data']['cmd']=='stage status' for e in ev[begin+1:end])
         and end<release<graph and 'DDASTAGE released 3' in commands['stage release 3'], 'settling')
    first, = [e for e in ev if e['kind']=='life_motion' and e['tick']==0]
    need(final['tick'] == 0 and not first['data']['refs'], 'initial tick')
    initial = early['data']['positions']
    a,b,c = final['data']['positions'], start['initial'], first['data']['positions']
    need(len(initial)==len(a)==len(b)==len(c)==3, 'actor count')
    rect = {h:xywh for h,*xywh in scene['rooms']}
    for ident,h,arrived,r,s,t in zip(ids,job['rooms'],initial,a,b,c):
        x,y,w,height = rect[h]
        for p in (arrived,r):
            exact([p['id'],p['hull'],p['dead'],p['down'],p['last']], [ident,h,False,False,0], 'not ready')
            need(head.real(p['x']) and head.real(p['y']) and x<=p['x']<=x+w and y-height<=p['y']<=y,
                 'placement outside room')
        need(len(s)==5, 'position width')
        exact([r['id'],r['hull'],s[0],s[3],s[4],t['id'],t['hull']], [ident,h,0,h,1,ident,h], 'actual room')
        for px,py in [(s[1],s[2]),(t['x'],t['y'])]:
            need(head.real(px) and head.real(py) and x<=px<=x+w and y-height<=py<=y
                 and max(abs(px-r['x']),abs(py-r['y']))<=2, 'spawn coordinates')
    return ids, b, [[p['id'],p['x'],p['y'],p['hull']] for p in initial]


def _requests(ev, raw, packet, j, graph, ids):
    """Cross-check the scene on each fresh input. The existing journal still owns lifecycle."""
    inputs = [i for i,r in enumerate(raw) if r['channel']=='route_inputs']
    proposals = [e for e in ev if e['kind']=='proposal']
    choices = [e for e in ev if e['kind']=='choice']
    need(len(inputs)==len(proposals)==len(choices)==_one(ev,'life_endpoint')['decisions']
         and sum(r['channel']=='ranks' for r in raw)==len(inputs), 'request coverage')
    calls, seqs = [0,0], [0,0]
    for n, pos in enumerate(inputs):
        row, after = raw[pos:pos+2]
        envelope = row['data']
        wire = envelope['wire']
        need(set(envelope)=={'wire','binding'} and head.sha(wire.encode())==envelope['binding'], 'wire')
        obj = json.loads(wire, object_pairs_hook=head.strict)
        ctx = obj['context']
        seat, seq, t = ctx['seat'], ctx['seq'], row['frame']
        actor = ('h0','h1').index(seat)
        calls[actor] += 1
        need(type(t) is int and 0<t<=5400 and type(seq) is int and seq>seqs[actor]
             and (calls[actor]>1 or seq==1), 'request clock')
        seqs[actor] = seq
        fields = domain(graph, ctx['origin'])
        legal = [h for h,_,_ in fields]
        ticket = dict(game=j['episode'], seat=seat, seq=seq, call=calls[actor], frame=t)
        exact(ctx, dict(ticket, opening=j['opening'],geometry=j['geometry'],origin=ctx['origin'],
                        legal=legal), 'wrong seat, scene or legal order')
        rows = [x['values'] for x in obj['packet']['rows']]
        mask = [True]*len(fields)
        head.validate_input(rows, mask)
        exact(obj, dict(context=ctx,packet=dict(version='route-descriptor/1',
              rows=[dict(id=h,values=r) for h,r in zip(legal,rows)])), 'six-column input')
        need(len(rows)==len(fields) and all((r[3],r[5])==(d,k) for r,(_,d,k) in zip(rows,fields)),
             'map columns')
        ticket['binding'] = envelope['binding']
        p, c = proposals[n], choices[n]
        sample = p['data']['sample']
        exact(p['data'], dict(ticket=ticket, mask=mask, sample=sample), 'proposal')
        need(p['tick']==t==c['tick'] and type(sample['counter']) is type(sample['index']) is int
             and all(head.real(x) for x in sample['scores']+sample['probabilities']), 'choice')
        pick, _ = hot.check(packet, n, rows, mask, sample)
        rank = after['data']
        if calls[actor] == 1:
            need(rank['previousSeq'] is None, 'inherited receipt')
        need(after['channel']=='ranks' and after['frame']==rank['frame']==t and rank['id']==ids[actor]
             and rank['room']==ctx['origin'] and rank['episode']==j['episode'] and rank['seat']==seat
             and rank['seq']==seq and rank['pick']['status']=='external', 'actor rank')
        exact(rank['legal'], legal, 'rank order')
        scores = rank['scores']
        need(len(scores)==len(legal) and all(map(head.real,scores)), 'N scores')
        best = scores.index(max(scores)) if scores else -1
        target = legal[pick] if pick>=0 else 0
        original = legal[best] if best>=0 else 0
        exact(c['data'], dict(ticket=ticket, source='hot/1', n=n+1, nIndex=best, original=original,
                              index=pick, target=target), 'choice mapping')
        exact([rank['original'],rank['pick']['actual']], [original,target], 'actual room')
    return calls


def check_round(expected, index, slot, cp, packet, events, raw):
    """Extra gate on a single audit122 slice. expected comes from project(), never from the tape."""
    need(type(index) is int and type(slot) is int and index in (0,1) and slot in (0,1), 'lane')
    lane = expected['lanes'][LANES[slot]]
    job, j = lane['jobs'][index], lane['assignments'][index]
    game = job['episode']
    exact(packet, hot.packet(cp, game, index, slot), 'policy slot')
    b = _one(events, 'binding')
    fields = dict(index=index, episode=game, job=key(j), deployment=key(job), baseline=BASELINE,
                  cursor=0, source='hot/1', packet=key(packet), authorized=False)
    exact({k:b[k] for k in fields}, fields, 'scene binding')
    phases = 'binding load loaded layout_witness graph stage life_start life_endpoint round_end'.split()
    pid = events[0]['pid']
    need([e['kind'] for e in events if e['kind'] in phases]==phases and events[0]['kind']=='binding'
         and all(e['tick']==0 for e in events if e['kind'] in phases[:7])
         and all(x['tick']<=y['tick'] for x,y in zip(events,events[1:]))
         and events[-1]['kind']=='round_end' and type(pid) is int and pid>0
         and all(e['pid']==pid and e['game']==game for e in events)
         and all(r['episode']==game and r['ordinal']==i for i,r in enumerate(raw,1))
         and sum(r['channel']=='starts' for r in raw)==1, 'round isolation')
    exact(_one(events,'loaded')['old'], [False]*(6*index), 'earlier entity')
    scene = expected['maps'][index]
    ids, spawn, arrived = _spawn(events,raw,job,scene)
    calls = _requests(events,raw,packet,j,scene['graph'],ids)
    exact(_one(events,'round_end'), dict(index=index, episode=game, requests=sum(calls),
                                         cursor=sum(calls), updates=0, authorized=False), 'round accounting')
    return dict(game=game, slot=slot, index=index, pid=pid, seed=job['seed'], ids=ids, spawn=spawn, arrived=arrived,
                calls=calls, graph=key(scene['graph']), deployment=key(job), packet=key(packet))


def review(template, engine, nonce, wave, submitted, checkpoints, batches):
    """Compare a complete ordered 2x2 matrix. Caller supplies independently verified parent states."""
    expected = project(template, engine, nonce, wave, approved_pairs())
    exact(submitted, expected, 'changed assignments')
    need(len(batches)==len(checkpoints)==2 and all(len(pair)==2 for pair in batches), 'incomplete wave')
    rows = [[check_round(expected,i,s,checkpoints[i],**capture)
             for s,capture in enumerate(pair)] for i,pair in enumerate(batches)]
    pids = [[r['pid'] for r in pair] for pair in rows]
    need(pids[0]==pids[1] and len(set(pids[0]))==2, 'worker continuity')
    return dict(schema='train-layout-check/1', projection=key(expected), batches=rows,
                authorized=False, trainingEligible=False, updates=0)
