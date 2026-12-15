"""Static assets and hand-made slices only. No launcher, optimizer, approvals or files written."""
from copy import deepcopy
import ast
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import layout as a
from layout import head, hot, key

NONCE, WAVE = 'MockOnly', 'w001'


def inputs():
    # Reconstruct just the template. Its exact digest is checked against evalspec.TEMPLATE.
    name = 'deep_meet_on_the_battleground'
    hunter = dict(body='True', held='True', inGun='50', job='deep_securityofficer_enemy',
                  kit='deep_ghost_hunter_elite', live='True', mags='8', npc='deep_ghost_hunter_elite',
                  rounds='210', team='0')
    crew = dict(hunter, inGun='43', job='securityofficer', kit='deep_grizzlies_leader_elite',
                npc='none', rounds='149', team='1')
    template = dict(build='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d',
                    episode='p134-27255-01-N', fixture=dict(entrantKit=1,home=71,hops=1,hunterKit=0,
                    hunters=2,layout=name,side=-1,target=40), geometry=name+':71:40',
                    lifeRule='n8-single-life/1', mode='N', opening='dda-duty-27255',
                    profile=[hunter,hunter,crew], rooms=[71,71,40], seed=27255,
                    start=dict(level_seed='dda-duty-27255',mode='sandbox',sub_path=a.evalspec.PREFIX+name+'.sub'),
                    sub='5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8', tier=8)
    pairs = a.approved_pairs()
    inventory = {a.DDA:template['build']}
    for pair in pairs:
        x = pair['openings'][0]
        inventory[a.evalspec.PREFIX+x['fixture']['layout']+'.sub'] = x['sub']
    return template,inventory,NONCE,WAVE,pairs


def checkpoint(index):
    m = dict(schema=head.SCHEMA, step=45+index, parent='b'*64, base=[1,0,0,4,1,0.5], theta=[0.]*64)
    return dict(model=m, step=m['step'], policy=key(m), cursor=2**45+index*4)


