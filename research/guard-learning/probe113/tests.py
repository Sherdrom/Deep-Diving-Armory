"""One C# emitter process. The streams contain no engine or policy evaluations."""
from pathlib import Path
import sys,json,subprocess,copy,hashlib
from life import inspect,settle,need

RULE='n8-single-life/1'


def check(path):
    groups={}
    for row in map(json.loads,path.read_bytes().splitlines()):
        groups.setdefault(row['game'][5:],[]).append(row)
    good={'long':(5400,False,1),'reset':(90,True,0),'both':(60,False,2),
          'entrant':(60,True,1),'down':(90,True,0),'clock':(5400,False,0)}
    bad={'missing':'unproved disappearance','wrong':'unconfirmed death','revive':'revival or unobserved death',
         'reuse':'identity reuse','respawn':'revival or unobserved death','duplicate':'unconfirmed death',
         'late':'posthumous request'}
    need(set(groups)==set(good)|set(bad)|{'fallback'},'case count')
    results={}
    for k,(ticks,win,deaths) in good.items():
        ev=groups[k]
        name='test-'+k
        p=inspect(ev,name,1,[7,8,9],RULE)
        r=dict(p,pid=1,episode=name,actors=[7,8,9])
        reward=settle(r,ev,RULE)
        need(p['verdict']['ticks']==ticks and reward==(1 if win else -1) and len(p['deaths'])==deaths,'outcome')
        if k=='long':
            need([x['frame'] for x in p['requests']]==[3,42] and p['deaths'][0]['key']['tick']==9
                 and p['removals']==[0] and next(x['tick'] for x in ev if x['kind']=='life_removed')==1701,'continuation')
        if k=='down':need(ev[p['verdict']['samples'][1]-1]['data']['positions'][0]['state']['down'],'down')
        results[k]=dict(ticks=ticks,reward=reward,requests=p['requests'],deaths=p['deaths'],removed=p['removals'])
    for k,why in bad.items():
        last=groups[k][-1]
        need(last['kind']=='rejected' and last['reason']==why,'emitter guard '+k)
        results[k]=why
    need(groups['fallback'][0]['kind']=='strict','fallback')
    results['fallback']='strict'
    for k in ('foreign','later'):
        ev=copy.deepcopy(groups['both'])
        if k=='foreign':ev[4]['game']='other'
        else:next(x for x in ev if x['kind']=='life_end')['data']['key']['tick']+=1
        try:inspect(ev,'test-both',1,[7,8,9],RULE)
        except ValueError as e:results[k]=str(e)
        else:raise AssertionError(k)
    return results


if __name__=='__main__':
    from build import ROOT,compile_args,env,dotnet,sha
    t=Path(sys.argv[1])
    refs=sorted(Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0').glob('*.dll'))
    cmd=compile_args(refs,'exe',t/'Cases.dll',[ROOT/'Life.cs',ROOT/'Cases.cs'])
    subprocess.run(cmd,cwd=t,env=env(t),check=True)
    (t/'Cases.runtimeconfig.json').write_text('{"runtimeOptions":{"tfm":"net11.0","framework":{"name":"Microsoft.NETCore.App","version":"11.0.0"}}}')
    log=t/'events.jsonl'
    with log.open('xb') as f:subprocess.run([dotnet,t/'Cases.dll'],cwd=t,env=env(t),stdout=f,check=True,timeout=20)
    cases=check(log)
    (t/'cases.json').write_text(json.dumps(dict(groups=cases,exe=sha(t/'Cases.dll'),log=sha(log)),sort_keys=True)+'\n')
    print(len(cases),sha(log))
