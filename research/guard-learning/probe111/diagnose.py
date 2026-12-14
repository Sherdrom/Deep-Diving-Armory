"""Post-stop forensics only. Require the frozen rejection on the intact stream."""
from pathlib import Path
from types import FunctionType
from collections import Counter
import sys, json

class EvidencePath(type(Path())):
    # Only the two identical sandbox profiles in the distribution have HOME removed.
    # Reconstruct them in memory for the original hash and sandbox checks, never the logs.
    def read_bytes(self):
        data = super().read_bytes()
        if self in (ROOT/'sandbox.sb', ROOT/'27255/policy.sb'):
            return data.replace(b'$HOME/Library/', str(Path.home()).encode()+b'/Library/')
        return data

    def read_text(self, *args, **kwargs):
        if self in (ROOT/'sandbox.sb', ROOT/'27255/policy.sb'):
            return self.read_bytes().decode('utf-8')
        return super().read_text(*args, **kwargs)


ROOT = EvidencePath.cwd()
sys.path.insert(0, str(ROOT/'source'))
import audit111 as frozen
from proof import MODEL, STATE, ZERO, need, sha, read, lines, load, compare, replay

FREEZE = '40f4a9285ee5e2daa0f846a41a273776faf39c15ffc9170325d617a60bd8ac8a'


def rejection(p, d):
    need(sha(p/'freeze.json') == FREEZE, 'changed freeze')
    spec = read(p/'freeze.json')
    for name, digest in spec['files'].items():
        need(sha(p/name) == digest, name)
    stop, = lines(p/'STOP')
    need(stop['kind'] == 'stop' and stop['data']['type'] == 'CalledProcessError' and
         'audit111.py' in stop['data']['message'] and not (p/'receipt.json').exists() and
         not (d/'errors.jsonl').exists(), 'requires original STOP')
    fixtures = frozen.preflight(p)
    intent, w, finish = read(d/'intent.json'), read(d/'watch.json'), read(p/'finish.json')
    need(intent['freeze'] == FREEZE and intent['exe'] == spec['exe'] and
         intent['entry'] == spec['entry'] == read(p/'engine.json')['Probe.dll'] and
         intent['policy'] == spec['model'] == MODEL and spec['state'] == STATE and
         spec['seed'] == 27255 and spec['cursor'] == 160 and sha(d/'policy.sb') == spec['sandbox'], 'intent')
    frozen.watch(w, intent['exe'])
    cleanup = read(p/'cleanup.json')
    need(cleanup['pid']==w['pid'] and cleanup['later']['code']==1 and cleanup['later']['at']>finish['end']
         and cleanup['baseline']==spec['base'] and cleanup['absent']==cleanup['removed']+['match']
         and set(cleanup['removed'])=={'tree','wire','compile','bin','small',*read(p/'prior.json')['packs']}, 'post cleanup')
    need(w['pid'] == finish['pid'] and finish['absent']['code'] == 1 and finish['deleted'] and
         w['removedAt'] <= finish['end'] <= stop['data']['at'] <= w['began']+600 and
         finish['baseline'] == read(p/'source.json')['base'] == spec['base'], 'cleanup')
    need(lines(d/'guard.jsonl') == [dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
         dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))], 'guard')
    # This executes the unchanged frozen reader up to its original rejection, including
    # the PID journal and sandbox gates. Nothing in the evidence is filtered/reordered.
    try:
        replay(p,d,frozen.watch)
    except ValueError as exc:
        need(str(exc) == 'owned stream', 'different failure')
        tb = exc.__traceback__
        while tb.tb_next:
            if tb.tb_frame.f_code.co_name == 'game':
                need(tb.tb_lineno == 111, 'different rejection site')
                break
            tb = tb.tb_next
        else:
            raise ValueError('missing receipt.game')
    else:
        raise ValueError('frozen rejection missing')
    return w, fixtures, finish['end']-w['began'], stop['data']['at']-w['began']


