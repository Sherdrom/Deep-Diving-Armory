"""R107 archive verifier. No host, network, process access, filesystem changes or model actions."""
import sys, json, hashlib
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_n8_channels import evaluate,guard
from harness import n8_intake as intake
from harness.experience import key,encode
from patrol import n8_controller as core,n8_listeners as listeners

def check(b,c):
    if not b:raise ValueError(c)

def digest(file):return hashlib.sha256(file.read_bytes()).hexdigest()


def per_seat(raw,report):
    sets={}
    for a in ('h0','h1'):
        ranks=[x for x in report['index'] if x['seat']==a]
        ends=[r['data'] for r in raw if r['channel']=='actions' and r['data']['actor']==a]
        inputs=[r['data'] for r in raw if r['channel']=='route_inputs' and
                intake.route_events.unpack(r['data'])[0]['seat']==a]
        sent=[r for r in ranks if r['issued'] is not None]
        valid=[r for r in ranks if r['valid']]
        sets[a]=dict(calls=len(inputs),empty=len(inputs)-len(ranks),nonempty=len(ranks),
             legal=sum(x['option_count'] for x in ranks),ranked_sent=len(sent),confirmed=len(sent),
             delivered=sum(bool(x['delivered']) for x in ranks),valid=len(valid),
             restored=sum(x['legal'] is None for x in ends),closed=len(ends),
             unsent=sum(x['issued'] is None for x in ends),requests=sum(x['requests'] for x in ends),
             outcomes=dict(Counter(x['outcome'] for x in ends)),
             first=next(({k:x[k] for k in ('call','seq','frame','option_count','route','rank','issued','end','status')}
                        for x in valid),None))
    check(sum(v['valid'] for v in sets.values())==report.get('local_filter',report['valid_with_endpoint']),'seat totals')
    if 'local_filter' in report:
        for seat in sets.values():
            seat['local_filter']=seat.pop('valid')
            seat['first_prefix']=seat.pop('first')
    return sets