def capture(proj, i, slot, cp):
    lane = proj['lanes'][a.LANES[slot]]
    j,job = lane['assignments'][i],lane['jobs'][i]
    scene = proj['maps'][i]
    game,f = job['episode'],job['fixture']
    ids = [811,813,802]  # lower entrant ID, re-used in the second world
    packet = hot.packet(cp,game,i,slot)
    events,raw = [],[]

    def emit(kind, tick=0, **data):
        events.append(dict(kind=kind, game=game, pid=501+slot, tick=tick, data=data))

    def write(channel, at, **data):
        raw.append(dict(channel=channel, frame=at, ordinal=len(raw)+1, episode=game, data=data))

    def cmd(command,*answer):
        emit('command',cmd=command,answer=list(answer))

    emit('binding',index=i,episode=game,job=key(j),deployment=key(job),baseline=a.BASELINE,
         cursor=0,source='hot/1',packet=key(packet),authorized=False)
    emit('load',sub=job['start']['sub_path'],seed=job['opening'])
    emit('loaded',level=job['opening'],sub=f['layout'],round=0,difficulty=0,old=[False]*(i*6))
    emit('layout_witness',type='BeaconStation',offset=1,rooms=scene['rooms'])
    pos = []
    for ident,h,dx,kit in zip(ids,job['rooms'],[70,30,-100],['hunter 0','hunter 0','crewkit 1']):
        cmd(f'fixture {kit} {h} {dx}','DDAFIXTURE queued')
        _,x,y,w,height = next(r for r in scene['rooms'] if r[0]==h)
        pos.append(dict(id=ident,hull=h,x=x+w/2+dx,y=y-height/2))
    cmd('roster deep_ghost_hunter_elite 0','DDACAST id=813','DDACAST id=811')
    cmd('roster ddacrew 1','DDACAST id=802')
    emit('placement',positions=[dict(r,x=r['x']+3,dead=False,down=False,last=0) for r in pos])
    events[-1]['worlds'] = 3
    profile = [dict(row,id=str(ident)) for row,ident in zip(job['profile'],ids)]
    cmd('stage status',*['DDASTAGED '+' '.join(k+'='+v for k,v in r.items()) for r in reversed(profile)])
    emit('placement',positions=[dict(r,dead=False,down=False,last=0) for r in pos])
    events[-1]['worlds'] = 183
    cmd('stage actions '+game+' N','DDAACTIONS '+game)
    cmd('stage release 3','DDASTAGE released 3')
    cmd('spararena 802 awayactive','ship=Team2 offensive=True')
    for h in ids[:2]:
        cmd(f'duty {h} auto adaptive','role=hunter')
    cmd('combat registered','DDACOMBAT registered')
    for h in ids[:2]:
        cmd(f'duty {h} hunter station','station=Hunter')
        cmd(f'breach {h} on','DDABREACH on')
        cmd(str(h),f'id={h} N8 role=hunter executor=registered barrier=None')
        cmd(f'duty {h}','station=Hunter route=6')
    emit('graph',**scene['graph'])
    emit('stage',ids=ids,profile=profile,inactive=0)
    emit('life_start',episode=game,ids=ids,rule=job['lifeRule'])
    emit('life_motion',positions=pos,refs=[])
    write('starts',0,episode=game,ids=ids[:2],initial=[[0,r['x'],r['y'],r['hull'],1] for r in pos])
    n = 0 if (i,slot)==(1,1) else 2
    for k in range(n):
        seat,t,origin = 'h'+str(k),5+k,f['home']
        fields = a.domain(scene['graph'],origin)
        rows = [dict(id=h,values=[.1,.2,.3,d,.5,degree]) for h,d,degree in fields]
        legal = [r['id'] for r in rows]
        ticket = dict(game=game,seat=seat,seq=1,call=1,frame=t)
        context = dict(ticket,origin=origin,legal=legal,opening=j['opening'],geometry=j['geometry'])
        wire = json.dumps(dict(context=context,packet=dict(version='route-descriptor/1',rows=rows)))
        ticket['binding'] = head.sha(wire.encode())
        write('route_inputs',t,wire=wire,binding=ticket['binding'])
        mask = [True]*len(rows)
        counter = cp['cursor']+slot+2*k
        draw = head.unit('sample',counter)
        scores,probs,best,_ = head.forward(cp['model'],[r['values'] for r in rows],mask)
        pick = head.pick(probs,best,draw)[0]
        sample = dict(counter=counter,draw=draw,scores=scores,probabilities=probs,index=pick)
        emit('proposal',t,ticket=ticket,mask=mask,sample=sample)
        emit('choice',t,ticket=ticket,source='hot/1',n=k+1,nIndex=0,original=legal[0],index=pick,target=legal[pick])
        write('ranks',t,frame=t,id=ids[k],room=origin,legal=legal,episode=game,seat=seat,seq=1,previousSeq=None,
              pick=dict(status='external',actual=legal[pick]),original=legal[0],scores=[0.]*len(rows))
    emit('life_endpoint',5400,decisions=n)
    emit('round_end',5400,index=i,episode=game,requests=n,cursor=n,updates=0,authorized=False)
    return deepcopy(dict(packet=packet,events=events,raw=raw))


def demo():
    args = inputs()
    p = a.project(*args)
    cps = [checkpoint(i) for i in range(2)]
    batches = [[capture(p,i,s,cps[i]) for s in range(2)] for i in range(2)]
    return (*args[:4], p, cps, batches)


