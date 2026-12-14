"""Pinned, offline S1/S2 intake. No launch code or paths to a live build."""
import hashlib
import sys
import types
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

BASE = "9bda8db9985dc1e99c4f2fb67c50c2fd6f4bae1e"
LIB = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
ENGINE = ("probe124-stop-20261214-v2L7yXu2.zip",
          "5ae88beba2cfe981f6d97a0f6e89bd9c222d11f8faa2db63a769ff7b76c1bce2",
          "5d03bac47600bf60fc53b3302e707fd6b816626a651ecb46875b953dd83b3f0a")
RULE = ("prefix-124V-qXV6Fvrd.zip",
        "8a308a563b6a264f01369b11815dfde05c7b17d0b8248a51e0ab032b68c99eaf",
        "47505c00a8139a9ee7081c33f5851643dc31ccfc1d8829ac4df5cd25372ae3fc")
FREEZE = "9f368b003d2afa707ca97b41784b82d678522bcb8c11eee6527cb622c6f51a56"
PINS = ["0a849a61cc39f0be4b7ce59d245422e787857e6280e6b1770915f6467fa7e797",
        "04ea8efbfc242e1bb0365835bb23b9e35ab94af0a2b7e85af9dbc8bb527c22c7"]
DDA = "LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
FILES = "README.md sources.py front.py inverse.py fixtures.py audit.py verify.sh".split()


def bundle(anchor):
    raw = (LIB/anchor[0]).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=anchor[1]:
        raise ValueError("zip anchor",anchor[0])
    z = ZipFile(BytesIO(raw))
    if len(z.namelist())!=len(set(z.namelist())):
        raise ValueError("duplicate zip member")
    return z


def locked(name):
    if name not in ("basis","prefix","reverse","cases"):
        raise ValueError("algorithm")
    root = RULE[0][:-4]+"/"
    with bundle(RULE) as z:
        if hashlib.sha256(z.read(root+"receipt.json")).hexdigest()!=RULE[2]:
            raise ValueError("rule receipt")
        data = z.read(root+"code/"+name+".py")
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    exec(compile(data, "<124-V/"+name+".py>", "exec"),mod.__dict__)
    return mod


rules = locked("basis")
need,parse,sha,digest,enc = rules.need,rules.parse,rules.sha,rules.digest,rules.enc


def lines(raw):
    return {i:parse(s) for i,s in enumerate(raw.splitlines(),1)}


def once(E,k):
    rows = [i for i,x in E.items() if x['kind']==k]
    need(len(rows)==1,'unique event',k)
    return rows[0]


def stream_guard(E,R,game,pid):
    need(list(E)==list(range(min(E),max(E)+1)) and list(R)==list(range(1,len(R)+1)),'line gap')
    last = -1
    for i,e in E.items():
        need(e['pid']==pid and e['game']==game,'event owner',i)
        need(e['tick']>=last,'event order',i)
        last = e['tick']
    last = -1
    for i,r in R.items():
        need(r['episode']==game and r['ordinal']==i,'runtime owner',i)
        need(r['frame']>=last,'runtime order',i)
        last = r['frame']


def envelope_pair(a,b):
    need(a['game']!=b['game'] and a['pid']!=b['pid'] and a['exeHash']!=b['exeHash']
         and a['nonceHash']!=b['nonceHash'],'independent process')
    need(a['jobHash']!=b['jobHash'] and a['scenario']==b['scenario']
         and a['modules']==b['modules'],'matched deployment')