def loading_review(root,plan,steps,health,bound):
    """Pair admissions with successive probes. No fabricated healthy sample on a timeout."""
    from patrol import n8_ready as ready
    read=lambda f:intake.load(root/f)
    result=[]
    checks=read('loading-tests.json')
    cases=checks['cases']
    check(checks['synthetic'] and not checks['authority'] and len(cases)==19 and
          90<cases['recover']['end']<180 and cases['recover']['entered'] and
          cases['deadline']['end']==180 and cases['deadline']['reason']=='loading deadline'
          and cases['post']['reason']==cases['already']['reason']=='lost health'
          and all(x['dispatch']==x['reaped']==1 for x in cases.values()),'synthetic load boundary')
    check(plan['limits']['loading']==180 and plan['limits']['dispatchReserve']==345,'load plan')
    sends=[i for i,x in enumerate(steps) if x['event']=='send' and x['op']=='game_status']
    for i,h in enumerate(health):
        check(h['episode']==steps[sends[i]]['episode'],'health order')
        if not h['startup'] and not h.get('loadQuery') and 'error' not in h:
            check(h['online'] and h['clients']==0,'unhealthy outside load')
    for job in plan['jobs']:
        ep=job['episode']
        tag=key(job)
        events=[(i,x) for i,x in enumerate(steps) if x.get('episode')==ep]
        if not events:continue
        calls=[(i,x) for i,x in events if x['event']=='send']
        check(events[0][1]['event']=='dispatch' and events[0][1]['job']==tag,'dispatch key')
        if not calls:
            check((root/'stopped.json').exists(),'silent dispatch')
            continue
        check(calls[0][1]['op']=='start_sub_test' and sum(x['op']=='start_sub_test' for _,x in calls)==1,
              'duplicate dispatch')
        admitted=[i for i,x in events if x['event']=='admitted']
        confirmed=[i for i,x in events if x['event']=='entered']
        check(len(confirmed)<=len(admitted)<=1,'phase order')
        record=dict(episode=ep,admitted=False,entered=False,queries=0,timeouts=0,
                    recovered=False,seconds=None,firstHealthy=None)
        result.append(record)
        if not admitted:
            check(len(calls)==1 and (root/'stopped.json').exists(),'action without receipt')
            continue
        ack=read(ep+'/admission.json')
        check(read(ep+'/dispatch.json')==dict(job=job,pid=bound['pid'],args=job['start'])
            and ack['accepted'] and ack['owner']==bound and ack['episode']==ep and ack['job']==tag
            and type(ack['rpc']) is int and ack['rpc']>0 and ack['acceptedAt']>=0
            and steps[admitted[0]]['binding']==tag and steps[admitted[0]]['inRound'] is ack['response']['inRound'],
            'start acknowledgement')
        ready.check_ack(ack['response'])
        check(ack['response']['fields']==sorted(('submarine','startRequested','file_path','mode','level_seed','inRound')),
              'response keys')
        seen=ack['response']['inRound']
        record.update(admitted=True,inRoundAtAck=seen)
        last=ack['acceptedAt']
        active=None
        for i,h in enumerate(health):
            if h['episode']!=ep or not h.get('loadQuery'):continue
            step=sends[i]
            check(admitted[0]<step and (not confirmed or step<confirmed[0]) and active is None
                  and h['loadAt']==ack['acceptedAt'] and h['job']==tag and h['allowTimeout'] is (not seen)
                  and h['loadQuery']==record['queries']+1 and h['begin']>=last and
                  h['isolation']==digest(root/'server.sb'),'load evidence')
            record['queries']+=1
            last=h['end']
            record['seconds']=last-ack['acceptedAt']
            if 'error' in h:
                check(not confirmed and (root/'stopped.json').exists(),'recovered from invalid health')
                continue
            check(h['owner']==bound and h['rechecked'] and 0<=record['seconds']<=180,'load limit or ownership')
            if not h['online']:
                check(not seen and h['category']==h['reason']=='update-timeout' and h['clients'] is None and
                      not h['healthFields'] and h['pids']==[bound['pid']] and h['running'],'unobserved client count')
                record['timeouts']+=1
            else:
                check(h['pid']==bound['pid'] and h['alive'] and h['clients']==0 and (not seen or h['inRound']),
                      'load health')
                if h['inRound']:
                    active=step
                    record['firstHealthy']=i+1
        if confirmed:
            check(active is not None and active<confirmed[0] and steps[confirmed[0]]['binding']==tag,'unproven entry')
            record.update(entered=True,recovered=record['timeouts']>0)
        else:
            check((root/'stopped.json').exists(),'unreported failure')
        for i,c in calls[1:]:
            if c['op']!='game_status':
                check(confirmed and i>confirmed[0],'business before entry')
    return result