def inspect_game(p, d, w, events, raw):
    import receipt as r
    from harness import n8_intake as native
    from harness.experience import key
    job, = read(p/'jobs.json')
    ref, = read(p/'reference.json')
    name, pid = job['episode'], w['pid']
    need([e['kind'] for e in events[:2]] == ['binding','boot'] and events[-1]['kind'] == 'done'
         and not r.take(events,'fault') and all(e['pid']==pid and e['game'] in ('',name) for e in events)
         and all(a['wall']<=b['wall'] for a,b in zip(events,events[1:])), 'stream diagnosis')
    boot, ready, content, loaded, stage, end, clear, done = [
        r.one(events,k) for k in 'boot ready content loaded stage endpoint clear done'.split()]
    manifest, source, intent = read(p/'engine.json'), read(p/'source.json'), read(d/'intent.json')
    base = Path(intent['exe']).parent
    need(boot['version']=='1.15.38.1' and boot['exe']==intent['exe'] and
         boot['engine']==str(base/'DedicatedServer.dll') and boot['sha']==manifest['DedicatedServer.dll']==
         '75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62' and
         boot['entry']==intent['entry'] and not any(ready[k] for k in ('clients','steam','peer','started','errors'))
         and not any(clear[k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split()), 'engine')
    need(not content['errors'] and content['packages']==['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory',
         'GunsmithFramework','Press-R-to-Reload','Vanilla_Components_Expanded'] and
         job['build']==source['dda']==read(p/'prior.json')['originalDda'] and
         source['dda'] in [m['sha'] for m in content['mods']] and
         all(m['sha']==manifest[str(Path(m['path']).relative_to(base))] for m in content['mods']) and
         any(h['data']['method']=='DDA.EnemyAI.GuardSystem.Update' for h in r.take(events,'hook')), 'modules')
    ids = stage['ids']
    need(loaded['level']==job['opening'] and loaded['sub']==job['fixture']['layout'] and
         loaded['round']==loaded['difficulty']==0 and min(loaded[k] for k in ('bodies','entities','ways'))>0
         and dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==ref['job'] and
         job['sub']==manifest[job['start']['sub_path']] and [int(x['id']) for x in stage['profile']]==ids
         and [{k:v for k,v in x.items() if k!='id'} for x in stage['profile']]==job['profile'], 'opening')
    commands = {e['data']['cmd']:' '.join(e['data']['answer']) for e in r.take(events,'command')}
    for h in ids[:2]:
        info = commands[str(h)].split('|')[0]+' '+commands[f'duty {h}']+' '
        need(all(s in info for s in [f'id={h} N8 ',' station=Hunter ',' route=6 ',' executor=registered ',' barrier=None ']), 'role')
    need('ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive'] and
         commands['stage actions '+name+' N']=='DDAACTIONS '+name and commands['stage actionend']=='DDAACTIONS ended', 'mode')
    for channel in native.CHANNELS:
        path = d/(channel+'.jsonl')
        need([x['data'] for x in raw if x['channel']==channel]==(lines(path) if path.exists() else []), channel)
    initial = raw[0]['data']
    delta = max(abs(a[i]-b[i]) for a,b in zip(initial['initial'],ref['initial']) for i in (1,2))
    need(initial['ids']==ids[:2] and [v[3] for v in initial['initial']]==job['rooms'] and delta<=2, 'spawn')
    reg = dict(version=native.SOURCE,source='native-development',pid=pid,game=name,opening=job['opening'],
               geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    native.bound(reg,job,pid)
    result, polls, motion = r.clock(events,ids,job,False)
    ticks = result['ticks']
    need(result['terminal'] and not result['missing'] and result['quality']=='complete','incomplete raw states')
    at90 = dict(ticks=ticks,win=result['win'],final=polls[-1]['states'])
    final = dict(registration=key(reg),source=native.JUDGE,
                 judge=dict(episode=name,hunters=ids[:2],entrant=ids[2],at90=at90))
    record = dict(final,pid=pid,profile=job['profile'],mode=job['mode'],build=job['build'],fixture=job['fixture'],
                  seed=job['seed'],verified=True,actors=ids[:2],episode=name,frames=ticks,polls=key(polls))
    need(native.judge(reg,job,record,polls)==final, 'independent at90')
    close, = [x['data'] for x in raw if x['channel']=='closure']
    need(close['end']==close['sampled']==ticks and not close['lost'] and not close['fallbacks'] and
         not done['dev'] and done['worlds']==w['worlds']==result['setup']+ticks and done['policy']==MODEL and
         end['decisions']==len(r.take(events,'choice')), 'closure')
    clocks = dict(ready=ready['elapsed'],load=end['load'],stage=w['staged'],advance=end['sim'],
                  speed=ticks/60/end['sim'],clear=clear['seconds'],process=w['elapsed'],
                  reclaim=w['removedAt']-w['reapedAt'])
    return reg, final, motion, dict(states=result,at90=at90,ids=ids,openingDelta=delta,clocks=clocks,
                                   pendingAtClear=clear['pending'],motion=len(motion),runtime=len(raw))


def inspect_actions(p, events, raw, reg, final, motion):
    import decisions as legacy
    import receipt as r
    models = load(p)
    routes = [(i,x) for i,x in enumerate(raw,1) if x['channel']=='route_inputs']
    neural = [(i,x) for i,x in enumerate(events,1) if x['kind']=='neural']
    need(len(routes)==len(neural)==r.one(events,'done')['cursor']-160, 'draw coverage')
    audit = []
    for i,((line,req),(ln,ans)) in enumerate(zip(routes,neural)):
        q = compare(req['data'],ans['data'],160+i,models)
        audit.append(dict(q,input=line,neural=ln,choice=ln+1,nIndex=events[ln]['data']['nIndex'],
                          legacy=ans['data']['legacy']))
    indices = iter(q['index'] for q in audit)
    decode = FunctionType(legacy.actions.__code__,dict(legacy.actions.__globals__,select=lambda _,rows:next(indices)))
    choices = decode(raw,events,motion,models[0],MODEL,reg,final)
    need(next(indices,None) is None,'unused selection')
    delivered = []
    for row in choices['rows']:
        if not (row['valid'] and row['successor'] and row['receivedAt']):
            continue
        j = row['receivedAt']
        ctx = json.loads(raw[j]['data']['wire'])['context']
        need(raw[j-1]['data']['previous']==raw[row['close']-1]['data'] and raw[j]['channel']=='route_inputs'
             and ctx['seat']==row['seat'] and ctx['seq']==row['seq']+1 and ctx['frame']>=row['end'], 'personal delivery')
        delivered.append(dict(seat=row['seat'],seq=row['seq'],before=j,nextInput=j+1))
    return dict(draws=audit,choices=choices,delivered=delivered,
                multi=Counter(q['seat'] for q in audit if q['count']>1),
                zeroDifferent=sum(q['different'] for q in audit),
                maxErrors={k:max(q['errors'][k] for q in audit) for k in ('probabilities','scores')},
                outcomes=Counter(row['outcome'] for row in choices['rows']))


def diagnose(p):
    d = p/'27255'
    w, fixtures, elapsed, stopped = rejection(p,d)
    events, raw = lines(d/'events.jsonl'), lines(d/'runtime.jsonl')
    reg, final, motion, world = inspect_game(p,d,w,events,raw)
    actions = inspect_actions(p,events,raw,reg,final,motion)
    return dict(status='STOP',accepted=False,trainingEligible=False,updates=0,freeze=FREEZE,
                rejection='probe109/receipt.py:111 owned stream',first=['binding','boot'],
                model=MODEL,state=STATE,zero=ZERO,fixtures=fixtures,elapsed=elapsed,stopAt=stopped,
                process=dict(pid=w['pid'],parent=w['owner'],birth=w['birth'],samples=len(w['samples']),
                             wait=w['waitPid'],exit=w['exit'],gone=w['gone'],deleted=w['deleted'],
                             maxRSSBytes=w['maxRSSBytes']),diagnosticOnly=dict(world=world,actions=actions))


if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'python3 -I -B')
    sys.addaudithook(frozen.guard)
    print(json.dumps(diagnose(ROOT),sort_keys=True,allow_nan=False))
