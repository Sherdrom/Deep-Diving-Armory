"""Read-only replay of saved joint training and validation evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import torch

from combat_main import read, write, sha256_file
from endgame_audit import require
from team_data import replay
from team_plan import BASE, HEADS, HORIZON, PICKS, START, STEPS, TRAIN, verify
from team_probe import analyze
from team_report import check_native, locked, summarize
from team_rollout import initial, restore, rosters
from team_train import Joint, batch_data, credit, decisions, flat, policy


def isolation(bundle):
    base,changed = restore(initial()),restore(bundle)
    for side in (0,1):
        cmd,g2,combat = rosters(base,changed,side)
        require(cmd is (base[0] if side else changed[0]), 'command leakage')
        for k,pair in enumerate((g2,combat),1):
            require(pair[side] is changed[k] and pair[1-side] is base[k],'shared opponent')
            require(not {p.data_ptr() for p in pair[0].parameters()} &
                    {p.data_ptr() for p in pair[1].parameters()},'shared parameter')
    return True


def optimizer(out):
    cfg,_,candidate = locked(out)
    ref = read(out/'training.json')
    require(len(ref)==STEPS,'missing steps')
    model = Joint()
    chosen = restore(candidate)[2].logits
    total = Counter()
    commands, spaces, results = Counter(),Counter(),[]
    combat_stats = np.zeros(4)
    for step in range(1,STEPS+1):
        meta = read(out/f'step-{step:02d}.json')
        samples = replay(out,step)
        state,end,target = batch_data(samples)
        total['games'] += len(end)
        total['seconds'] += meta['wall']
        require(((state[0,:,1]==torch.arange(6).repeat_interleave(TRAIN)%2)).all(), 'roles')
        for j,(record,d) in enumerate(zip(meta['rows'],samples,strict=True)):
            u = record['used']
            require(len(record['games'])==TRAIN and all(g['seconds']==d['end'][i]/4 and
                    g['outcome']==d['outcome'][i] for i,g in enumerate(record['games'])),'terminal mismatch')
            require(u['committed']==u['space'] and not record['stats']['illegal']
                    and not record['stats']['safetyFault'],'commit or safety fault')
            if not j%2:
                commands.update({k:u[k] for k in ('commands','forcedCommands','assigned','waits',
                                                 'overriddenPatrol','dispatchedPeers')})
                require(u['commands']==len(d.get('command_a',[])), 'command mismatch')
            else:
                require('command_a' not in d and not u.get('commands'),'attacking command')
            if step>=START['space']:
                require(u['space']==len(d.get('space_a',[])),'G2 mismatch')
                spaces.update({k:u[k] for k in ('space','committed','reachedPoints')})
            for name in HEADS:
                if name+'_a' in d:
                    require(step>=START[name],'frozen head')
                    g,t = d[name+'_game'],d[name+'_tick']
                    require((t>=0).all() and (t<d['end'][g]).all(),'late sample')
                    if name=='combat':
                        m = d['combat_legal']
                        require((m.sum(1)>1).all() and m[np.arange(len(m)),d['combat_a']].all(),
                                'invalid combat support')
        with torch.no_grad():
            values = model.critic(state)
        gradients = {}
        for name in HEADS:
            if step<START[name]:
                continue
            game,tick,h,legal,old,a = decisions(samples,name)
            adv = credit(target,values,end,tick,game,HORIZON[name])
            role = state[tick,game,1].long()
            net = model.nets[name]
            probs = policy(name,net,h,legal)
            logp = probs[torch.arange(len(a)),a].log()
            for s in ([0] if name=='command' else [0,1]):
                which = role==s
                params = [p for p in net.parameters() if p.requires_grad]
                grad = torch.autograd.grad(-(adv[which]*logp[which]).mean(),params,retain_graph=True)
                norm = float(torch.cat([p.flatten() for p in grad]).norm())
                require(norm>0 and np.isfinite(norm),'inactive role')
                gradients[f'{name}/{s}'] = norm
            if name=='combat':
                p = policy(name,chosen,h,legal)
                base = policy(name,model.anchor[name],h,legal)
                combat_stats += np.array([len(a),float(base[:,0].sum()),float(p[:,0].sum()),
                                          float((p-base).abs().sum()*.5)])
        result = model.update(samples,step)
        require(result==ref[step-1],f'optimizer replay at {step}')
        if step in PICKS:
            require(model.bundle(step)==read(out/f'model-{step}.json'),'different checkpoint')
        for name,v in result.items():
            require(v['grad']>0 and v['update']>0,'inactive module')
            if name!='critic':
                if step>1:
                    require(v['paramNoBaseline']>0 and v['gradNoBaseline']>0,'inactive baseline')
                for side in ('defense','attack'):
                    total[name+'_'+side] += v[side]
        if step>=START['combat']:
            c = result['combat']
            require(c['meanTV']<=.04 and c['hold']>=.8*c['baseHold'],'combat drift')
        results.append(gradients)
    original = restore(initial())
    changes = {}
    for key,a,b in zip(HEADS,original,restore(candidate)):
        diff = flat(b)-flat(a)
        changes[key] = dict(parameters=int(torch.count_nonzero(diff)),l2=float(diff.norm()))
    n,base,new,tv = combat_stats
    return dict(total=total,command=commands,space=spaces,gradientNormByRole=results,
                combatRescore=dict(samples=int(n),baseHold=base/n,candidateHold=new/n,tv=tv/n),
                parameterChanges=changes,opponentIsolated=isolation(candidate),replayed=STEPS)


def audit(out):
    cfg = verify(out)
    result = summarize(out)
    require(result==read(out/'report.json'),'whole-game report')
    probe = analyze(out,list(map(json.loads,(out/'probe.jsonl').read_text().splitlines())))
    require(probe==read(out/'probe.json'),'probe mismatch')
    dev = read(out/'dev-00.json')
    for row,old in zip(dev[4:6],read(out/'equivalence.json'),strict=True):
        require({k:row[k] for k in old}==old,'original baseline mismatch')
    dll = out/'scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
    safety = check_native(read(out/'native.json'),out,dll,cfg)
    require(safety==read(out/'safety.json'),'native mismatch')
    seq = ['registered.json','dev-00.json','step-01.json','training.json','dev-09.json',
           'selection.json','locked.json','openings.json','results.jsonl','report.json','native.json','safety.json']
    times = [(out/p).stat().st_mtime_ns for p in seq]
    require(times==sorted(times),'chronology')
    return dict(training=optimizer(out),safety=safety,passed=result['passed'],
                rawSHA256=sha256_file(out/'results.jsonl'),probeSHA256=sha256_file(out/'probe.jsonl'))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--save',action='store_true')
    a = parser.parse_args()
    out = a.out.resolve()
    result = audit(out)
    if a.save:
        with (out/'audit.json').open('x') as f:
            json.dump(result,f,indent=2,allow_nan=False)
    else:
        require(read(out/'audit.json')==result,'audit mismatch')
    print('Training, isolation, paired acceptance, ablations and native counters verified')
