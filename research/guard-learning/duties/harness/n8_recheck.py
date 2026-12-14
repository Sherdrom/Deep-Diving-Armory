"""Read-only R96 evidence. No launch imports or operations."""
from pathlib import Path
import sys
from harness import n8_intake as a
from harness.experience import check,key,encode
from patrol.n8_receipt import sealed,sha


def review(folder):
    dispatch=a.load(folder/'dispatch.json')
    job=dispatch['job']
    check(job['episode'].startswith('n96-') and dispatch['args']==dict(
        mode='sandbox',level_seed='dda-duty-'+str(job['seed']),
        sub_path='LocalMods/Deep-Diving-Armory/sub/'+job['fixture']['layout']+'.sub'),'dispatch')
    tape,summary=a.review(folder,job,dispatch['pid'])
    # The earlier decoder uses 94 only on the opening envelope, never in a ticket.
    check(tape[0]['round']==94 and tape[0]['kind']=='open' and not tape[0]['trainable'],'source')
    tape[0]['round']=96
    raw=a.lines(folder/'runtime.jsonl')
    check(all(r['frame']<=summary['at90']['ticks'] for r in raw),'clock')
    for row in raw:
        if row['channel']=='route_inputs':
            _,packet=a.route_events.unpack(row['data'])
            check(all(len(r['values'])==6 for r in packet['rows']),'six columns')
    check(a.load(folder/'clock.json')==dict(episode=job['episode'],clock='60Hz',origin='release',
              samples=summary['poll_count'],ticks=summary['at90']['ticks']),'clock witness')
    return dict(events=tape,report=dict(summary,tape=key(tape)))


def verify(p):
    for line in (p/'SHA256SUMS').read_text().splitlines():
        h,n=line.split(maxsplit=1)
        check(sha(p/n)==h,'material '+n)
    for n,h in a.load(p/'readers.json').items():
        check(sha(Path(n))==h,'reader '+n)
    r=a.load(p/'receipt.json')
    check(r==receipt(p),'re-entry')
    return r


def receipt(p):
    seal=sealed(p)
    check(a.load(p/'locked.json')==dict(seal=seal),'one shot')
    plan=a.load(p/'plan.json')
    check([j['seed'] for j in plan['jobs']]==[27255,27262] and
          len({j['geometry'] for j in plan['jobs']})==2 and plan['target']=='server','schedule')
    cleanup=a.load(p/'cleanup.json')
    final=a.load(p/'shutdown-verified.json')
    clean=all(final.values()) and cleanup['closed'] and cleanup['seconds']<900 and cleanup['unchanged']
    launched=(p/'launch.json').is_file()
    lobby=(p/'lobby.json').is_file()
    loaded_ok=(p/'loaded.json').is_file()
    if launched:
        launch=a.load(p/'launch.json')
        check(launch['attempt']==1 and launch['target']=='server' and launch['ports']==plan['ports'],'launch')
    health=a.lines(p/'health.jsonl') if (p/'health.jsonl').exists() else []
    clients=bool(health) and all(v['clients']==0 for v in health)
    if loaded_ok:
        loaded=a.load(p/'loaded.json')
        ident=a.load(p/'identity.json')
        check(loaded['dll']==plan['build'] and ident['path']==launch['exe'] and
              ident['server']==a.load(p/'origin.json')['server'] and ident['pid']>0 and
              all(h['pid']==ident['pid'] for h in health),'PID and build')
    results=[]
    dispatches=sorted(p.glob('episode*/dispatch.json'))
    check(len(dispatches)<=2,'budget')
    for i,f in enumerate(dispatches):
        job=plan['jobs'][i]
        check(lobby and loaded_ok and len(results)==i and f.parent.name=='episode'+str(i+1)
              and a.load(f)['job']==job and a.load(f)['pid']==ident['pid'],'episode order')
        if (f.parent/'audit.json').is_file():
            doc=review(f.parent)
            check(doc['events']==a.lines(f.parent/'personal.jsonl') and doc['report']==a.load(f.parent/'audit.json')
                  and any(x['job']==job['episode'] and x['round'] for x in health),'receipt mismatch')
            stats=doc['report']
            results.append(dict(episode=job['episode'],audit=key(stats),counts=stats['counts'],at90=stats['at90'],
                                rows=stats['rows'],prefixes=stats['prefixes'],index=stats['index'][:1]))
    accepted=clean and clients and lobby and loaded_ok and launched and cleanup['worker_ok'] and len(results)==len(dispatches)==2
    usable=sum(v['counts']['valid'] for v in results) if accepted else 0
    return dict(seal=seal,status='accepted' if accepted else 'STOP',launches=int(launched),lobby=lobby,loaded=loaded_ok,
        dispatches=len(dispatches),audited=len(results),episodes=results,health_samples=len(health),
        zero_clients=clients if health else None,usable=usable,any_usable=usable>0,clean=clean,
        cleanup=key(cleanup),shutdown=key(final),training=False,league=69,excluded=1856)


if __name__=='__main__':
    a.guard(True)
    op,path=sys.argv[1:]
    check(op in ('review','verify'),'read-only command')
    sys.stdout.buffer.write(encode((review if op=='review' else verify)(Path(path))))
