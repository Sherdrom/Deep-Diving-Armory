"""Handwritten observations and static design only. Never open an evaluation archive."""
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import analyze as a
from analyze import metrics as m, sc, key, encode, head, spec

G = 'example'
IDS = [12,13,15]
ROWS = [[0,0,0,1,0,.2],[1,0,0,1,0,.2]]


def model(step):
    params = [0.]*64
    if step==145:
        params[0],params[56] = 2.,-4.
    return dict(schema=head.SCHEMA,base=[1,0,0,4,1,.5],step=step,parent=key('test'),theta=params)


HISTORICAL='b8762ddb9ccc734f99c1b5c46899ae78e6fc0f8f58a174ff5e7f78c3e1282a35'


def campaign():
    design = sc.read(a.ROOT/'eval_campaign/wk15.json',HISTORICAL)
    chain = [dict(step=i,model=key(model(i)),state=key(['cp',i]),receipt=key(['r',i]),
                  pin=key(['pin',i]),file='handwritten') for i in range(95,146,2)]
    chain[0].update(design['parent'])
    chain[-1]['file'] = design['terminal']['file']
    docs = {'design.json':design,'lineage.json':chain}
    desc = lambda ref: ref['model']+':'+ref['state']
    for j in design['jobs']:
        other = j['contrast'].split('/')[1]
        args = [desc(chain[0]),key(chain)] if other=='L' else []
        docs['score-'+j['series']+'.json'] = sc.prereg(
            j['series'],j['contrast'],list(sc.catalogue()),2,a.t.BUILD,a.t.PROFILE,desc(chain[-1]),*args)
        roles = [dict(role='L',published=chain[-1]),
                 dict(role=other[0].upper(),published=chain[0] if other=='L' else None)]
        group = design['groups'][j['group']-1]
        docs[j['run']+'.json'] = dict(seed=None,registry=group['registry'],seeds=group['seeds'],
                                     lanes=dict(zip('ab' if j['repeat']==1 else 'ba',roles)))
    return docs


