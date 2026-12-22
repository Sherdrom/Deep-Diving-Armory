"""Deterministic entry point for NEW runs. Never modifies an old registration."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import evolve_joint
from endgame_audit import require
from evolve_flow import pipeline, register
from evolve_panel import process as checked_process
from evolve_scale import WORKERS, exclusive, publish, read, seal, sha


def by_seed(chunk):
    return dict(chunk,openings=dict(sorted(chunk['openings'].items(),key=lambda x:int(x[0]))))


@contextmanager
def ordered_training():
    require(evolve_joint.process is checked_process,'unexpected training collector')
    def ordered(path,args,pool,history):
        rows,metrics,chunk = checked_process(path,args,pool,history)
        return rows,metrics,by_seed(chunk) if path.name.startswith('train-') else chunk
    evolve_joint.process = ordered
    try:
        yield
    finally:
        evolve_joint.process = checked_process


def identity(root):
    return dict(order='numeric seed per step',source=sha(Path(__file__)),
                flow=sha(root/'flow-registration.json'))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('action',choices=('register','run','audit'))
    cli.add_argument('root',type=Path)
    cli.add_argument('--rounds',type=int,default=2)
    args = cli.parse_args()
    root = args.root.resolve()
    copy = root/'flow-source'/Path(__file__).name
    guard = root/'order-registration.json'
    if args.action=='register':
        with exclusive(root/'.flow.lock'):
            require(not any((root/x).exists() for x in
                    ('flow-registration.json','flow.json','flow-source','a-dev','evaluated.json')),
                    'requires a fresh flow')
            register(root,args.rounds)
            publish(copy,Path(__file__).read_bytes())
            seal(guard,identity(root))
        return
    require(read(guard)==identity(root) and sha(copy)==sha(Path(__file__)),'order registration changed')
    with ordered_training():
        if args.action=='audit':
            pipeline(root,None)
        else:
            with exclusive(root/'.flow.lock'):
                require(not (root/'evaluated.json').exists() and not (root/'native').exists(),'already completed')
                with ProcessPoolExecutor(WORKERS) as pool:
                    pipeline(root,pool)


if __name__=='__main__':
    main()
