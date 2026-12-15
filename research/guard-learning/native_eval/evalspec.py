"""Portable evaluation contract. No launcher, optimizer, checkpoint or scheduler state."""
import json
import math
import re
from pathlib import Path
import head

need, raw, key, sha = head.need, head.encode, head.digest, head.sha
SOURCE = {'F':'native-follow', 'N':'native-route-v6', 'L':'frozen-six/1'}
SCOPE = 'native-evaluation'
TEMPLATE = '8f6a9073453334d93599249f5120467abe6b0662f6751fc798b91e54efd1541c'
BASE = 'b841626aa2489888306e031464ceb5aac8980dc085e63a189967a4ef7e66c0cd'
PREFIX = 'LocalMods/Deep-Diving-Armory/sub/'
LANES = ('a','b')


def load(path, pin=None):
    need(path.is_file() and not path.is_symlink(), 'missing or linked '+path.name)
    data = path.read_bytes()
    obj = json.loads(data, object_pairs_hook=head.strict)
    need(raw(obj)==data and (pin is None or sha(data)==pin), 'wrong bytes '+path.name)
    return obj


def exact(a,b,why):
    need(raw(a)==raw(b), why)


def registered(registry, seeds, engine, template):
    need(key([template])==TEMPLATE, 'job template')
    need(set(registry)=={'schema','set','openings'} and registry['schema']=='native-eval-openings/1'
         and re.fullmatch('[A-Za-z0-9._-]{1,80}',registry['set']), 'opening collection')
    items = registry['openings']
    need(type(items) is list and items and type(seeds) is list and 1<=len(seeds)<=2 and
         all(type(i) is int for i in seeds) and len(set(seeds))==len(seeds), 'one or two unique seeds')
    seen = {}
    for x in items:
        need(set(x)=={'seed','fixture','sub'}, 'opening fields')
        n,f = x['seed'],x['fixture']
        need(type(n) is int and 0<=n<2**31 and n not in seen, 'duplicate or invalid opening')
        need(set(f)==set(template['fixture']) and all(type(v) is int for k,v in f.items() if k!='layout')
             and (f['hunterKit'],f['entrantKit'],f['hunters'])==(0,1,2)
             and f['side'] in (-1,1) and 0<f['hops']<65536 and f['home']!=f['target']
             and all(0<f[k]<65536 for k in ('home','target'))
             and re.fullmatch("[a-zA-Z0-9_'-]+",f['layout']), 'fixture domain')
        path = PREFIX+f['layout']+'.sub'
        need(head.valid_sha(x['sub']) and engine.get(path)==x['sub'], 'unknown hull or digest')
        name = 'dda-duty-'+str(n)
        job = dict(template, **x, opening=name, rooms=[f['home'],f['home'],f['target']],
                   geometry='{layout}:{home}:{target}'.format(**f),
                   start=dict(template['start'],sub_path=path,level_seed=name))
        if n==template['seed']:
            exact(job,template,'historical opening changed')
        seen[n] = job
    need(set(seeds)<=set(seen),'unregistered seed')
    return [seen[n] for n in seeds]


def validate(e,engine):
    need(set(e)==set('schema run base code registry allow seeds lanes template training updates holdout engineRandomnessLocked'.split())
         and e['schema']=='native-eval/1' and e['base']==BASE and head.valid_sha(e['code'])
         and re.fullmatch('[a-z][a-z0-9]{1,15}',e['run'])
         and e['training'] is e['holdout'] is e['engineRandomnessLocked'] is False
         and type(e['updates']) is int and e['updates']==0 and key(e['registry'])==e['allow'], 'evaluation scope')
    need(set(e['lanes'])==set(LANES),'lane count')
    models = []
    for a in e['lanes'].values():
        need(a['role'] in SOURCE and set(a)=={'role','published'},'arm')
        v = a['published']
        if a['role']=='L':
            need(set(v)==set('file pin state model step receipt'.split()) and
                 re.fullmatch(r'(resident-finished-[0-9]+-[0-9a-f]{16}|finished-142V-yPgQgaF6)\.json',v['file'])
                 and all(head.valid_sha(v[k]) for k in ('pin','state','model','receipt'))
                 and type(v['step']) is int and v['step']>0, 'published weights')
            models.append(v['model'])
        else:
            need(v is None,'unexpected model')
    need(models and len(set(models))==len(models), 'require L and distinct policies')
    return registered(e['registry'],e['seeds'],engine,e['template'])


