"""One fixed synthetic course. No data arguments except a pinned halfway checkpoint."""
import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from recall import ARCH, D, HERE, Memory, Recall, Signal, canonical, contract, frozen, pin, require
else:
    from .recall import ARCH, D, HERE, Memory, Recall, Signal, canonical, contract, frozen, pin, require

import torch
from intent_graph.network import choose

SEED, STEPS, PAIRS, LR = 446921, 160, 16, .035
ORDERS = {'train': (5,6,7,8,9,10), 'development': (11,12), 'check': (13,14,15,16)}
LENGTHS = (16,48,80,120)
# All times in the synthetic scene use a 60 Hz clock. A cadence is a decision
# interval, not a factor multiplying TTL or changing the number of simulated frames.
HZ = 60


def setup():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)


def recipe():
    return dict(seed=SEED, steps=STEPS, pairs=PAIRS, lr=LR, optimizer='Adam/foreach=False',
                dtype='float64', orders=ORDERS, lengths=LENGTHS, hz=HZ, trainStride=8,
                objective='uncovered one-hot; covered frozen distribution; equal rows',
                arch=ARCH, parent=contract()['parent'], modules=contract()['modules'],
                torch=str(torch.__version__), python=sys.version.split()[0],
                files={p.name:pin(p.read_bytes()) for p in (HERE/'recall.py', HERE/'fit.py',
                       HERE.parent/'intent_graph/network.py', HERE.parent/'intent_modules/module_model.py')})


@dataclass(frozen=True)
class Map:
    ids: tuple
    links: tuple
    size: tuple
    peers: tuple
    gaps: tuple
    vitals: tuple
    age: float
    length: int
    key: str

    @property
    def start(self):
        return 3 if len(self.ids)>3 else None

    def times(self, stride):
        require(type(stride) is int and stride > 0 and self.length % stride == 0, 'cadence')
        return ([-30] if self.start is not None else []) + list(range(0,self.length,stride)) + [self.length]