class LayoutTests(unittest.TestCase):
    def test_original_readers(self):
        # Use only the actual pure declarations. Do not import their harnesses.
        def declaration(path, pin, name, **namespace):
            body = ast.parse(a.reserve.pinned(a.ROOT/path,pin)).body
            fn, = [n for n in body if isinstance(n,ast.FunctionDef) and n.name==name]
            exec(compile(ast.Module(body=[fn],type_ignores=[]),path,'exec'),namespace)
            return namespace[name]
        score = declaration('probe121/review121.py',
            '2952ba2b45a22abc141e802bfcac756dd8f108d766cbf2cc7d711245f911012a',
            'score_check',struct=struct,need=a.need,WEIGHTS=a.BASELINE)
        bound = declaration('duties/harness/n8_intake.py',
            'fbb5f90276544680f4605dcc857faa76b5312a6dfe97ab3047720c57d3e7c771',
            'bound',key=key,check=a.need,SOURCE='N8-native/1')
        p = a.project(*inputs())
        for scene in p['maps']:
            graph = scene['graph']
            domain,_ = score(graph,[811,813,802],head.read(a.ROOT/'duties/route-v6.json'))
            for h in graph['ids']:
                self.assertEqual(domain(h),[row[0] for row in a.domain(graph,h)])
        for slot,lane in enumerate(p['lanes'].values()):
            for j,job in zip(lane['assignments'],lane['jobs']):
                g = dict(version='N8-native/1',source='native-development',pid=501+slot,
                         game=j['episode'],opening=j['opening'],geometry=j['geometry'],job=key(job),
                         hunters=[811,813],entrant=802)
                bound(g,job,g['pid'])
                self.assertRaises(ValueError,bound,dict(g,opening='dda-duty-27255'),job,g['pid'])

    def test_matrix(self):
        args = demo()
        out = a.review(*args)
        self.assertFalse(out['trainingEligible'] or out['authorized'] or out['updates'])
        rows = sum(out['batches'],[])
        self.assertEqual([r['seed'] for r in rows],[220042,221470,230282,230766])
        self.assertEqual([r['calls'] for r in rows],[[1,1]]*3+[[0,0]])
        self.assertEqual(len({r['game'] for r in rows}),4)
        self.assertEqual([[s[3] for s in r['spawn']] for r in rows],
                         [[62,62,61],[63,63,30],[302,302,135],[136,136,124]])
        self.assertEqual([r['pid'] for r in rows],[501,502,501,502])
        self.assertTrue(all(r['arrived'][0][1] != r['spawn'][0][1] for r in rows))

    def test_domain(self):
        c1,c2 = a.project(*inputs())['maps']
        self.assertEqual([(len(v['rooms']),len(v['graph']['ids'])) for v in [c1,c2]],[(13,13),(9,8)])
        self.assertNotIn(123,c2['graph']['ids'])
        self.assertRaises(ValueError,a.domain,c2['graph'],123)
        for scene in (c1,c2):
            self.assertEqual({h for h,*_ in scene['rooms'] if h not in scene['graph']['ids']},
                             {123} if scene is c2 else set())
            # Independent all-pairs closure, not the projection BFS.
            g = scene['graph']
            rooms = g['ids']
            d = [[0 if i==j else 1 if j in links else 99 for j in range(len(rooms))]
                 for i,links in enumerate(g['links'])]
            for k in range(len(rooms)):
                for row in d:
                    for j in range(len(rooms)):
                        row[j] = min(row[j],row[k]+d[k][j])
            for h,row in zip(rooms,d):
                self.assertEqual(a.domain(g,h),[(rooms[j],1/v,min(5,len(g['links'][j]))/5)
                                                for j,v in enumerate(row) if 1<=v<=6])
        self.assertEqual(dict((h,d) for h,d,_ in a.domain(c2['graph'],302))[135],0.5)
        self.assertEqual(len(a.domain(c1['graph'],62)),12)
        self.assertTrue(any(len(a.domain(c1['graph'],i))<12 for i in c1['graph']['ids']))

    def test_source_projection(self):
        old = (a.ROOT/'probe108/Probe.cs').read_text()
        new = a.project_entry(old)
        self.assertIn('Array.IndexOf(ids,int.Parse',new)
        self.assertLess(new.index('Emit("layout_witness"'),new.index('Command("enablecheats");'))
        self.assertRaises(ValueError,a.project_entry,new)
        self.assertRaises(ValueError,a.project_entry,old+old)

    def test_reject_registry(self):
        for name,change in [
            ('eval',lambda p:p[0].update(schema='native-eval-openings/1')),
            ('W1',lambda p:p[1]['openings'][1].update(seed=210398)),
            ('old W',lambda p:p[0]['openings'][0].update(seed=27255)),
            ('old seed on same map',lambda p:p[1]['openings'][0].update(seed=230286)),
            ('W1 layout',lambda p:p[0]['openings'][1]['fixture'].update(layout='deep_meet_on_the_battleground1')),
            ('boolean',lambda p:p[0]['openings'][0]['fixture'].update(hunterKit=False)),
            ('wrong kit',lambda p:p[0]['openings'][0]['fixture'].update(entrantKit=2)),
            ('wrong room',lambda p:p[1]['openings'][1]['fixture'].update(home=123)),
            ('pair reorder',lambda p:p.reverse()), ('slot reorder',lambda p:p[1]['openings'].reverse())]:
            with self.subTest(name=name):
                args = inputs()
                change(args[-1])
                self.assertRaises(ValueError,a.project,*args)
        for path in inputs()[1]:
            args = inputs()
            args[1][path] = 'f'*64
            self.assertRaises(ValueError,a.project,*args)
        args = inputs()
        args[0]['tier'] = 7
        self.assertRaises(ValueError,a.project,*args)

    def test_reject_capture(self):
        args = demo()
        for name,change in [
            ('type',lambda r:r('layout_witness').update(type='Wreck')),
            ('offset',lambda r:r('layout_witness').update(offset=2)),
            ('wrong hull',lambda r:r('layout_witness')['rooms'].pop()),
            ('wrong sub',lambda r:r('load').update(sub='other.sub')),
            ('stale world',lambda r:r('loaded').update(old=[True]+[False]*5)),
            ('wrong level',lambda r:r('loaded').update(level='dda-duty-27255')),
            ('roster',lambda r:r('stage')['ids'].reverse()),
            ('missing hull',lambda r:r('placement')['positions'][0].update(x=9999)),
            ('spawn',lambda r:r('placement')['positions'][0].update(hull=136)),
            ('coordinate',lambda r:r('life_motion')['positions'][1].update(x=-9999)),
            ('body',lambda r:r('stage')['profile'][0].update(team='1')),
            ('binding',lambda r:r('binding').update(deployment='f'*64)),
            ('wrong packet',lambda r:r('binding').update(packet='f'*64)),
            ('remote edge',lambda r:r('graph')['links'][1].clear()),
            ('extra isolated hull',lambda r:r('graph')['ids'].insert(1,123)),
            ('wrong target',lambda r:r('choice').update(target=999)),
            ('model input',lambda r:r('proposal')['mask'].pop()),
            ('wrong counter',lambda r:r('proposal')['sample'].update(counter=3)),
            ('wrong game',lambda r:r('life_start').update(episode='other'))]:
            with self.subTest(name=name):
                events = deepcopy(args[-1][1][0]['events'])
                change(lambda k:next(e['data'] for e in events if e['kind']==k))
                with self.assertRaises(ValueError):
                    a.check_round(args[4],1,0,args[5][1],args[-1][1][0]['packet'],events,args[-1][1][0]['raw'])

    def test_reject_mixing(self):
        args = demo()
        for name,change in [
            ('swapped slots',lambda p,b:b[0].reverse()),
            ('swapped rounds',lambda p,b:b.reverse()),
            ('short setup',lambda p,b:next(e for e in b[0][0]['events'] if e['kind']=='placement').update(worlds=4)),
            ('truncated',lambda p,b:b[1].pop()),
            ('other lane packet',lambda p,b:b[0][0].update(packet=b[0][1]['packet'])),
            ('game',lambda p,b:b[0][0]['raw'][1].update(episode='other')),
            ('inherited feedback',lambda p,b:b[1][0]['raw'][2]['data'].update(previousSeq=1)),
            ('initial',lambda p,b:b[1][1]['raw'][0]['data']['initial'][2].__setitem__(3,123)),
            ('pid',lambda p,b:[e.update(pid=505) for e in b[1][0]['events']]),
            ('same worker',lambda p,b:[e.update(pid=501) for row in b for e in row[1]['events']]),
            ('replaced assignment',lambda p,b:p['lanes']['a']['assignments'][1].update(geometry='W')),
            ('replaced job',lambda p,b:p['lanes']['b']['jobs'][1].update(seed=27255))]:
            with self.subTest(name=name):
                v = deepcopy(args)
                change(v[4],v[-1])
                self.assertRaises(ValueError,a.review,*v)

    def test_resealed_wire(self):
        args = demo()
        for change in [lambda x:x['context']['legal'].reverse(),
                       lambda x:x['context'].update(opening='dda-duty-27255'),
                       lambda x:x['packet']['rows'][0]['values'].__setitem__(3,1/6),
                       lambda x:x['packet']['rows'][0]['values'].append(.5)]:
            v = deepcopy(args[-1][1][0])
            env = v['raw'][1]['data']
            obj = json.loads(env['wire'])
            change(obj)
            env['wire'] = json.dumps(obj)
            env['binding'] = head.sha(env['wire'].encode())
            a._one([e for e in v['events'] if e['tick']==5],'proposal')['ticket']['binding'] = env['binding']
            self.assertRaises(ValueError,a.check_round,args[4],1,0,args[5][1],**v)


if __name__ == '__main__':
    if sys.argv[1:] == ['--demo']:
        args = demo()
        print(json.dumps(dict(synthetic=True, projected=args[4], checked=a.review(*args)),sort_keys=True))
    else:
        unittest.main()