def packet(game,index,publication,model):
    head.validate(model)
    need(key(model)==publication['model'] and model['step']==publication['step'], 'weight mismatch')
    return dict(schema='eval-weights/1',game=game,index=index,domain='native-eval/1/'+game,
                model=key(model),step=model['step'],weights=raw(model).decode())


def project(e,engine,nonce,lane,model):
    chosen = validate(e,engine)
    need(re.fullmatch('[a-zA-Z0-9]{8}',nonce) and lane in LANES, 'worker identity')
    arm = e['lanes'][lane]
    role,pub = arm['role'],arm['published']
    need((model is None)==(role!='L'),'weight isolation')
    jobs,deployed,files = [],[],{}
    for i,x in enumerate(chosen):
        game = f"res-{nonce}-{e['run']}-{lane}-{i}-{role}"
        stream = digest = None
        if pub:
            pkt = packet(game,i,pub,model)
            files[f'packet{i}'] = pkt
            stream,digest = dict(domain=pkt['domain'],start=0),key(pkt)
        actual = dict(x,episode=game)
        deployed.append(actual)
        jobs.append(dict(schema='native-eval-job/1',scope=SCOPE,episode=game,ordinal=i,
                         scenario=key(dict(x,episode=None)),opening=x['opening'],geometry=x['geometry'],
                         pair=e['run']+'-'+str(i),arm=role,model=pub and pub['model'],source=SOURCE[role],
                         packet=digest,stream=stream,authorized=False,trainable=False))
    plan = dict(schema='eval-worker/1',scope=SCOPE,cap=len(jobs),jobs=jobs,model=pub and pub['model'],
                evaluation=key(e),training=[],authorized=False,updates=0,engineRandomnessLocked=False)
    permit = dict(schema='eval-scope/1',scope=SCOPE,training=False,updates=0,engineStarts=1,
                  retries=0,maxGames=len(jobs),authorized=False,plan=key(plan),jobs=key(deployed),
                  jobDigests=list(map(key,jobs)),label=lane)
    return dict(files,plan=plan,jobs=deployed,permit=permit)


def snapshot(p,j):
    if j['arm']!='L':
        need(j['packet'] is j['stream'] is None,'model leakage')
        return None
    a = load(p/('packet%d.json'%j['ordinal']),j['packet'])
    need(a['game']==j['episode'] and a['index']==j['ordinal'] and a['model']==j['model']
         and a['domain']=='native-eval/1/'+j['episode'] and j['stream']==dict(domain=a['domain'],start=0),
         'wrong draw domain')
    return a


def worker(p):
    t = p.parent.parent
    d = t/'pending'
    req = load(d/'request.json')
    e = load(d/'eval.json',req['evaluation'])
    load(d/'dependencies.json',BASE)
    root = Path(req['root'])
    need(root.name==e['run'] and req['cap']==len(e['seeds']) and req['groups']==[['a','b']]
         and req['mode']==('duo' if req['cap']==1 else 'pair'), 'worker topology')
    files = list(p.glob('packet*.json'))
    model = None
    if e['lanes'][p.name]['role']=='L':
        model = json.loads(load(p/'packet0.json')['weights'],object_pairs_hook=head.strict)
    expected = project(e,load(p/'engine.json'),root.parent.name.split('.')[-1],p.name,model)
    need({f.stem for f in files}=={k for k in expected if k.startswith('packet')}, 'unexpected packet')
    for k,v in expected.items():
        exact(load(p/(k+'.json')),v,'substituted '+k)
    return expected


def score(a,i,rows,mask,sample):
    draw = head.unit(a['domain'],i)
    scores,probs,best,_ = head.forward(json.loads(a['weights']),rows,mask)
    idx,_ = head.pick(probs,best,draw)
    need(type(sample) is dict and set(sample)=={'counter','index','draw','scores','probabilities'} and
         type(sample['index']) is type(sample['counter']) is int and type(sample['draw']) is float and
         (sample['counter'],sample['index'],sample['draw'])==(i,idx,draw), 'wrong evaluation draw')
    errors = []
    for k,expected in [('scores',scores),('probabilities',probs)]:
        actual = sample[k]
        need(type(actual) is list and len(actual)==len(expected) and all(map(head.real,actual)), 'score shape')
        errors.append(max((abs(x-y) for x,y in zip(actual,expected)),default=0))
    need(max(errors)<=2e-12,'policy replay')
    return idx,errors


