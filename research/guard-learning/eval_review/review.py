"""Read externally reviewed ZIPs as data. Emit a projection or its paired audit on stdout."""
import argparse
from collections import Counter
from fractions import Fraction
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import streams
import trusted
from trusted import sc, spec, equal, key, encode, need, sha, unpack, one

CHANNELS = 'starts route_inputs ranks actions switches closure senses positions'.split()
TABLES = ('session world level started entities items characters subs bodies ways events unique buffered '
          'coroutines peer clients respawn traitor guards guardSession subscribed actors life rosterRefs lights '
          'smoke pickBodies distances mains patrolRecord previous errors').split()


def lines(data):
    need(data.endswith(b'\n'),'truncated journal')
    return [unpack(line) for line in data.splitlines()]


def clean(d):
    t = d['table']
    need(d['counts']==dict.fromkeys(TABLES,0) and
         set(t)==set('n handles bindings counters labels'.split()) and
         [len(t[k]) for k in 'n handles bindings counters labels'.split()]==[3,4,3,9,5] and
         all(not any(v) for v in t.values()),'active after clear')


def barrier(ev, after, d, gate, i, last):
    need([e['kind'] for e in ev[-5:]]==['clear_check','clear','retention_start','retention','round_end']
         and not d['retained'] and d['guard']['fault']=='' and d['guard']['liveCount']==0,
         'unsigned cleanup')
    for kind in ('isolated','clear_check'):
        clean(one(ev,kind))
    retained = one(ev,'retention')
    empty = [False]*(6*(i+1))
    need(retained['index']==i and not retained['subscribers'] and
         one(ev,'clear')['old']==retained['alive']==retained['after']==empty,'retained entity')
    cohorts = one(ev,'cohorts')['rows']
    equal(cohorts,d['cohorts'],'cohort binding')
    need(len(cohorts)==11*(i+1) and not any(x['alive'] for x in cohorts),'residual cohort')
    phase = 'final' if last else 'between'
    need([x['kind'] for x in after]==['ack',phase+'_check',phase] and
         all((x['game'],x['tick'],x['worlds'])==(d['job'],ev[-1]['tick'],ev[-1]['worlds']) for x in after)
         and after[0]['data']['index']==i and after[0]['data']['offer']==sha(gate)==d['offer']
         and after[2]['data']['old']==empty,'prefix acknowledgement')
    clean(after[1]['data'])