def unit(z,i,summary,freeze,plan,jobs,build,engine,baseline):
    name = ('S1','S2')[i]
    job, template, slot = jobs[i],plan['jobs'][i],freeze['slots'][i]
    game = job['episode']
    def raw(k):
        return z.read('evidence/native/'+name+'/'+k)
    def obj(k):
        return parse(raw(k+'.json'))
    rc,rec,ok = obj('receipt'),obj('round1'),obj('accepted')
    signed = summary['units'][i]
    pid = rc['pid']
    need(sha(raw('receipt.json'))==PINS[i]==ok['receipt']==signed['approval'] and
         signed['job']==name and signed['accepted'] and rc['status']=='PASS' and
         rc['ordinal']==slot['ordinal']==template['ordinal']==i and rc['batch']==FREEZE and
         rc['freeze']==digest(slot) and rc['plan']==freeze['plan'] and rc['permit']==freeze['permit']
         and rc['starts']==rc['boot']==len(rc['episodes'])==1 and not rc['trainable'] and
         not rc['authorized'] and rc['updates']==rc['draws']==0,'unit receipt',name)
    signed_game, = rc['episodes']
    need(signed_game==signed['episode'] and signed_game['record']==rc['checked']==sha(raw('round1.json'))
         and signed_game['game']==rec['episode']==signed['game']==game=='p124-27255-'+name+'-N'
         and pid==rec['pid']==signed['pid'] and rec['job']==slot['job']==digest(template)
         and rec['arm']==template['arm']=='N' and rec['policy']==template['source']=='native-route-v6'
         and template['model'] is None and template['stream'] is None,'signed job',name)
    need(template['scenario']==digest(plan['scenario']) and template['episode']==game and
         job==dict(plan['scenario'],episode=game,build=build['dda']) and job['seed']==27255 and
         job['mode']=='N' and job['tier']==8 and slot['deployment']==digest([job]) and
         parse(raw(game+'.registration'))==dict(game=game,opening=job['opening'],geometry=job['geometry']),
         'deployment',name)
    w,launch,intent = obj('watch'),obj('launch'),obj('intent')
    exe = Path(slot['exe'])
    need(exe.parts[-3:]==(name,'game','Probe') and launch['slot']==digest(slot) and
         intent['fixture'] is False and intent['freeze']==FREEZE and intent['job']==template and
         intent['deployment']==digest([job]) and intent['exe']==str(exe) and w['pid']==w['waitPid']==pid
         and int(w['ready'][0])==pid and w['exit']==0 and w['gone'] and
         all(x['pid']==pid for x in w['samples']) and w['samples'][-1]['exe']==str(exe),'pid',name)
    eb,rb = raw('events.jsonl'),raw('runtime.jsonl')
    need(sha(eb)==signed['eventHash'] and sha(rb)==signed['raw'],'raw pin',name)
    events,R = lines(eb),lines(rb)
    ix = {k:once(events,k) for k in ('boot','content','ready','binding','load','loaded','graph','stage',
           'life_start','life_endpoint','round_end','ack','done')}
    need(list(ix.values())==sorted(ix.values()) and ix['boot']==1 and ix['done']==len(events),'phases',name)
    def at(k):
        return events[ix[k]]['data']
    lo,hi = ix['binding'],ix['round_end']
    E = {k:events[k] for k in range(lo,hi+1)}
    need(all(x['pid']==pid for x in events.values()) and rec['offset']==dict(events=lo-1,runtime=0)
         and all(events[k]['game']=='' for k in range(1,lo)) and
         all(events[k]['game']==game for k in range(hi+1,len(events)+1)),'process scope',name)
    stream_guard(E,R,game,pid)
    boot,content = at('boot'),at('content')
    mods = {str(Path(x['path']).relative_to(exe.parent)):x['sha'] for x in content['mods']}
    need(boot['exe']==str(exe) and boot['entry']==rc['entry']==slot['entry']==build['entry']==engine['Probe.dll']
         and boot['sha']==engine['DedicatedServer.dll'] and not boot.get('fixture',False) and
         not content['errors'] and len(mods)==len(content['mods']) and mods[DDA]==job['build'] and
         all(engine[k]==v for k,v in mods.items()) and job['sub']==engine[job['start']['sub_path']] and
         not at('ready')['clients'] and not at('ready')['started'],'loaded content',name)
    need(at('binding')==rec['binding']==dict(index=0,ordinal=i,episode=game,job=digest(template),
         deployment=digest(job),plan=freeze['plan'],permit=freeze['permit'],baseline=baseline,
         cursor=0,authorized=False,source='native-route-v6'),'binding',name)
    need(at('load')['sub']==job['start']['sub_path'] and at('load')['seed']==at('loaded')['level']
         ==job['start']['level_seed']==job['opening'] and at('loaded')['sub']==job['fixture']['layout']
         and at('graph')['weights']==baseline and rec['opening']['map']==digest(at('graph')),'map',name)
    stage = at('stage')
    ids = stage['ids']
    begin = R[1]['data']
    need(len(set(ids))==len(ids)==3 and signed_game['ids']==at('life_start')['ids']==rec['opening']['ids']==ids
         and at('life_start')['episode']==game and at('life_start')['rule']==job['lifeRule']
         and [int(x['id']) for x in stage['profile']]==ids
         and [{k:v for k,v in x.items() if k!='id'} for x in stage['profile']]==job['profile']
         and R[1]['channel']=='starts' and R[1]['frame']==0 and begin['ids']==ids[:2] and
         begin['initial']==rec['opening']['spawn'] and [r[3] for r in begin['initial']]==job['rooms']
         and begin['episode']==game,'roster and spawn',name)
    gate = raw('gate0.ready')
    proof, = lines(raw('approvals.jsonl')).values()
    p = proof['data']
    need(proof['kind']=='verified' and p['offer']==parse(gate)==dict(index=0,episode=game,pid=pid,
         nonce=w['nonce'],events=sha(b''.join(eb.splitlines(keepends=True)[:hi])),runtime=sha(rb))
         and p['digest']==at('ack')['offer']==sha(gate) and p['record']==rc['checked'] and
         w['samples'][p['sample']-1]['at']==p['live'],'gate',name)
    for side in 'starts route_inputs ranks actions switches closure senses positions'.split():
        need(enc([x['data'] for x in R.values() if x['channel']==side])==
             enc(list(lines(raw(side+'.jsonl')).values())),'sidecar',name,side)
    stop = events[ix['life_endpoint']]['tick']
    need(stop==signed_game['tick']==R[len(R)]['frame']==events[hi]['tick'] and at('life_endpoint')['terminal']
         and at('round_end')['episode']==game and not at('round_end')['updates'] and
         all(e['worlds']==events[ix['stage']]['worlds']+e['tick'] for e in E.values()
             if e['kind'].startswith('life_')),'clock',name)
    motion = [(n,e['tick']) for n,e in E.items() if e['kind']=='life_motion']
    need([t for _,t in motion]==list(range(stop+1)) and
         [e['tick'] for e in E.values() if e['kind']=='life_sample']==list(range(0,stop+1,30))
         and rec['frames']==len(motion),'coverage',name)
    for n,t in motion:
        d = E[n]['data']
        active = [a['id'] for a in d['positions']]
        absent = [ids[x['slot']] for x in d['refs']]
        need(sorted(active+absent)==sorted(ids),'motion roster',name,n)
    evidence = dict(unit=name,game=game,pid=pid,exeHash=sha(str(exe).encode()),nonceHash=sha(w['nonce'].encode()),
         scenario=template['scenario'],jobHash=digest(job),jobRow=i+1,localJobRow=1,modules=mods,
         index=ix,gate=sha(gate),events=sha(eb),runtime=sha(rb),lines=[len(events),len(R)],receipt=PINS[i],
         round=rc['checked'],roles=dict(zip(rules.ROLES,ids)),level=at('loaded')['level'],
         engineSeed=at('loaded')['random'],spawn=begin['initial'],frames=len(motion),endpoint=stop,
         loadClock=dict(worldAtBinding=events[lo]['worlds'],worldAtStage=events[ix['stage']]['worlds']))
    b = dict(E=E,R=R,job=job,meta=dict(ids=ids,life=dict(frames=len(motion)),scope=ix))
    return b,evidence,rec