def roster(events,ids,profile):
    """Bind the final successful roster queries to the actual deployed actors."""
    need(len(ids)==len(set(ids))==3 and all(type(h) is int and 0<h<=65535 for h in ids),
         'invalid deployment IDs')
    replies = {x['data']['cmd']:x['data']['answer'] for x in events if x['kind']=='command'}
    for cmd,actors in [('roster deep_ghost_hunter_elite 0',ids[:2]),('roster ddacrew 1',ids[2:])]:
        found = [int(line.split()[1][3:]) for line in replies.get(cmd,[]) if line.startswith('DDACAST id=')]
        need(sorted(found)==actors,'deployed roster')
    rows = []
    for line in replies.get('stage status',[]):
        if line.startswith('DDASTAGED'):
            rows.append(head.strict(re.findall(r'(\w+)=([^\s]+)',line)))
    need(len(rows)==3 and [x['id'] for x in profile]==list(map(str,ids)), 'stage identities')
    exact(sorted(rows,key=lambda x:x['id']), sorted(profile,key=lambda x:x['id']), 'stage profile')


def roles(events,ids,commands,arm):
    evidence = [x for x in events if x['kind']=='follow_role']
    need(len(evidence)==(2 if arm=='F' else 0), 'follow attribution')
    need(arm in SOURCE and len(ids)==3 and len(set(ids))==3, 'invalid actors')
    need('DDACOMBAT registered' in commands['combat registered'],'executor')
    for i,h in enumerate(ids[:2]):
        status = commands[str(h)].split('|')[0]+' '+commands[f'duty {h}']+' '
        mode = 'follow' if arm=='F' else 'adaptive'
        duty = [x['data']['cmd'] for x in events if x['kind']=='command' and
                x['data']['cmd'].startswith(f'duty {h} ')]
        station = f'duty {h} hunter station'
        need(duty==[f'duty {h} auto '+mode]+([] if arm=='F' else [station])
             and 'role=hunter' in commands[duty[0]] and 'DDABREACH on' in commands[f'breach {h} on']
             and all(x in status for x in (f'id={h} N8 ',' role=hunter ',' executor=registered ',' barrier=None ')),
             'role assignment')
        if arm=='F':
            need(' station=' not in status and ' route=' not in status and evidence[i]['tick']==0
                 and evidence[i]['data']==dict(id=h,entries=64,follow=64,route=False,station=False,relay=False),
                 'non-follow assignment')
        else:
            need(' station=Hunter ' in status and ' route=6 ' in status,'route-v6 assignment')


def detail(r):
    need(r['trainingDraws']==r['updates']==0 and r['authorized'] is r['trainingEligible'] is r['trainable'] is False,
         'training contamination')
    if r['arm']=='F':
        need(not any(r['stats'][k] for k in ('choose','new','executions','draws')), 'follow routed')
    return {k:r[k] for k in ('episode','arm','policy','scenario','pair','opening','verdict','stats','seats',
                              'error','clocks','pid','checks','follow','deaths','polls','samples','offset','trainingDraws','updates','trainable')}


def follow_counts(events,ids,arm):
    counts = {}
    actual = [(x['tick'],x['data']) for x in events if x['kind']=='follow_sample']
    expected = []
    if arm=='F':
        for x in events:
            if x['kind']=='life_sample':
                gone = {r['id'] for r in x['data']['refs']}
                expected.extend((x['tick'],h) for h in ids[:2] if h not in gone)
    need([(tick,d['id']) for tick,d in actual]==expected, 'follow monitoring gap')
    for tick,d in actual:
        h,n = d['id'],d['count']
        need(type(n) is int and n>=counts.get(h,0) and
             d==dict(id=h,count=n,action='Follow' if n else None), 'follow decision drift')
        counts[h] = n
    return [counts.get(h,0) for h in ids[:2]] if arm=='F' else None


def placement(events,job):
    f = job['fixture']
    load_event, = [x['data'] for x in events if x['kind']=='load']
    need((load_event['sub'],load_event['seed'])==(job['start']['sub_path'],job['opening']), 'scene loading')
    expected = ['fixture hunter 0 %d %d'%(f['home'],-f['side']*offset) for offset in (70,30)]
    expected.append('fixture crewkit 1 %d %d'%(f['target'],100*f['side']))
    commands = [x['data'] for x in events if x['kind']=='command' and x['data']['cmd'].startswith('fixture ')]
    need([x['cmd'] for x in commands]==expected and all('DDAFIXTURE queued' in ' '.join(x['answer'])
         for x in commands), 'spawn offsets')