def lane(files, item, batch, label, member, resources):
    v,e,engine,r = batch
    base = 'run/output/'+label+'/'
    def read(name):
        return unpack(files[base+name+'.json'])
    result, z, w, manifest, finish = map(read, ('result','freeze','observed','manifest','finish'))
    pid = sc.number(r['engine']['workers'][spec.LANES.index(label)],1,2**31-1)
    need(member['status']==result['status']=='PASS' and member['claims']==key(result) and
         w['pid']==w['waitPid']==pid==member['pid']==result['pid']==manifest['pid'] and
         w['gone'] is result['deleted'] is finish['deleted'] is True and finish['pid']==pid and
         finish['absent']['code']==1 and finish['base']==z['base'] and finish['trust']==z['base']['trust'] and
         manifest['birth']==w['birth'] and manifest['nonce']==w['nonce'] and manifest['parent']==w['owner'] and
         result['authorized'] is False and result['updates']==result['exit']==w['exit']==0 and
         not w['fault'] and not w.get('storageFault') and w['after']['code']==1,'worker exit / ownership')
    exe = v['root']+'/unit-'+label+'/game/Probe'
    need(z['name']==label and z['engineStarts']==1 and z['exe']==exe and z['engine']==key(engine)
         and z['entry']==engine['Probe.dll'] and all(manifest[k]==z[k] for k in ('entry','plan','exe','image'))
         and z['image']==sha(exe.encode()) and read('engine')==engine,'engine identity')
    proc = key(dict(request=item['request'],lane=label,freeze=key(z),pid=pid,birth=w['birth'],nonce=w['nonce']))
    role = e['lanes'][label]
    pub = role['published']
    model = unpack(read('packet0')['weights']) if pub else None
    policy = sc.candidate('follow' if role['role']=='F' else role['role'],
                          pub['model']+':'+pub['state'] if pub else None)
    expected = spec.project(e,engine,Path(v['root']).parent.name.split('.')[-1],label,model)
    for name,obj in expected.items():
        equal(read(name),obj,'deployment '+name)
    need({k for k in files if k.startswith(base+'packet')}==
         {base+k+'.json' for k in expected if k.startswith('packet')},'packet set')
    table = dict(freeze=key(z),keys=[x['episode'] for x in expected['jobs']],
                 **{k:key(expected[k]) for k in ('jobs','plan','permit')})
    equal(v['table'][label],table,'release table')
    equal({k:z[k] for k in ('keys','plan','jobs','permit')},
          {k:h for k,h in table.items() if k!='freeze'},'worker freeze')
    need(len(result['decisions'])==member['jobs']==v['cap'],'decision count')
    capture = {k[len(base+'capture/'):]:b for k,b in files.items() if k.startswith(base+'capture/')}
    need({k for k in capture if k.endswith('.registration')}=={g+'.registration' for g in z['keys']},
         'registration set')
    equal({k:sha(b) for k,b in capture.items()},r['raw'][label],'raw bytes')
    eb,rb = [capture[k+'.jsonl'] for k in ('events','runtime')]
    ev, raw = lines(eb), lines(rb)
    for k in CHANNELS:
        group = [x['data'] for x in raw if x['channel']==k]
        name = k+'.jsonl'
        equal(lines(capture[name]) if name in capture else [], group, 'sidecar '+k)
    kinds = [x['kind'] for x in ev]
    p = kinds.index('binding')
    pre = ev[:p]
    boot,ready,content = [one(pre,k) for k in ('boot','ready','content')]
    need(kinds[0]=='boot' and kinds[p-1]=='ready' and kinds.count('boot')==1 and 'fault' not in kinds
         and kinds.count('binding')==kinds.count('ack')==kinds.count('round_end')==v['cap']
         and all(x['game']=='' and x['worlds']==x['tick']==0 for x in pre)
         and all(x['pid']==pid for x in ev) and boot.get('fixture',False) is False and
         boot['exe']==exe and boot['entry']==z['entry'] and boot['sha']==engine['DedicatedServer.dll']
         and not any(ready[k] for k in ('started','peer','steam','clients','errors'))
         and not content['errors'] and any(x['path']==str(Path(exe).parent/trusted.DDA)
              and x['sha']==engine[trusted.DDA] for x in content['mods']), 'boot or DDA')
    need(all(a['worlds']<=b['worlds'] and a['wall']<=b['wall'] and a['mono']<=b['mono']
             for a,b in zip(ev,ev[1:])), 'process clock')
    eb,rb = eb.splitlines(keepends=True),rb.splitlines(keepends=True)
    weights = files[base+'source/route-v6.json']
    need(sha(weights)==resources['DDA.HunterPatrolWeights'],'route resource')
    q = 0
    games = []
    for i,d in enumerate(result['decisions']):
        rec = r['records'][label][i]
        j,job = expected['plan']['jobs'][i],expected['jobs'][i]
        g = j['episode']
        end = kinds.index('round_end',p)+1
        stop = next(n for n in range(q,len(raw)) if raw[n]['channel']=='positions')+1
        part = ev[p:end]
        need(kinds[p]=='binding' and part[0]['tick']==0 and part[0]['worlds']==ev[p-1]['worlds'] and
             all(x['game']==g for x in part) and all(x['tick']<=y['tick'] for x,y in zip(part,part[1:]))
             and rec['episode']==g==d['job'] and rec['pid']==pid and d['index']==i and
             rec['policy']==j['source'] and rec['scenario']==j['scenario'] and
             d['firstEndpoint']==part[-1]['tick']==rec['verdict']['ticks'],'round binding')
        equal(rec['offset'],dict(events=p,runtime=q),'stream offsets')
        equal(d,read('decision'+str(i)),'sealed decision')
        equal(d['evaluation'],rec,'worker receipt')
        equal(d['stats'],rec['stats'],'worker counts')
        equal(one(part,'binding'),dict(index=i,episode=g,job=key(j),deployment=key(job),
              permit=z['permit'],plan=z['plan'],baseline=sha(weights),cursor=0,source=j['source'],
              packet=j['packet'],authorized=False),'game binding')
        equal(unpack(capture[g+'.registration']),dict(game=g,opening=j['opening'],geometry=j['geometry']),
              'registration')
        gate = files[base+f'gate{i}.ready']
        equal(unpack(gate),dict(index=i,episode=g,pid=pid,nonce=w['nonce'],
              events=sha(b''.join(eb[:end])),runtime=sha(b''.join(rb[:stop]))),'barrier hashes')
        barrier(part,ev[end:end+3],d,gate,i,i+1==v['cap'])
        actual = streams.project(part,raw[q:stop],j,job,expected.get(f'packet{i}'),unpack(weights),resources,rec,pid)
        equal(one(part,'round_end'),dict(index=i,episode=g,requests=rec['stats']['new'],
              cursor=rec['stats']['draws'],updates=0,authorized=False),'round end')
        raw_hash = key(dict(events=sha(b''.join(eb[p:end])),runtime=sha(b''.join(rb[q:stop]))))
        opening = {k:job[k] for k in ('seed','sub','fixture')}
        counts = rec['stats']
        signed = dict(sha=key(rec), game=g, set=r['collection'],raw=raw_hash,pid=pid,
                      technicalPass=True,clean=True,training=False,opening=key(opening),policy=policy,
                      nonempty=None if actual['tickets'] is None else len(actual['tickets']),
                      valid=None if role['role']=='F' else counts['valid'])
        games.append(dict(game=g,seed=job['seed'],pid=pid,repeat=item['repeat'],process=proc,
                          arm='A' if label==item['childSlot'] else 'B',policy=policy,opening=opening,
                          build=engine[trusted.DDA],profile=key(job['profile']),receipt=signed,raw=raw_hash,**actual))
        p,q = end+3,stop
    need(p==len(ev)-1 and q==len(raw) and kinds[-1]=='done' and ev[-1]['game']==g and
         ev[-1]['worlds']==ev[-2]['worlds']==ev[-1]['data']['worlds'] and
         ev[-1]['data']['updates']==0 and ev[-1]['data']['authorized'] is False,'trailer')
    return games


