"""An extension outside the engine. Example data are synthetic, not game supervision."""
from itertools import product
from harness.crew_modules import Registry,INPUTS

FEATURE='feature.stay_fraction'
HEAD='head.next_change'


def plugins(reverse=False):
    registry=Registry()
    declarations=[('stay_fraction','feature'),('next_change','binary')]
    for name,kind in declarations[::-1] if reverse else declarations:
        registry.add(name,kind)
    return registry


def frames(role,bit,duty,changes,extra=True):
    """Length of current run of unchanged intervals, clipped to five, using own samples only."""
    result=[]
    run=0
    for j,changed in enumerate((0,)+tuple(changes)):
        obs=dict(zip(INPUTS,(role,bit,duty,changed)))
        run=0 if not j or changed else min(5,run+1)
        if extra:
            obs['stay_fraction']=[run/5]
        result.append(obs)
    return result


def all_prefixes():
    for bits in product((0,1),repeat=8):
        yield frames(*bits[:3],bits[3:],extra=False)


def batch(objective,*,extra=True):
    # (role, own bit, executed assignment, five changes, hypothetical next bit, toy success)
    cases=[(0,1,0,'00000',0,1),(0,0,1,'11010',1,0),(1,0,1,'01011',1,0),
           (1,1,0,'10000',0,1),(1,0,0,'00100',0,1),(0,1,1,'10100',1,0),
           (0,0,0,'00001',0,1),(1,1,1,'11101',0,0)]
    return [dict(frames=frames(r,b,d,map(int,c),extra=extra),target=next_bit if objective==HEAD else win)
            for r,b,d,c,next_bit,win in cases]


def options(i):
    return [([0.,1.,0.,0.,0.,0.],True),([1.]*6,False),([1.,0.,0.,0.,0.,0.],True)][: (0,1,3)[i%3]]


if __name__=='__main__':
    from argparse import ArgumentParser
    from harness.crew_modules import Model
    import json
    cli=ArgumentParser(description='Inspect a pinned v2 checkpoint without training or game access.')
    cli.add_argument('checkpoint')
    cli.add_argument('sha256')
    cli.add_argument('--plugins',action='store_true',help='require the two example modules')
    args=cli.parse_args()
    model=Model.load(args.checkpoint,args.sha256,plugins() if args.plugins else Registry())
    print(json.dumps({q:model.status(q) for q in sorted(model.state['modules'])},indent=2))
