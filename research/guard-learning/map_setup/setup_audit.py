"""Timing and assignment checks added to (never substituted for) protocol.inspect_round."""
import math
import re

KINDS = ('binding', 'script_open', 'load', 'loaded', 'stage')
FIELDS = set('schema phase slot index pumps clock priorDead single heap vesselStart vesselEnd start ready collected '
             'waited finish startGen readyGen waitedGen finishGen'.split())
HEAP_CAP = 512 << 20


def need(ok, reason):
    if not ok:
        raise ValueError('map setup '+reason)


def real(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def ordered(*xs):
    return all(map(real, xs)) and all(x <= y for x,y in zip(xs, xs[1:]))


def phases(rows, idx):
    need(tuple(x['kind'] for x in rows) == KINDS, 'phase order')
    b, op, load, loaded, stage = rows
    game, pid = b['game'], b['pid']
    need(type(pid) is int and pid > 0 and type(idx) is int and idx >= 0 and
         all(x['game'] == game and type(x['pid']) is int and x['pid'] == pid and
             type(x['tick']) is int and x['tick'] == 0 and
             type(x['worlds']) is int and x['worlds'] >= 0 for x in rows), 'identity')
    need(b['data']['episode'] == game and all(type(x['data']['index']) is int and
         x['data']['index'] == idx for x in (b,op)) and
         op['data']['reinitialized'] is (idx > 0), 'script index')
    seed, layout = 'dda-duty-27255', 'deep_meet_on_the_battleground'
    l, d, s = load['data'], loaded['data'], stage['data']
    need(l['seed'] == d['level'] == seed and d['sub'] == layout and
         l['sub'] == 'LocalMods/Deep-Diving-Armory/sub/'+layout+'.sub', 'map')
    need(real(d['round']) and d['round'] == 0 and type(s['inactive']) is int and s['inactive'] == 0
         and type(d['old']) is list and len(d['old']) == idx*6 and
         all(x is False for x in d['old']), 'prior state')
    a,o,t,u,v = (x['mono'] for x in rows)
    need(ordered(a,o,t,u,v) and 0 < v-a < 177 and t < u < v, 'phase stamps')
    worlds = stage['worlds'] - loaded['worlds']
    need(all(x['worlds'] == b['worlds'] for x in rows[:-1]) and 183 <= worlds <= 536 and
         ordered(l['global'],s['global']), 'world steps')
    delta = (s['global']-l['global'])*60 - worlds
    need(0 <= round(delta) <= 120 and abs(delta-round(delta)) < 1e-6, 'fixed steps')
    return dict(game=game, pid=pid, index=idx, setup=v-a, script=o-a, selection=t-o,
                mapLoad=u-t, stage=v-u, worlds=worlds, pumps=round(delta))


def check(ev, idx, phase):
    rows = [x for x in ev if x['kind'] in KINDS]
    result = phases(rows,idx)
    m = re.fullmatch(r'.+-([a-d])-([0-4])-L', result['game'])
    need(m and int(m[2]) == idx and type(phase) is int and phase in (0,1), 'job')
    slot = ord(m[1])-97
    load, loaded = rows[2:4]
    cap = loaded['data'].get('mapSetup')
    need(type(cap) is dict and set(cap) == FIELDS and cap['schema'] == 'setup-gc/1', 'schema')
    need(all(type(cap[k]) is int for k in ('phase','slot','index','pumps','heap',
         'startGen','readyGen','waitedGen','finishGen')), 'counter type')
    need([cap[k] for k in ('phase','slot','index','pumps')] ==
         [phase,slot,idx,result['pumps']] and cap['priorDead'] is True, 'assignment')
    need(real(cap['clock']) and abs((cap['clock']-load['data']['global'])*60 -
         cap['pumps']) < 1e-6, 'loading clock')
    fast = ((phase+idx)%2 == 0) == (m[1] in 'ad')
    heap, single = cap['heap'], cap['single']
    need(heap > 0 and single is (fast and heap <= HEAP_CAP), 'collection mode')
    need(0 <= cap['startGen'] <= cap['readyGen'] < cap['waitedGen'] <= cap['finishGen']
         and (single or cap['finishGen'] > cap['waitedGen']), 'collection count')
    a,b,c,d,e = (cap[k] for k in ('start','ready','collected','waited','finish'))
    v,w = cap['vesselStart'],cap['vesselEnd']
    p = rows[-1]['data']['placementStart']
    need(ordered(rows[1]['mono'],v,w,load['mono'],a,b,c,d,e,loaded['mono'],p,rows[-1]['mono']),
         'inner stamps')
    return dict(result, slot=m[1], phase=phase, assignedFast=fast, single=single,
                heap=heap, vessel=w-v, native=b-a, firstGC=c-b, finalizers=d-c, secondWindow=e-d,
                prePlacement=p-loaded['mono'], placement=rows[-1]['mono']-p,
                gcWindow=e-b, other=result['mapLoad']-(e-a))