def intake():
    with bundle(ENGINE) as z:
        def get(name):
            return z.read("evidence/"+name)
        def doc(name):
            return parse(get(name+".json"))
        summary,freeze,plan,jobs,build,engine,permit = [doc(n) for n in
            ('receipt','native/freeze','native/plan','native/jobs','build','engine','native/permit')]
        need(sha(get('receipt.json'))==ENGINE[2] and summary['status']=='STOP' and
             sha(get('native/freeze.json'))==summary['freeze']==FREEZE and freeze['fixture'] is False,'original')
        need(freeze['deployment']==digest(jobs) and freeze['build']==digest(build)
             and build['engine']==sha(get('engine.json')) and freeze['plan']==digest(plan)==permit['plan']
             and freeze['permit']==digest(permit) and plan['engineRandomnessLocked'] is False
             and permit['model'] is None and not permit['training'],'identity')
        sources = {n:sha(get('source/'+n)) for n in rules.CODES+['Life.cs']}
        need(all(freeze['files']['source/'+n]==h for n,h in sources.items())
             and permit['baseline']==sources['route-v6.json'],'sources')
        values = doc('source/route-v6')
        need(len(values)==6 and build['dda']==engine[DDA],'executed N')
        rows = [unit(z,i,summary,freeze,plan,jobs,build,engine,permit['baseline']) for i in (0,1)]
        envelope_pair(rows[0][1],rows[1][1])
        for b,_,_ in rows:
            b['weights']=values
        return rows,dict(originalStatus='STOP',freeze=FREEZE,deployment=digest(jobs),build=build['dda'],
                         plan=digest(plan),engineRandomnessLocked=False,files=sources,
                         processes=[x[1] for x in rows])


