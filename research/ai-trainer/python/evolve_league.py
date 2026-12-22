"""Isolated bounded league. Each round gets new opponents/openings, one irreversible ledger entry."""
from itertools import product
import numpy as np

from endgame_audit import require
from evolve_arena import fingerprint, originals
from evolve_joint import MAPS, make_schedule, train
from evolve_panel import assemble, freeze, process
from evolve_scale import canonical, sha
from hunt_score import paired
from league_arena import CORE, TEST


def schedule(rounds=2):
    require(1<=rounds<=6,'league cap')
    plan = []
    for i in range(rounds):
        # Two repetitions for every map/opponent pair. Repeat is shared by the
        # challenger and incumbent, never by unrelated maps or different opponents.
        pool = [MAPS[(i*3+j)%9] for j in (1,4,6)]
        starts = [dict(batch=b,layout=m,opponent=o,domain='standard',
                       seed=2127000001+i*300000+b*50000+j*4000+k*509)
                  for b in range(2) for j,m in enumerate(pool) for k,o in enumerate(TEST)]
        plan.append(dict(round=i+1,starts=starts,bootstrap=2126001401+i,
                         evolution=None if not i else make_schedule(2131000101+i*500000,2,CORE)))
    return plan


def rule(overall,margins,active):
    d = overall['delta']
    checks = dict(positive=d['wins']>0,interval=overall['ci95']['wins'][0]>0,
                  strata=min(margins.values())>=0,noDelay=d['timeouts']<=0 and d['remnants']<=0,
                  survival=d['missing']<=.10,execution=active)
    return dict(checks=checks,promote=all(checks.values()))


def judge(rows,measurements,cfg):
    data = {(r['batch'],r['layout'],r['opponent'],r['arm']):m
            for r,m in zip(rows,measurements,strict=True)}
    maps = sorted({r['layout'] for r in rows})
    keys = list(product(maps,TEST))
    require(len(data)==len(rows)==36 and len(maps)==3,'league panel')
    panel = np.array([[[data[b,m,o,a] for b in (0,1)] for m,o in keys]
                      for a in ('incumbent','challenger')])
    rng = np.random.default_rng(cfg['bootstrap'])
    weights = np.hstack([rng.multinomial(2,[.5,.5],size=20000) for _ in keys])
    all_pairs = paired(panel.reshape(2,18,-1),weights)
    margins = {f'batch-{b}':int((panel[1,:,b,0]-panel[0,:,b,0]).sum()) for b in (0,1)}
    details = {}
    for k in [*maps,*TEST]:
        use = [i for i,p in enumerate(keys) if k in p]
        cols = [2*i+j for i in use for j in (0,1)]
        sub = panel[:,use].reshape(2,6,-1)
        details[k] = paired(sub,weights[:,cols])
        margins[k] = int((sub[1,:,0]-sub[0,:,0]).sum())
    active = all(r['totals']['combatIssued'] and r['totals']['pointCommit'] for r in rows)
    return dict(overall=all_pairs,margins=margins,byOpponentAndMap=details,verdict=rule(all_pairs,margins,active),
                matrix={f'{m}/{o}':panel[:,i,:,:3].sum(1).astype(int).tolist() for i,(m,o) in enumerate(keys)},
                behavior=assemble(rows,measurements))


def transition(parent,candidate,judgment):
    return candidate if judgment['verdict']['promote'] else parent


def cycle(out,plan,base,first,pool,old):
    current = originals()
    source = 'g78'
    history = list(old)
    previous = None
    for i,cfg in enumerate(plan,1):
        root = out/f'round-{i}'
        if i==1:
            candidate = first
            origin = 'locked joint challenger'
        else:
            # No failed challenger is inherited. The raw champion is only an
            # opponent/reference. If it remains, restart from the common safe pack.
            parent = base if source=='g78' else current
            origin = 'safe-start' if source=='g78' else source
            packs,history = train(root/'search',cfg['evolution'],parent,pool,history,'D',('joint',))
            candidate = packs['joint']
        require(fingerprint(current)!=fingerprint(candidate),'identical challenger')
        freeze(root,'before.json',dict(previous=previous,incumbent=fingerprint(current),
               challenger=fingerprint(candidate),incumbentName=source,origin=origin),pool is not None)
        freeze(root,'challenger.json',candidate,pool is not None)
        args = [(dict(j,arm=a),p,p if a=='incumbent' else base) for j in cfg['starts']
                for a,p in (('incumbent',current),('challenger',candidate))]
        rows,metrics,log = process(root/'match',args,pool,history)
        history.extend(log['openings'].values())
        result = judge(rows,metrics,cfg)
        freeze(root,'report.json',result,pool is not None)
        after = transition(current,candidate,result)
        if result['verdict']['promote']:
            source = f'round-{i}'
        else:
            require(canonical(after)==canonical(current),'rollback mismatch')
        freeze(root,'incumbent.json',after,pool is not None)
        entry = dict(log,before=sha(root/'before.json'),candidate=sha(root/'challenger.json'),
                     report=sha(root/'report.json'),incumbent=sha(root/'incumbent.json'),
                     action='promote' if result['verdict']['promote'] else 'reject-and-retain',
                     search=None if i==1 else sha(root/'search/locked.json'),source=source)
        freeze(root,'entry.json',entry,pool is not None)
        previous = sha(root/'entry.json')
        current = after
        if pool is not None:
            print('League',i,entry['action'],source,flush=True)
    freeze(out,'finished.json',dict(head=previous,incumbent=fingerprint(current),source=source,
                                   rounds=len(plan)),pool is not None)
    return history