def plan_groups(plan, items):
    sc.recheck(plan)
    need(plan['build']==trusted.BUILD and plan['profile']==trusted.PROFILE and
         plan['repeats'] in (1,2),'unreviewed plan')
    pool = sc.catalogue()
    groups = {}
    for seed in plan['seeds']:
        groups.setdefault(pool[seed][0],[]).append(seed)
    need(type(items) is list and len(items)==len(groups)*plan['repeats'],'incomplete package grid')
    for item in items:
        sc.fields(item,'repeat series childSlot archive sha256 receipt request approval')
        repeat = sc.number(item['repeat'],1,plan['repeats'])
        need(item['series']==plan['series'] and item['childSlot']==('a' if repeat==1 else 'b'),
             'series or repeat orientation')
        need(Path(item['archive']).is_absolute(),'absolute path required')
        for k in ('sha256','receipt','request','approval'):
            sc.check_hash(item[k])
    for k in ('archive','sha256','receipt','request','approval'):
        need(len({x[k] for x in items})==len(items),'reused '+k)
    return groups,pool


def independent(plan,results):
    """Count physical outcomes in logical orientation, independent of the score reducer."""
    scored = sc.score(plan,results)
    outcomes,transitions,deltas = {},Counter(),[]
    for g in results['games']:
        outcomes[g['seed'],g['repeat'],g['arm']] = int(g['at90']['win'])
    need(scored['status']=='COMPLETE' and len(outcomes)==len(results['games']),'incomplete pairs')
    for seed in plan['seeds']:
        diff = 0
        for r in range(1,plan['repeats']+1):
            a,b = (outcomes[seed,r,arm] for arm in 'AB')
            transitions[f'{b}->{a}']+=1
            diff += a-b
        deltas.append(Fraction(diff,plan['repeats']))
    need(all(scored['pairsBtoA'][k]==transitions[k] for k in scored['pairsBtoA']) and
         [x['delta'] for x in scored['primary']['groups']]==list(map(float,deltas)) and
         scored['primary']['delta']==float(sum(deltas)/len(deltas)), 'paired calculation')
    return scored