def confirm_ticket(b,rec,i,req,rank):
    """Check the independently found offsets against the signed round after joining."""
    E,R=b['E'],b['R']
    w=R[rank-1]['data']
    wire=parse(w['wire'])
    c=wire['context']
    s=c['seat']
    j=rules.SEATS.index(s)
    d=R[rank]['data']
    key=E[req]['data']
    pick=E[req+2]['data']
    t=R[rank]['frame']
    rows=wire['packet']['rows']
    need(wire['packet']['version']=='route-descriptor/1' and key['slot']==j
         and key['id']==b['meta']['ids'][j]==d['id'] and key['seq']==c['seq']
         and c['game']==b['job']['episode'] and c['opening']==b['job']['opening']
         and c['geometry']==b['job']['geometry'] and c['seat']==d['seat']
         and c['frame']==t==d['frame']==E[req]['tick'] and w['binding']==sha(w['wire'].encode()),
         'raw identity',req,rank)
    expected=dict(game=c['game'],seat=s,seq=key['seq'],call=c['call'],frame=t,binding=w['binding'])
    need(pick['ticket']==E[req+1]['data']['ticket']==expected and pick['source']=='native-route-v6'
         and pick['n']==i+1 and E[req+1]['data']['sample'] is None and
         E[req+1]['data']['mask']==[True]*len(rows) and len(d['scores'])==len(rows)>0
         and [x['id'] for x in rows]==d['legal']==c['legal'] and all(len(x['values'])==6 for x in rows)
         and pick['index']==pick['nIndex']==d['scores'].index(max(d['scores']))
         and d['legal'][pick['index']]==d['pick']['actual']==d['original']==pick['target'],
         'raw choice',req,rank)
    prior=R[rank-2]['data']['previous']
    need(R[rank-2]['channel']=='before' and d['previousSeq']==(None if prior is None else prior['seq'])
         and R[rank+1]['channel']=='execution' and R[rank+1]['data']['legal']==d['legal']
         and R[rank+2]['channel']=='return' and R[rank+1]['data']['goal']==R[rank+2]['data']['target']==pick['target']
         and all(R[m]['frame']==t for m in range(rank-2,rank+3)),'runtime chain',rank)
    x=rec['requests'][i]
    offset=min(E)-1
    need((x['input'],x['rank'],x['proposal']+offset,x['choice']+offset,x['returned'],x['execution']['open'])==
         (rank-1,rank,req+1,req+2,rank+2,rank+1) and x['seat']==s and x['ticket']==expected and
         x['frame']==t and x['actual']==pick['target'] and x['legal']==d['legal'] and
         x['values']==[y['values'] for y in rows] and x['nScores']==d['scores'],'signed rows',req,rank)
    return dict(rank=rank,request=req,time=t,seq=key['seq'],target=pick['target'],execution=rank+1)


def check_join(E,R,game):
    """Strict slice/sequence checks shared by the real readers and toy tapes."""
    need(list(E)==list(range(min(E),max(E)+1)) and list(R)==list(range(1,len(R)+1)),'line gap')
    need(all(a['frame']<=b['frame'] for a,b in zip(R.values(),list(R.values())[1:])),'runtime order')
    need(R[1]['data']['episode']==game,'roster')
    for n,x in R.items():
        if x['channel']=='ranks':
            need(x['data']['episode']==game,'foreign rank')
            need([R.get(i,{}).get('channel') for i in range(n-2,n+3)]==
                 ['before','route_inputs','ranks','execution','return'],'rank window',n)
        if x['channel']=='callback':
            need([R.get(i,{}).get('channel') for i in range(n+1,n+3)]==
                 ['callback_return','seek_return'],'callback window',n)