def verify(root):
    get=lambda name:intake.load(root/(name+'.json'))
    has=lambda name:(root/(name+'.json')).is_file()
    rows=lambda name:intake.lines(root/(name+'.jsonl')) if (root/(name+'.jsonl')).exists() else []
    design=get('design')
    plan=get('plan')
    seal=digest(root/'design.json')
    check(all(digest(root/n)==h for n,h in design['materials'].items()),'design')
    base=root/'research/guard-learning/duties'
    check(all(digest(base/f)==s for f,s in design['code'].items()),'code')
    check(plan['round']==107 and plan['source']=='native-development' and not plan['trainable']
          and [j['seed'] for j in plan['jobs']]==[27255,27262] and plan['build']==get('sources')['observation']['dll']
          and plan['build']==get('pinned')['LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll']
          and all(get('pinned')[j['start']['sub_path']]==j['sub'] for j in plan['jobs']),'plan')
    check(get('regression')['result']=='OFFLINE_ONLY' and get('edge-tests')['early_reap'],'tests')
    check(get('lock')==dict(seal=seal,plan=key(plan)),'lock')
    r=get('observations') if has('observations') else {}
    gate=evaluate(get('probe'),r) if r else None
    if r:check(gate==get('decision') and set(gate['checks'])==core.ISOLATION,'isolation record')
    ok=bool(gate and gate['passed'])
    def endpoints(stage,server,image,host,group,peer=None):
        ident=lambda pid,f:dict(pid=pid,path=f,session=group,group=group)
        views=listeners.audit(root,stage,dict(server=ident(server,image),host=ident(host,plan['host']),peer=peer))
        return all(x['ok'] for x in views.values())
    if ok:
        for stage in ('bound','control'):
            check(endpoints(stage,r['child'],str(Path(plan['server']).with_name('dotnet')),r['parent'],r['parent'],
                  r['proof']['connection'].split()[0] if stage=='control' else None),'socket ownership')
    steps=rows('steps')
    health=rows('health')
    names=[x['event'] for x in steps]
    launches=int(has('launch'))
    dispatched=[x['episode'] for x in steps if x['event']=='send' and x['op']=='start_sub_test']
    check(not has('host-intent') or ok,'no host before gate')
    check(not launches or (has('stdio') and get('launch')==dict(plan=key(plan),target='server',host=get('stdio')['pid'])
          and names.count('launch-intent')==1),'launch binding')
    check(len(dispatched)<=2 and dispatched==[j['episode'] for j in plan['jobs'][:len(dispatched)]],'order')
    if dispatched:check(launches and 'empty' in names,'premature dispatch')
    accepted=[x for x in steps if x['event']=='accepted']
    if len(dispatched)>1:
        check(accepted and steps.index(accepted[0])<[i for i,x in enumerate(steps) if x['event']=='dispatch'][1],'second dispatch')
    metadata={}
    if plan['round']==107:
        from patrol import n8_ready as ready
        from collections import Counter
        tests=get('ready-tests')
        check(tests['synthetic'] and len(tests['flows'])==14 and tests['settings_rejected']==6,'readiness regression')
        check((plan['limits']['ready'],plan['limits']['queries'])==(120,60),'bounds')
        if launches:
            config=get('config-prepare')
            check(config==get('config-launch')==dict(policy=dict(ready.POLICY,unique=True,strong=True),
                  template=design['settings'],root=str(Path(plan['server']).parent),filename='serversettings.xml',
                  only_copy=True,server_arguments={'wait_ready_seconds':0},target='server'),'configuration')
        if health:
            bound=get('bound-server')
            check(bound==dict(group=get('driver-pid')['pid'],pid=bound['pid'],path=plan['server'],
                  host=get('stdio')['pid']) and get('listener-seen')['owner']==bound,'status binding')
        calls=[v for v in steps if v['event']=='send' and v['op']=='game_status']
        check(len(health)<=len(calls) and (len(health)==len(calls) or has('stopped')),'response count')
        startup=[x for x in health if x['startup']]
        check(len(startup)<=60 and startup==health[:len(startup)],'startup bounds')
        online=False
        prev=0
        for n,row in enumerate(health):
            check(0<=prev<=row['begin']<=row['end'] and row['episode']==calls[n]['episode'],'sequence')
            prev=row['end']
            if row['startup']:check(row['index']==n+1 and row['begin']<120,'attempt')
            if 'error' in row:
                check(has('stopped') and n+1==len(health),'silent recovery')
                continue
            check(row['owner']==bound and row['rechecked'] and
                  ready.classify(row,bound['pid'],row['startup'],online,
                      plan['round']==107 and row.get('allowTimeout') is True)==row['category'],'classification')
            if row['startup']:check(row['end']<=120 or has('stopped'),'time bound')
            online |= row['online']
        proof=rows('startup-tcp')
        check(len(proof)==len(startup) or has('stopped'),'poll listener records')
        for i,w in enumerate(proof,1):
            check(w['query']==i,'query ordinal')
            exp=w['expected']
            for side,binpath in [('server',plan['server']),('host',plan['host'])]:
                check(exp[side]==dict(pid=bound['pid' if side=='server' else 'host'],path=binpath,
                     group=bound['group'],session=bound['group']),'poll owner')
            check(listeners.decide('tcp',exp,w['raw'],[exp['server'],exp['host']])==w['result'] and
                  (w['result']['ok'] or has('stopped')),'poll TCP')
        if 'empty' in names:
            check(startup and startup[-1]['category']=='lobby' and
                  all(row['category'] in ready.WAIT for row in startup[:-1]) and len(proof)==len(startup)
                  and all(v['result']['ok'] for v in proof),'initial readiness')
        metadata=dict(configVerified=bool(launches),startupQueries=len(startup),
                 startupCategories=dict(Counter(v['category'] for v in startup)),
                 initialLobby='empty' in names,stopRPC=get('stop-rpc') if has('stop-rpc') else None,
                 firstFault=get('business-failure') if has('business-failure') else None,
                 shutdownFault=get('shutdown-failure') if has('shutdown-failure') else None)
    if plan['round']==107:
        metadata['load']=loading_review(root,plan,steps,health,get('bound-server') if health else None)
    environment=False
    if 'empty' in names:
        pid=get('bound-server')['pid']
        group=get('driver-pid')['pid']
        host=get('stdio')['pid']
        check(get('bound-server')==dict(host=host,group=group,path=plan['server'],pid=pid)
              and endpoints('native',pid,plan['server'],host,group),'listener')
        for n,x in enumerate(v for v in steps if v['event']=='plugins'):
            mods=get('mods-'+str(n))
            listeners.verify_mods(mods)
            check(mods['expected']==plan['packages'] and key(mods)==x['digest'],'loaded plugins')
        checked=health if not metadata else health[len(startup)-1:]
        check(checked and checked[0]['inRound'] is False,'lobby')
        environment=all((h.get('clients')==0 and h['online'] is True and h['pid']==pid and h['pids']==[pid]
                        and type(h['inRound'])==bool) or (plan['round']==107 and h.get('loadQuery')
                        and h.get('category')=='update-timeout' and h.get('allowTimeout') and 'error' not in h)
                        for h in checked)
        if plan['round']==107:
            metadata['unobservedClientSamples']=sum(h.get('clients') is None for h in checked)
    if plan['round']==107:
        from harness import raid_audit
        suite=get('raid-tests')
        check(suite['synthetic'] and not suite['authority'] and len(suite['blocked'])>=19
              and [u['diagnostic'] for u in suite['flows']['short']]==[True,False]
              and [u['ticks'] for u in suite['flows']['ok']]==[600,5400],'raid regression')
        check(plan['judge']=={'complete':intake.JUDGE,'diagnostic':raid_audit.DIAG,'wire':'DDARAID-slice/1'},'dialects')
        for k,v in get('raid-sources').items():check(get('assembly')['tables']['sources'][k]==v,'issuer')
        metadata['wire']=[]
        for ep in dispatched:
            evidence=rows(ep+'/slices')
            commands=[x for x in rows('commands') if x['episode']==ep and x['kind']==['ddaai','raidstate']]
            check(len(evidence)<=len(commands) and (has('stopped') or len(commands)==len(evidence)),'command count')
            for m,f in zip(commands,evidence):
                check(m['binding']==f['command'] and m['tick']==f['tick'] and f['pid']==pid and
                      f['episode']==ep and f['source']=='native-development','command key')
            reject=get(ep+'/wire-rejection') if has(ep+'/wire-rejection') else None
            if reject:check(has('stopped') and reject['digest']==key(evidence[-1]),'wire failure')
            metadata['wire'].append(dict(episode=ep,responses=len(evidence),requests=len(commands),rejection=reject,
                    play=sum(f['phase']=='play' for f in evidence),polls=len(rows(ep+'/polls'))))
    episodes=[]
    for n,a in enumerate(accepted):
        j=plan['jobs'][n]
        ep=j['episode']
        f=root/ep
        check(a['episode']==ep and endpoints('clear-'+str(j['seed']),pid,plan['server'],host,group),'post-game owner')
        check(get(ep+'/dispatch')==dict(job=j,pid=pid,args=j['start']),'dispatch')
        diag=plan['round']==107 and has(ep+'/diagnostic-terminal')
        extra={}
        if plan['round']==107:
            proof=raid_audit.inspect(f,j,pid)
            events,report=proof['events'],proof['report']
            check(proof['certificate']==get(ep+'/certificate') and diag==proof['certificate']['diagnostic'],'independent adjudication')
            if diag:extra=dict(slices=rows(ep+'/slices'),certificate=proof['certificate'])
        else:events,report=intake.review(f,j,pid)
        check(events==rows(ep+'/personal') and report==get(ep+'/audit'),'independent stream')
        packet=dict(actors=get(ep+'/actors'),registration=get(ep+'/registration'),job=key(j),polls=rows(ep+'/polls'),
                    referee=get(ep+('/diagnostic-terminal' if diag else '/referee')),runtime=rows(ep+'/runtime'),**extra,
                    sidecars={k:key(rows(ep+'/'+k)) for k in intake.CHANNELS})
        status=core.review(plan,j,pid,packet)
        check(key(status)==a['digest'] and [key(p) for p in packet['polls']]==[x['digest'] for x in steps
              if x['event']=='sample' and x['episode']==ep],'controller evidence')
        check([x['id'] for x in get(ep+'/roles')]==packet['registration']['hunters'] and
              any(x.get('digest')==key(get(ep+'/roles')) for x in steps if x['event']=='duties' and x['episode']==ep),'duty')
        result=dict(episode=ep,polls=len(packet['polls']),counts=dict(report['counts']),seats=per_seat(packet['runtime'],report))
        if diag:
            result['diagnostic']=report['at90']
            result['counts']['local_filter']=result['counts'].pop('valid',0)
        else:result['at90']=report['at90']
        episodes.append(result)
    c=get('cleanup')
    clean=all(c[k] is True for k in ('independent','secret','unchanged','dependency','private_removed','game')) and all(
            c['ports'].values()) and all(c['gone'].values()) and c['wall_seconds']<=900
    fault=[get(n) for n in ('stopped','fault') if has(n)]
    complete=environment and clean and not fault and len(episodes)==len(dispatched)==2 and names[-1]=='closed'
    if metadata:
        check(not launches or (has('stop-rpc') or has('stopped')),'shutdown evidence')
        check(not complete or (metadata['stopRPC']==dict(returned=True,confirmed=True)
              and not metadata['firstFault'] and not metadata['shutdownFault'] and len(health)==len(calls)),
              'failure in complete window')
    if complete:
        check(get('return')['code']==0 and [key(v) for v in get('completed')]==[x['digest'] for x in accepted],'complete')
    full=[x for x in episodes if 'at90' in x]
    valid=sum(x['counts'].get('valid',0) for x in full) if full else None
    if plan['round']==107:
        metadata.update(completeJudges=len(full),diagnosticOnly=len(episodes)-len(full),
                        firstEligible=bool(complete and valid))
    return dict(**metadata,scope='N8-development/'+str(plan['round']),seal=seal,authority=False,trainable=False,
        status=('ACCEPTED' if valid else 'NO_VALID_DECISION' if full else 'DIAGNOSTIC_ONLY') if complete else ('STOP' if launches else 'BLOCKED'),
        checks=sum(gate['checks'].values()) if gate else None,probe=r.get('request_count'),host=int(has('stdio')),
        launches=launches,dispatches=len(dispatched),environment=environment,health=len(health),episodes=episodes,
        usable=valid if clean else None,cleanup=clean,fault=fault)


if __name__=='__main__':
    check(__debug__ and sys.flags.isolated and sys.dont_write_bytecode,'isolated interpreter')
    sys.addaudithook(guard)
    p=Path(sys.argv[2]).resolve()
    check(sys.argv[1] in ('review','verify'),'read only')
    if sys.argv[1]=='verify':
        manifest={line.split('  ',1)[1]:line[:64] for line in (p/'SHA256SUMS').read_text().splitlines()}
        check(manifest=={str(f.relative_to(p)):digest(f) for f in p.rglob('*') if f.is_file() and f!=p/'SHA256SUMS'},'archive')
    receipt=verify(p)
    if sys.argv[1]=='verify':check(receipt==intake.load(p/'receipt.json'),'signed receipt')
    sys.stdout.buffer.write(encode(receipt))