def layout(split, index, *, size=None, duration=None):
    if split == 'three':
        return Map((101,202,303), ((1,2),(0,),(0,)), ((.28,.5),)*3, (None,)*3,
                   (0.,390.,390.), (.9,1.,.97,1.), .25, 48, 'three')
    rng = random.Random(f'{SEED}/{split}/{index}')
    n = size if size is not None else rng.choice(ORDERS[split])
    require(n in ORDERS[split], "split order")
    links = [set() for _ in range(n)]

    def edge(i,j):
        links[i].add(j)
        links[j].add(i)
    # Hub 0, two interchangeable possible reports 1 and 2, incoming leaf 3.
    # Remaining rooms form varying branches. They do not encode the reported ID.
    for i in (1,2,3):
        edge(0,i)
    for i in range(4,n):
        edge(i, i-1 if i>4 and (index%4==0 or rng.random()<.52) else rng.choice([0,*range(4,i)]))
    return Map(tuple(rng.sample(range(50,9000),n)), tuple(tuple(sorted(a)) for a in links),
               tuple((rng.uniform(.12,.55),rng.uniform(.28,.9)) for _ in links),
               tuple(rng.uniform(1.,24.) if rng.random()<.23 else None for _ in links),
               tuple(rng.uniform(190.,1000.) for _ in links),
               (rng.uniform(.45,1.),1.,rng.uniform(.58,1.),1.), rng.uniform(.02,.75),
               duration if duration is not None else LENGTHS[(index//4)%4], f'{split}/{index}')


def hops(links, at):
    d = [0]*len(links)
    front = {at}
    seen = {at}
    for j in range(1,7):
        front = {k for u in front for k in links[u]} - seen
        for k in front:
            d[k] = j
        seen.update(front)
    return d


@dataclass(frozen=True)
class Point:
    x: list
    scene: list
    extra: list
    own: list
    at: int
    signal: object
    now: float
    legal: list
    mask: list
    keep: object

    def pick(self,scores):
        return choose(scores,self.legal,self.mask,self.keep)


def observe(m, tick, stride, where, covered):
    """G1 scene units. The synthetic incoming leg has only the hub waypoint admitted.
    At entry the last mandatory leg starts. Its sole report disappears next tick.
    At the end the old mission is closed and all in-range destinations are eligible.
    """
    entry, free = tick < 0, tick == m.length
    final = not (entry or free)
    at = m.start if entry else 0
    d = hops(m.links, at)
    legal = [i for i,k in enumerate(d) if k and m.links[i]]
    mask = [free or (entry and i == 0) for i in legal]
    now = 2. + tick/HZ
    signal = Signal(m.ids[where],m.age,True,covered) if tick==0 else None
    own = [None]*len(d)
    own[at] = 0.
    if not entry and m.start is not None:
        own[m.start] = tick/HZ
    gap = 70. + 120.*(1.-tick/m.length)
    x = []
    for i,h in enumerate(d):
        peer = m.peers[i]
        dist = (gap if i == 0 and not entry else m.gaps[i])
        x.append([1. if own[i] is None else min(1.,own[i]/24), float(own[i] is not None),
                  1. if peer is None else min(1.,(peer+tick/HZ)/24), float(peer is not None),
                  1.,0.,1./h if h else 0.,min(1.,len(m.links[i])/5),float(i==at),
                  float(final and i==0),float(signal is not None and i==where),
                  *m.size[i],min(1.,dist/1500)])
    elapsed = .5+tick/HZ
    dt = 0. if entry or (tick==0 and m.start is None) else (.5 if tick==0 else stride/HZ)
    # Progress is supplied only after a previous valid measurement of this point.
    progress = final and tick>0
    scene = [float(final),1.-elapsed/6 if final else 0., elapsed/6 if final else 0.,
             gap/1500 if final else 0.,float(progress),120.*stride/m.length/375 if progress else 0.,
             0.,0.,float(final),dt,float(signal is not None),m.age/4 if signal else 0.,
             .2 if signal else 0.,float(signal is not None),float(bool(signal and covered)),float(final)]
    return Point(x,scene,[*m.vitals,len(legal)/64,0.],own,at,signal,now,legal,mask,0 if final else None)


def tensor(v):
    return torch.tensor(v,dtype=D)


def adjacency(m):
    return [[(1./len(a) if k in a else 0.) for k in range(len(m.ids))] for a in m.links]


@torch.no_grad()
def packet(parent, maps, covered, stride):
    """Advance frozen G1 through forced prefixes. The GRU does not depend on W.
    Both orientations have their own observations and committed personal books.
    """
    batch = [m for m in maps for _ in (1,2)]
    goals = [j for _ in maps for j in (1,2)]
    scopes = [(m.key+'/'+str(j),'h0',7,1) for m,j in zip(batch,goals)]
    books = [Memory(key) for key in scopes]
    h = torch.zeros(len(batch),64,dtype=D)
    adj = tensor([adjacency(m) for m in batch])
    ticks = maps[0].times(stride)
    require(all(m.times(stride)==ticks for m in batch),'batch time')
    for t in ticks:
        obs = [observe(m,t,stride,g,covered[i//2]) for i,(m,g) in enumerate(zip(batch,goals))]
        views = [b.preview(k,o.now,m.ids,m.ids[o.at],o.own,o.signal)
                 for b,k,o,m in zip(books,scopes,obs,batch)]
        args = (tensor([o.x for o in obs]),adj,tensor([o.scene for o in obs]),
                tensor([o.extra for o in obs]),h)
        result = parent(*args)
        if t==ticks[-1]:
            mask = torch.zeros_like(result.scores,dtype=torch.bool)
            for i,o in enumerate(obs):
                mask[i,o.legal] = torch.tensor(o.mask)
            require(all(torch.equal(x[::2],x[1::2]) for x in args), 'visible pair not identical')
            require(all(mask[i,g] for i,g in enumerate(goals)), 'inadmissible teacher')
            rows = tensor([v.rows for v in views])
            require((rows[:,:,0]>0).sum().item()==len(batch), 'missing personal records')
            frozen = result.scores.masked_fill(~mask,-torch.inf).softmax(-1)
            labels = frozen.clone()
            for i,g in enumerate(goals):
                if not covered[i//2]:
                    labels[i].zero_()
                    labels[i,g] = 1.
            return args,rows,mask,labels
        for i,(o,b,k,v) in enumerate(zip(obs,books,scopes,views)):
            require((sum(o.mask)+int(o.keep is not None))==1 and o.pick(result.scores[i])==0,
                    'forced prefix')
            b.commit(k,v)
        h = result.hidden


def training_examples(index):
    # Fix size and duration within a tensor packet, but never fix the reported side.
    rng = random.Random(f'{SEED}/batch/{index}')
    n = rng.choice(ORDERS['train'])
    length = rng.choice(LENGTHS)
    maps = [layout('train',index*PAIRS+j,size=n,duration=length) for j in range(PAIRS)]
    return maps,[j%4==3 for j in range(PAIRS)]


def checkpoint(model,opt,step,source):
    state = opt.state[model.projection]
    require(float(state['step'])==step, 'optimizer step')
    return canonical(dict(recipe=recipe(),step=step,model=json.loads(model.export()),source=source,
                          mean=state['exp_avg'].tolist(),square=state['exp_avg_sq'].tolist()))


def resume(raw, digest, model, opt):
    require(pin(raw)==digest, 'checkpoint pin')
    saved = json.loads(raw)
    require(canonical(saved['recipe'])==canonical(recipe()) and saved['step']==STEPS//2,'checkpoint recipe')
    old = Recall.restore(canonical(saved['model']))
    model.load_state_dict(old.state_dict())
    state = opt.state[model.projection]
    state['step'] = torch.tensor(float(saved['step']),dtype=torch.float32)
    for name,key in [('exp_avg','mean'),('exp_avg_sq','square')]:
        v = tensor(saved[key])
        require(v.shape==(32,2) and torch.isfinite(v).all() and
                (key!='square' or (v>=0).all()),'moments')
        state[name] = v
    require(checkpoint(model,opt,saved['step'],saved['source'])==raw,'checkpoint roundtrip')
    return saved['step'], saved['source']


def fit(out, path=None, digest=None):
    setup()
    parent, heads = frozen()
    model = Recall()
    require(sum(p.numel() for p in model.parameters())==64,'only projection')
    opt = torch.optim.Adam([model.projection],lr=LR,foreach=False)
    start, source = (0,pin(canonical(recipe()))) if path is None else resume(path.read_bytes(),digest,model,opt)
    require(not out.resolve().is_relative_to(HERE.parents[2]),'use external output')
    out.mkdir(mode=0o700)
    (out/'recipe.json').write_bytes(canonical(recipe()))
    for step in range(start,STEPS):
        maps, covered = training_examples(step)
        source = pin(canonical([source,[m.key for m in maps],covered]))
        args, rows, mask, labels = packet(parent,maps,covered,8)
        opt.zero_grad(set_to_none=True)
        logits = model(parent,*args,rows).scores.masked_fill(~mask,-torch.inf)
        logp = logits.log_softmax(-1).masked_fill(~mask,0.)
        loss = -(labels*logp).sum(1).mean()
        loss.backward()
        require(torch.isfinite(loss) and torch.isfinite(model.projection.grad).all(),'nonfinite step')
        opt.step()
        if step+1 in (STEPS//2,STEPS):
            (out/f'step-{step+1}.json').write_bytes(checkpoint(model,opt,step+1,source))
    require(pin(parent.export())==contract()['parent'] and pin(heads.export())==contract()['modules'],
            'parent mutation')
    raw = model.export()
    require(Recall.restore(raw).export()==raw, 'reload')
    (out/'model.json').write_bytes(raw)
    print(canonical(dict(sha256=pin(raw),bytes=len(raw),source=source,
                         recipe=pin(canonical(recipe())),start=start,end=STEPS)).decode(),end='')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--resume',type=Path)
    p.add_argument('--sha256')
    a = p.parse_args()
    require((a.resume is None)==(a.sha256 is None),'resume pin')
    fit(a.out,a.resume,a.sha256)
