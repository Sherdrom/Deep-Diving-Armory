"""Masked progressive unfreezing. Matched G1 directions and paired physical starts."""
import numpy as np

from endgame_audit import require
from evolve_arena import fingerprint, materialize, parameters
from evolve_panel import assemble, freeze, process, study
from evolve_scale import sha
from hunt_arena import model
from hunt_plan import MAIN_LAYOUTS, TEST, TRAIN, validation_plan
from hunt_score import utility

HEADS = ('control','joint')
MAPS = validation_plan()['trainingLayouts']
# G1 score, G2 score, six action logits including bias, GRU proposal bias, graph context bias.
WIDTHS = [32,16,198,64,16]
SIGMA = np.repeat([.12,.16,.024,.016,.016],WIDTHS)
RATE = np.repeat([.075,.090,.012,.008,.008],WIDTHS)
LIMIT = np.repeat([.27,.32,.045,.025,.025],WIDTHS)


def vector(pack):
    net = pack['graph']['layers']
    return np.r_[net['score'][0][:-1],parameters(pack),
                 np.array(net['proposal'])[:,-1],np.array(net['graphContext'])[:,-1]]


def rebuild(base,x):
    require(x.shape==(326,) and np.isfinite(x).all(),'joint vector drift')
    pack = materialize(base,x[32:246])
    pack['graph'] = model(pack['graph'],x[:32].tolist())
    for name,values in [('proposal',x[246:310]),('graphContext',x[310:])]:
        for row,value in zip(pack['graph']['layers'][name],values,strict=True):
            row[-1] = float(value)
    return pack


def width(stage,arm):
    if stage=='C':
        return 326 if arm=='joint' else 246
    return 246 if arm=='joint' else 32


def make_schedule(seed,steps,opponents=None):
    rng = np.random.default_rng(seed)
    directions = rng.choice([-1,1],size=(steps,len(SIGMA))).tolist()
    offsets = rng.permutation(9)
    jobs = []
    for i in range(steps):
        order = rng.permutation(8)
        perturb = {int(order[j]):TRAIN[(2*i+j)%4] for j in (0,1)}
        jobs.append([dict(step=i+1,layout=MAPS[offsets[(8*i+j)%9]],seed=seed+10000*(i+1)+j*311,
                          domain=perturb.get(j,'standard'),
                          opponent=opponents[(i+j)%len(opponents)] if opponents else 'g78')
                     for j in range(8)])
    return dict(seed=seed,steps=steps,directions=directions,training=jobs,
                development=[dict(layout=MAPS[offsets[i]],seed=seed+300000+401*i,
                                  domain={0:'light',5:'fast'}.get(i,'standard')) for i in range(8)])


def direction(cfg,i,phase,arm):
    d = np.array(cfg['directions'][i])
    d[width(phase,arm):] = 0
    return d


def gradient(rows):
    # Paired full games, no gradient assigned to forced movement, no bonus for
    # repeated presses, raw distances, separation, or anything after the time limit.
    scores = np.array([[utility(g,'hunt') for g in r['games']] for r in rows]).reshape(8,2,24)
    return scores,float((scores[:,0]-scores[:,1]).mean())