def review(plan,items,source):
    groups,pool = plan_groups(plan,items)
    resources = trusted.resources(source)
    runs,done,games,audit = set(),set(),[],[]
    for item in items:
        with Path(item['archive']).open('rb') as stream:
            files = trusted.bundle(stream,item['sha256'])
        v,e,engine,r,members = trusted.source(files,item)
        tag = r['collection']
        pair = tag,item['repeat']
        need(tag in groups and pair not in done and e['run'] not in runs,'duplicate or unknown set')
        equal(e['registry'],dict(schema='native-eval-openings/1',set=tag,
              openings=[x for orig,x,_ in pool.values() if orig==tag]),'compact registry content')
        equal(e['seeds'],groups[tag],'set seeds')
        done.add(pair)
        runs.add(e['run'])
        index = []
        for label,member in zip(spec.LANES,members):
            current = lane(files,item,(v,e,engine,r),label,member,resources)
            games.extend(current)
            for i,g in enumerate(current):
                row = r['records'][label][i]
                index.append(dict(slot=label,ordinal=i,arm=g['arm'],game=g['game'],seed=g['seed'],
                                  record=g['receipt']['sha'],raw=g['raw'],offset=row['offset'],
                                  endpoint=row['verdict']['line'],follow=row['follow'],
                                  deaths=[d['key'] for d in row['deaths']],
                                  counts={k:row['stats'][k] for k in ('new','draws','resumed','freshIssued','valid')}))
        audit.append(dict(set=tag,run=e['run'],games=index,**{k:v for k,v in item.items() if k!='archive'}))
    games.sort(key=lambda g:(g['repeat'],plan['seeds'].index(g['seed']),g['arm']))
    projection = dict(schema='n8-paired-evidence/1',plan=key(plan),source='reviewed-native-projection',games=games)
    return projection,dict(schema='eval-review/1',plan=key(plan),projection=key(projection),code=trusted.CODE,
                           buildInputs=trusted.SOURCE,packages=audit,score=independent(plan,projection))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('plan','plan-sha','list','list-sha'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--build-witness',type=Path,default=trusted.ARCHIVES/trusted.SOURCE_ZIP)
    parser.add_argument('--emit',choices=['projection','score','report'],default='report')
    a = parser.parse_args()
    plan = sc.read(a.plan,a.plan_sha)
    need(key(plan)==a.plan_sha,'noncanonical plan')
    projection,report = review(plan,sc.read(a.list,a.list_sha),a.build_witness)
    report['list']=a.list_sha
    sys.stdout.buffer.write(encode(dict(report=report,score=report['score'],projection=projection)[a.emit]))


if __name__=='__main__':
    try:
        main()
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,StopIteration,OSError,
            BadZipFile,OverflowError,ZeroDivisionError) as exc:
        sys.exit('REJECT '+type(exc).__name__+' '+str(exc)[:160])