def life():
    ev = []
    def emit(t,k,**d):
        ev.append(dict(kind=k,tick=t,data=d,pid=27,game=G))
    def state(i,dead):
        return dict(id=IDS[i],hull=50,dead=dead,captured=False,down=False,lastattacker=0)
    emit(0,'life_start',episode=G,ids=IDS,mode='no-manager',rule=sc.RULE)
    refs = []
    for t in (0,30,60):
        if t:
            refs.append(dict(slot=t//30,id=IDS[t//30],tick=t))
            emit(t,'life_end',key=refs[-1],same=True,state=state(t//30,True))
        emit(t,'life_sample',refs=refs.copy(),positions=[
            dict(removed=False,state=state(i,False)) for i in (0,1,2) if i==0 or i>t//30])
    emit(60,'life_endpoint',refs=refs,terminal=True,win=False)
    return dict(game=G,pid=27,seed=5,repeat=1,raw=key(G),arm='B',actors=IDS,
                stage=dict(rooms=[50]*3),life=ev,at90=dict(ticks=60,win=False),tickets=None)


def hand(role):
    ctx = dict(game=G,seat='h0',frame=1,call=1,seq=1)
    legal = [41,42]
    wire = encode(dict(context=dict(ctx,legal=legal),packet=dict(
        rows=[dict(id=i,values=row) for i,row in zip(legal,ROWS)]))).decode()
    ticket = dict(ctx,binding=head.sha(wire.encode()))
    packet = sample = None
    idx = 0
    if role=='L':
        x = model(95)
        packet = spec.packet(G,0,dict(model=key(x),step=95),x)
        draw = head.unit(packet['domain'],0)
        scores,p,best,_ = head.forward(x,ROWS,[True,True])
        idx,_ = head.pick(p,best,draw)
        sample = dict(counter=0,index=idx,draw=draw,scores=scores,probabilities=p)
    ev = [dict(game=G,tick=1,kind='proposal',data=dict(ticket=ticket,mask=[True,True],sample=sample)),
          dict(game=G,tick=1,kind='choice',data=dict(ticket=ticket,n=1,nIndex=0,index=idx,target=legal[idx]))]
    rows = []
    def add(channel,t,**d):
        rows.append(dict(episode=G,frame=t,channel=channel,data=d))
    add('route_inputs',1,wire=wire,binding=ticket['binding'])
    add('callback',4,seat='h0',seq=1)
    add('actions',7,seat='h0',seq=1,start=1,issued=4,requests=1,end=7,legal=legal,
        outcome='interrupted',target=legal[idx])
    add('callback',9,seat='h0',seq=2)
    add('actions',60,seat='h0',seq=2,start=8,issued=9,requests=1,end=60,legal=None,
        outcome='censored',target=legal[idx])
    rec = dict(arm=role,offset=dict(runtime=7),seats={
        'h'+str(i):dict(new=k,multi=k,calls=k,cache=0,issued=k*2,callbacks=k*2,resumed=k)
        for i,k in enumerate((1,0))})
    return life(),ev,rows,rec,packet


class Checks(unittest.TestCase):
    def test_design_and_orientations(self):
        docs = campaign()
        self.assertEqual(a.check_plan(docs,HISTORICAL),{n:key(model(n)) for n in (95,145)})
        e = docs['wk15l12.json']
        e['lanes']['a'],e['lanes']['b'] = e['lanes']['b'],e['lanes']['a']
        with self.assertRaisesRegex(ValueError,'orientation'):
            a.check_plan(docs,HISTORICAL)

    def test_wrong_model_or_step(self):
        packet = hand('L')[-1]
        pins = {95:key(model(95)),145:key(model(145))}
        a.publication(packet,pins,{})
        for bad in (dict(packet,step=94),dict(packet,weights=encode(model(145)).decode())):
            with self.assertRaisesRegex(ValueError,'behavior version'):
                a.publication(bad,pins,{})

    def test_partial_campaign(self):
        good = dict(status='COMPLETE',main='L/follow',games=72,index='i',training=False,
                    finalHoldout=False,promotion=False,contrasts=dict.fromkeys(('wk15n','wk15l','wk15f')))
        a.report_grid(good,'i','wk15')
        for bad in (dict(good,status='TECHNICAL_MATCH'),dict(good,games=71),dict(good,index='elsewhere')):
            with self.assertRaisesRegex(ValueError,'campaign'):
                a.report_grid(bad,'i','wk15')

    def test_death_follow_and_gap(self):
        g = life()
        ev = []
        for x in g['life']:
            if x['kind']=='life_sample':
                for pos in x['data']['positions']:
                    actor = pos['state']['id']
                    if actor in IDS[:2]:
                        t = x['tick']
                        ev.append(dict(kind='follow_sample',game=G,tick=t,
                                       data=dict(id=actor,count=t//30,action='Follow' if t else None)))
            ev.append(x)
        rec = dict(arm='F',offset={},follow=[2,0])
        out = m.extract(g,ev,[],rec,None)
        self.assertEqual(out['deaths'],{'h1':30,'h0':None})
        self.assertEqual(out['follow']['seats']['h1']['lastSample'],0)
        self.assertEqual(out['follow']['observed'],2)
        self.assertNotIn('multi',m.observation(out))
        with self.assertRaisesRegex(ValueError,'monitoring gap'):
            m.extract(g,[x for x in ev if x['kind']!='follow_sample'],[],rec,None)

    def test_missing_observed_terminal(self):
        g = life()
        g['life'].pop()
        with self.assertRaisesRegex(ValueError,'incomplete terminal'):
            m.extract(g,[],[],{},None)

    def test_restored_no_new_draw(self):
        for role in ('L','N'):
            out = m.extract(*hand(role),endpoints=(95,145))
            route = out['team']
            self.assertEqual(route['multi'],dict(count=1,first=1,last=1))
            self.assertEqual(route['intervals'],[[4,7],[9,60]])
            self.assertEqual((route['issued'],route['freshIssued'],route['callbacks']),(2,1,2))
            self.assertEqual((route['inFlight'],route['freshInFlight']),(54,3))
            if role=='L':
                m.finish_l(out,dict(parent=model(95),terminal=model(145)))
                self.assertEqual(out['shadow']['team']['multi'],1)
                self.assertEqual(out['shadow']['tickets'][0]['runtimeLine'],8)
            else:
                self.assertNotIn('shadow',out)
                self.assertIsNone(out['requests'][0]['counter'])
            self.assertIsNone(m.observation(out)['tail.noFlight'])

    def test_independent_endpoint_and_design_pins(self):
        docs = campaign()
        with self.assertRaisesRegex(ValueError,'frozen design'):
            a.check_plan(docs,key('other design'))
        with self.assertRaisesRegex(ValueError,'wrong L stream'):
            m.extract(*hand('L'),endpoints=(133,183))
        with self.assertRaisesRegex(ValueError,'wrong L stream'):
            m.extract(*hand('L'))
        proof = {'step':133,'model':key(model(133)),'weights':encode(model(133)).decode()}
        models = {}
        a.publication(proof,{133:key(model(133)),183:key(model(183))},models)
        self.assertEqual(models,{'parent':model(133)})

    def test_wrong_draw(self):
        args = hand('L')
        args[1][0]['data']['sample']['counter'] += 1
        with self.assertRaisesRegex(ValueError,'evaluation draw'):
            m.extract(*args)

    def test_missing_callback(self):
        args = hand('N')
        args[2].pop(1)
        with self.assertRaisesRegex(ValueError,'unbound callback'):
            m.extract(*args)

    def test_draw_and_distribution(self):
        q = dict(rows=ROWS,mask=[True,True],draw=.5,counter=0,seat='h0',frame=1,index=1,
                 nativeRank=0,runtimeLine=90,issued=None)
        trace = m.shadow(q,dict(parent=model(95),terminal=model(145)),'parent')
        self.assertEqual(trace['index'],dict(parent=1,terminal=0,base=1))
        pair = trace['pairs']['parentToTerminal']
        self.assertAlmostEqual(pair['tv'],-pair['chosenDelta'])
        summary = m.shadow_stats([trace])['pairs']['parentToTerminal']
        self.assertEqual((summary['changed'],summary['changedIssued']),(1,0))
        self.assertIsNone(m.shadow_stats([])['pairs']['parentToTerminal']['changeRate'])
        with self.assertRaisesRegex(ValueError,'behavior mismatch'):
            m.shadow(q,dict(parent=model(95),terminal=model(145)),'terminal')

    def test_overlap_same_frame_and_tail(self):
        def act(s,i,e):
            return dict(seat=s,issued=i,end=e,callbacks=[i,i],restored=False,outcome='failed')
        acts = [act('h0',40,70),act('h1',55,90),act('h0',100,100)]
        reqs = [dict(frame=60,rows=ROWS,seat='h0')]
        team = m.route(660,reqs,acts,{},m.SEATS)
        self.assertEqual((team['inFlight'],team['callbacks'],team['callbackTicks']),(50,6,3))
        self.assertTrue(team['tail']['noRequest'])
        self.assertFalse(team['tail']['noFlight'])
        self.assertEqual(team['tail']['inFlight'],30)
        late = m.route(660,[dict(frame=660,rows=[],seat='h0')],[],{},m.SEATS)
        self.assertFalse(late['tail']['noRequest'])
        self.assertTrue(late['tail']['noMulti'] and late['tail']['noFlight'])

    def test_denominators(self):
        def obs(seed,frame):
            reqs = [] if frame is None else [dict(frame=frame,rows=ROWS,seat='h0')]
            return dict(role='N',seed=seed,ticks=900,deaths={},team=m.route(900,reqs,[],{},m.SEATS))
        report = m.summarize([obs(1,10),obs(1,None),obs(2,70),obs(2,90)])
        stats = report['equalGeometry']
        self.assertEqual(stats['multi']['total'],3)
        self.assertEqual(stats['firstMulti'],dict(games=3,geometries=2,mean=45.))
        self.assertEqual(stats['anyFlight']['total'],0)

    def test_empty_and_forced(self):
        s = m.route(600,[dict(frame=1,rows=[],seat='h0'),dict(frame=5,rows=ROWS[:1],seat='h1')],[],{},m.SEATS)
        self.assertEqual((s['requests']['count'],s['ranked']['count'],s['multi']['count']),(2,1,0))
        self.assertFalse(s['tail']['noRequest'])
        self.assertTrue(s['tail']['noMulti'])
        with self.assertRaisesRegex(ValueError,'dead seat'):
            m.route(600,[dict(frame=12,seat='h0',rows=ROWS)],[],{'h0':11},m.SEATS)

    def test_panel_projection_boundary(self):
        # Only the ZIP layer is replaced here. Use real per-game checks on 72 handwritten records.
        docs = campaign()
        pool = sc.catalogue()
        items = [dict(archive='/scratch/'+j['run']+'.zip',series=j['series'],repeat=j['repeat'],
                      childSlot=j['childSlot'],**{k:key([k,j['run']]) for k in
                      ('request','approval','receipt','sha256')}) for j in docs['design.json']['jobs']]
        groups = a.panel.joint(docs,items)
        seen = set()
        for name,seq in groups.items():
            plan = docs['score-'+name+'.json']
            projection,outputs = [],[]
            for item in seq:
                run = Path(item['archive']).stem
                games = []
                for seed in docs[run+'.json']['seeds']:
                    tag,opening,_ = pool[seed]
                    for arm in 'AB':
                        ident = f'{run}-{seed}-{arm}'
                        role = plan['arms'][arm]
                        follow = role['mode']=='follow'
                        g = life()
                        g.update(game=ident,arm=arm,seed=seed,repeat=item['repeat'],process=key([run,arm]),
                                 policy=role,opening=opening,profile=a.t.PROFILE,build=a.t.BUILD,
                                 stage=sc.stage(opening,role['mode']),raw=key(ident),tickets=None if follow else [])
                        for x in g['life']:
                            x['game'] = ident
                            if x['kind']=='life_start':
                                x['data']['episode'] = ident
                            elif x['kind']=='life_sample' and x['tick']==0:
                                for pos,room in zip(x['data']['positions'],g['stage']['rooms']):
                                    pos['state']['hull'] = room
                        g['receipt'] = dict(sha=key(['decision',ident]),game=ident,set=tag,raw=g['raw'],pid=27,
                                            technicalPass=True,clean=True,training=False,opening=key(opening),
                                            policy=role,nonempty=None if follow else 0,valid=None if follow else 0)
                        projection.append(g)
                        games.append((g,ident))
                outputs.append((games,run))
            projection.sort(key=lambda g:(g['repeat'],plan['seeds'].index(g['seed']),g['arm']))
            rows = sorted([sc.check_game(plan,g,pool) for g in projection],
                          key=lambda g:(g['seed'],g['repeat'],g['arm']))
            score = dict(source=a.SOURCE,contrast=plan['comparison'],status='COMPLETE',completeGames=24,
                         plannedGames=24,missing=[],completePairs=12,plannedGroups=6,completeGroups=6,
                         training=False,promotion=False,games=rows)
            doc = dict(schema='n8-paired-evidence/1',plan=key(plan),source=a.SOURCE,games=projection)
            report = dict(schema='eval-review/1',plan=key(plan),projection=key(doc),code=a.t.CODE,
                          buildInputs=a.t.SOURCE,packages=[p for _,p in outputs],score=score)
            detail = dict(archives=seq,manifest=key(seq),plan=key(plan),projected=doc,report=report)
            moved = [dict(x,archive='/other/'+Path(x['archive']).name) for x in seq]
            with patch.object(a,'read_run',side_effect=outputs):
                self.assertEqual(len(a.verify_contrast(docs,moved,detail,plan,None,None,None,seen)),24)
            moved[0]['receipt']=key('foreign')
            with self.assertRaisesRegex(ValueError,'archive list mismatch'):
                a.bound_report(detail,plan,moved)
            score['games'][0]['ticks'] = 30
            with patch.object(a,'read_run',side_effect=outputs), self.assertRaisesRegex(ValueError,'terminal or counts'):
                a.verify_contrast(docs,seq,detail,plan,None,None,None,set())
        self.assertEqual(len(seen),216)


if __name__=='__main__':
    unittest.main()