def train(out,cfg,base,pool,old,stage='B',arms=HEADS):
    start = vector(base)
    require(rebuild(base,start)==base,'round-trip mismatch')
    parents = {a:start.copy() for a in arms}
    freeze(out,'opened.json',dict(base=fingerprint(base),stage=stage,arms=list(arms)),pool is not None)
    history = list(old)
    for i,jobs in enumerate(cfg['training']):
        dirs = {a:direction(cfg,i,stage,a) for a in arms}
        args = [(dict(j,arm=a,sign=v), rebuild(base,parents[a]+v*SIGMA*dirs[a]),base)
                for j in jobs for a in arms for v in (1,-1)]
        rows,_,chunk = process(out/f'train-{i+1:02}',args,pool,history)
        history.extend(chunk['openings'].values())
        updates = {}
        for a in arms:
            selected = [r for r in rows if r['arm']==a]
            scores,gap = gradient(selected)
            delta = RATE*dirs[a]*np.tanh(gap/.05)
            w = np.clip(parents[a]+delta,start-LIMIT,start+LIMIT)
            require(np.array_equal(w[width(stage,a):],start[width(stage,a):]),'unfreeze drift')
            updates[a] = dict(parent=parents[a].tolist(),returns=scores.tolist(),gap=gap,weights=w.tolist())
            parents[a] = w
        freeze(out,f'step-{i+1:02}.json',dict(chunk,updates=updates),pool is not None)
        if pool is not None:
            print(out.name,i+1,cfg['steps'],{a:round(u['gap'],5) for a,u in updates.items()},flush=True)
    bundles = dict(start=base,**{a:rebuild(base,w) for a,w in parents.items()})
    for a,pack in bundles.items():
        freeze(out,a+'.json',pack,pool is not None)
    seal = dict(opened=sha(out/'opened.json'),models={k:fingerprint(p) for k,p in bundles.items()},
                steps=[sha(out/f'step-{i+1:02}.json') for i in range(cfg['steps'])],
                openings=history[len(old):])
    freeze(out,'locked.json',seal,pool is not None)
    return bundles,history


def gate(dev):
    """Evidence required before deeper layers can be touched. No holdout input."""
    g = dev['joint']
    verdict = {}
    for a in ('start','control'):
        r = dev[a]
        verdict[a+'Wins'] = (g['wins']-r['wins'])*100>=2*r['games']
        verdict[a+'Pace'] = g['timeouts']<=r['timeouts'] and g['remnants']<=r['remnants']
        verdict[a+'Survival'] = g['missing']<=r['missing']+.10
        verdict[a+'Finish'] = (g['freeConversion'] is not None and r['freeConversion'] is not None
                              and g['freeConversion']>r['freeConversion'])
    u = g['actual']
    verdict['execution'] = u['changedPointReached']>0 and u['combatChanged']>0
    return dict(checks=verdict,passed=all(verdict.values()))


def develop(out,cfg,bundles,pool,old):
    jobs = [(dict(j,arm=a),p,bundles['start']) for j in cfg['development'] for a,p in bundles.items()]
    rows,m,log = process(out/'dev',jobs,pool,old)
    metric = assemble(rows,m)
    result = dict(log,train=sha(out/'locked.json'),metrics=metric,gate=gate(metric))
    freeze(out,'development.json',result,pool is not None)
    return result,old+list(log['openings'].values())


def test_schedule():
    return [dict(batch=b,layout=m,seed=2120070101+b*100000+i*10000+j*503)
            for b in (0,1) for i,m in enumerate(MAIN_LAYOUTS) for j in range(3)]


def joint_test(out,cfg,bundles,pool,old):
    freeze(out,'opened.json',dict(lock=sha(out.parent/'final-lock.json')),pool is not None)
    jobs = [(dict(j,domain=d,arm=a),p,bundles['start'])
            for j in cfg['jointTest'] for d in TEST for a,p in bundles.items()]
    rows,m,log = process(out/'jobs',jobs,pool,old)
    pairs = {'joint-control':[('control','joint')],'joint-start':[('start','joint')],
             'control-start':[('start','control')]}
    if 'deep' in bundles:
        pairs.update({'deep-joint':[('joint','deep')],'deep-shallow':[('shallow','deep')]})
    result = study(rows,m,pairs,cfg['jointBootstrap'])
    tests = {}
    for name in ('joint-control','joint-start'):
        for d in ('held','standard'):
            g = result['groups'][name][d+'/all/all']
            delta = g['delta']
            tests[name+'/'+d] = (g['ci95']['wins'][0]>0 and delta['timeouts']<=0 and
                                 delta['remnants']<=0 and delta['missing']<=.10 and
                                 delta['freeConversion'] is not None and delta['freeConversion']>0)
    result['verdict'] = dict(checks=tests,passed=all(tests.values()))
    freeze(out,'report.json',result,pool is not None)
    freeze(out,'sealed.json',dict(log,report=sha(out/'report.json'),opened=sha(out/'opened.json')),pool is not None)
    return result
