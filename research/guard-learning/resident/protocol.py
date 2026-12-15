"""Resident profile and read-only checks shared by the live gate and archived reader."""
from contract import *
import boundary
import reader134
from journal import rows

GROUPS=['scripts','components','level','bodies','map','submarines','characters','ai','bridge','managers','coroutines']


def profile(t,name,dry):
    need(not dry and name.isalnum(),'private worker')
    w=t/('unit-'+name)
    return f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{w}/game/Probe"))
(deny file-write*)
(allow file-write* (subpath "{w}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "$HOME/Library/Application Support/Steam/steamapps/common/Barotrauma/Barotrauma.app/Contents/MacOS") (subpath "$HOME/Library/Application Support/Daedalic Entertainment GmbH/Barotrauma") (subpath "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"))
(deny file-read* (subpath "{t.parent}"))
(allow file-read-metadata (literal "{t.parent}") (literal "{t}"))
(allow file-read* (subpath "{w}"))
'''


def check(p,test,prelaunch=False):
    need(not test,'native only')
    z=read(p/'freeze.json')
    o=read(p/'plan.json')
    r=read(p/'permit.json')
    jobs=read(p/'jobs.json')
    keys=boundary.jobs(o)
    need(o['schema']=='resident-n/1' and o['scope']=='native-residency-development' and
         [j['episode'] for j in jobs]==keys==z['keys'] and all(x.startswith('res-') for x in keys) and
         r==dict(schema='resident-scope/1',scope=o['scope'],training=False,model=None,updates=0,engineStarts=1,
                 retries=0,maxGames=len(jobs),authorized=False,plan=key(o),jobs=key(jobs),
                 jobDigests=list(map(key,o['jobs'])),label=p.name),'schedule identity')
    for k in ('plan','jobs','permit','engine'):
        need(pin(p/(k+'.json'))==z[k],'changed '+k)
    need(pin(p/'source/route-v6.json')==WEIGHTS and z['name']==p.name and z['engineStarts']==1,'N only')
    if not prelaunch:
        m=read(p/'manifest.json')
        need(all(m[k]==z[k] for k in ('entry','plan','exe','image')),'loaded manifest')
    return o,r,jobs


def inspect_round(ev,idx,record):
    def one(kind):
        a,=[e['data'] for e in ev if e['kind']==kind]
        return a
    need(ev[0]['data']['index']==idx and ev[0]['kind']=='binding','barrier index')
    stage,endpoint=next(x for x in ev if x['kind']=='stage'),next(x for x in ev if x['kind']=='life_endpoint')
    need(0 < stage['mono']-ev[0]['mono'] < 177 and 0 < endpoint['mono']-stage['mono'] and
         all(a['mono']<=b['mono'] for a,b in zip(ev,ev[1:])),'monotonic game clock')
    end=one('native_end')
    need(end['held']==end['target'] and end['world'] and end['owned'] and
         end['pending']==one('unloaded')['pending'] and end['pending']['entities']==0,'unload owner')
    c=one('cohorts')
    a=c['rows']
    need(c['phase']=='clear' and [(x['round'],x['kind']) for x in a]==
         [(n,k) for n in range(idx+1) for k in GROUPS] and
         all(type(x['total']) is int and type(x['alive']) is int and 0<=x['alive']<=x['total']
             and (x['total']>=1 or x['kind']=='coroutines') for x in a),'cohort identity')
    need(all(x['total']>=3 for x in a if x['kind']=='characters'),'character probes')
    callbacks=one('retired_callbacks')
    sizes={x['kind']:x['total'] for x in a if x['round']==idx}
    loaded,=[e for e in ev if e['kind']=='loaded']
    limit=check_tracking(end.get('tracking'),idx,sizes,loaded['worlds'],endpoint['worlds'],
                         one('before_clear')['counts']['items'])
    # Only the leading item slots of the merged map cohort may own a callback.
    check_callbacks(callbacks,idx,dict(sizes,map=limit),end['pending']['coroutines'],
                    one('retention')['proof']['instances'],end.get('bindings',[]))
    record['deferred']=callbacks
    queue=one('unloaded')['conditions']
    size=one('scratch')['Item.itemsWithPendingConditionUpdates']
    ids=queue['slots']
    need(type(size) is int and size==queue['before']==queue['removed']==len(ids)==len(set(ids)) and
         all(type(j) is int and 0<=j<limit for j in ids) and queue['round']==idx and
         queue['after']==0,'condition queue')
    record['conditionQueue']=queue
    op,cl,fin=[one(k) for k in ('script_open','script_close','script_unloaded')]
    need(op['source']=='8fb9ee08850a52a4ab007669833a7f351f940ec84e881276f9f4cc0a6f70eabd' and
         op['root']==cl['root']==fin['root'] and op['index']==idx==cl['index']==fin['index'] and
         op['state']==('Unloaded' if idx else 'Running') and op['reinitialized']==(idx>0) and
         op['active']=='Running' and fin['state']=='Unloaded' and cl['bound'] and fin['detached']
         and cl['before']==fin['before']>=0 and fin['pending']==fin['owned']>=0 and fin['after']==0,
         'script ownership')
    module=one('retention')['proof']['instances'][op['root']['instance']]
    need(module['live'] and (op['module'],op['source'],op['context'])==
         (module['mvid'],module['source'],module['context']),'script instance')
    need(op['hooks']['post'] and op['hooks']['ends'] and op['hooks']['subscribers']>0 and op['hooks']['patches']>0,
         'live native callbacks')
    names=[e['kind'] for e in ev]
    seq=['binding','script_open','load','loaded','stage','life_endpoint','before_clear','drained','native_end',
         'retired_callbacks','scratch','unloaded','script_close','script_unloaded','isolated','cohorts','clear_check','clear','retention','round_end']
    need([n for n in names if n in seq]==seq,'lifecycle order')
    record.update(plugin=op,timers=fin)
    retained=sum(x['alive'] for x in a)
    record.update(cohorts=a,owned=end,retained=retained,interval=[stage['mono'],endpoint['mono']])
    if retained or any(x['kind'] in ('root_report','script_paths','initial_residual') for x in ev):
        record['guard']['fault']=record['guard']['fault'] or 'cohort retained'
    return record


def diagnoses(ev,build,test,base):
    need(not test,'no fixtures')
    out=base(ev,build,False)
    cat=Path(__file__).with_name('coverage.json')
    need(pin(cat)=='c6567b78f951d472a933bfff3577af237e1f6eeea509298fbd5fdc8a2fcb8040','roots')
    for i,r in enumerate(out):
        need('line' in r and r['index']==i,'torn diagnostic')
        x=ev[r['line']-1]
        part=[e for e in ev if e['game']==x['game']]
        catalog=[dict(a,round=i) for a in read(cat)]
        diag=reader134.inspect134(part,catalog,x['game'],boundary.inspect)
        diag['line']=r['line']
        r['diagnostic']=diag
    return out


def check_tracking(d,idx,sizes,start,end,active):
    need(isinstance(d,dict) and set(d)=={'round','start','pumps','items','births','components'}
         and all(type(x) is int for x in d.values()) and d['round']==idx and d['start']==start
         and d['pumps']==end-start>0 and d['components']==sizes['components']
         and 0<=d['births']<=d['items']<=sizes['map'] and 0<active<=d['items']-d['births'],
         'item watch coverage')
    return d['items']


def check_callbacks(d,idx,sizes,pending,instances,bindings=()):
    engine,=[m for m in instances if m['live'] and 'Barotrauma.GameMain' in m['active']]
    need(set(d)=={'round','before','pending','pass','owners','stopped','after','refusal'}
         and d['round']==idx and d['before']==sizes['coroutines'] and not d['refusal']
         and d['pass']==d['after']==0 and d['pending']==pending==d['stopped']==len(d['owners'])
         and 0<=pending<=d['before'],'coroutine boundary')
    # MethodDef tokens are scoped to this exact native module. Old component
    # receipts keep their original shape. Extra roles require a pre-unload link.
    roles={100685716:'objective',100682626:'character',100666963:'controller',
           100684483:'item',100684488:'item',100684498:'signal',100690947:'pick',
           100690497:'state',100690508:'state',100690832:'state',100690875:'state',
           100686146:'husk'}
    native=engine['mvid']=='367c218b-7f67-4b55-b3bb-d522f824b6d7'
    links={}
    controllers={}
    managers={}
    need(type(bindings) is list or bindings==(),'registration ledger')
    for b in bindings:
        k=b['kind']
        obj=k in ('objective','objectiveDone')
        component=k in ('pick','state')
        fields={'handle','kind','character','controller','manager','item','module','method'}
        if component:
            fields.add('component')
            need(type(b.get('component')) is int and 0<=b['component']<sizes['components'],'iterator component')
        if k=='husk':
            fields.update(('phase','transformed'))
            phase,other=b.get('phase'),b.get('transformed')
            need(type(phase) is int and 0<=phase<=5 and type(other) is int and
                 (0<=other<sizes['characters'] and other!=b['character'] if phase>=4 else other==-1),
                 'husk iterator phase or actor')
        need(native and set(b)==fields
             and b['module']==engine['mvid'] and type(b['method']) is int
             and b['method'] in roles and roles[b['method']]==('objective' if obj else k)
             and type(b['handle']) is int and 0<=b['handle']<d['before'] and b['handle'] not in links,
             'callback registration')
        links[b['handle']]=b
        for field,group,present in [('character','characters',k not in ('item','signal','state')),
                                    ('item','map',component or k in ('item','signal')),
                                    ('controller','ai',obj or k=='controller'),
                                    ('manager','managers',obj)]:
            n=b[field]
            need(type(n) is int and (0<=n<sizes[group] if present else n==-1),'callback owner slot')
        if b['controller']>=0:
            need(controllers.setdefault(b['controller'],b['character'])==b['character'],'controller owner')
        if obj:
            need(managers.setdefault(b['manager'],b['controller'])==b['controller'],'objective manager')
    seen=set()
    owners={}
    for row in d['owners']:
        fields={'handle','component','item','module','method'}
        need(row['module']==engine['mvid'] and all(type(row[k]) is int for k in fields-{'module'})
             and 0x06000000<row['method']<0x07000000 and 0<=row['handle']<sizes['coroutines']
             and row['handle'] not in seen,'coroutine identity')
        slot=row['handle']
        seen.add(slot)
        if slot in links:
            b=links[slot]
            need(set(row)==fields|{'binding'} and row['binding']==b
                 and all(type(row['binding'][k]) is type(v) for k,v in b.items())
                 and row['component']==b.get('component',-1)
                 and b['method']==row['method'] and b['item']==row['item'],'changed callback binding')
            if 'component' in b:
                need(owners.setdefault(b['component'],b['item'])==b['item'],'iterator item owner')
        else:
            need(set(row)==fields and not (native and row['method'] in roles)
                 and 0<=row['component']<sizes['components'] and 0<=row['item']<sizes['map']
                 and owners.setdefault(row['component'],row['item'])==row['item'],'coroutine component')
