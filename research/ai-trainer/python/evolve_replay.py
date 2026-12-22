"""Read-only manifest-order compatibility for the original stage-eight run only.

The initial as_completed collector recorded each seed's first completion in a
list. Restore only that permutation, after validating all raw seed associations.
The original freeze and registration checks still compare every byte.
"""
from contextlib import contextmanager
from pathlib import Path
import sys

import evolve_joint
from endgame_audit import require
from evolve_flow import pipeline
from evolve_panel import process as checked_process
from evolve_scale import read, sha

MANIFESTS = {
    'B':(8,'1526064e1770744f8b4987667ad63e777715f74ff968ba13955c8b9b63dfa5ae'),
    'C':(4,'0e1bf52eca44523c010efcf5e88c597dd6d04f3378609eef0a4392d31bbe1bc3'),
    'league/round-2/search':(2,'3009eee89bf1313a7a0711174ff737b3ba69993c5d27e6021eb3f214baccd69b')}
EVALUATED = 'bccff005e2818d44ae825c3f9c96f349e69f423c535934a4eb2209aca91014db'
REGISTERED = '55d7eb391d75fc0c54ee10eefb51e8c27d7bcad64f79da8f6d53ed32c8041537'


def restore_order(observed,recorded):
    require(len(observed)==len(recorded)==len(set(recorded))==8 and
            set(observed.values())==set(recorded),'opening membership or step changed')
    keys = {v:k for k,v in observed.items()}
    return {keys[fp]:fp for fp in recorded}


@contextmanager
def recorded_order(root):
    require(evolve_joint.process is checked_process,'unexpected training collector')
    expected = {}
    for sub,(n,h) in MANIFESTS.items():
        folder = root/sub
        path = folder/'locked.json'
        require(sha(path)==h,'different manifest '+sub)
        manifest = read(path)
        seq = manifest['openings']
        require(len(seq)==len(set(seq))==8*n and len(manifest['steps'])==n,'opening count')
        for i,step_hash in enumerate(manifest['steps']):
            step = folder/f'step-{i+1:02}.json'
            require(sha(step)==step_hash,'step drift')
            expected[folder/f'train-{i+1:02}'] = (seq[8*i:8*i+8],read(step)['openings'])

    def chronological(path,args,pool,old):
        require(pool is None,'audit cannot launch jobs')
        rows,measures,chunk = checked_process(path,args,None,old)
        if path.name.startswith('train-'):
            require(path in expected,'unknown training step')
            saved,record = expected.pop(path)
            require(record==chunk['openings'],'seed mapping changed')
            sequence = restore_order(chunk['openings'],saved)
            require(chunk['openings']==sequence,'opening reassigned')
            chunk = dict(chunk,openings=sequence)
        return rows,measures,chunk

    evolve_joint.process = chronological
    try:
        yield
        require(not expected,'unaudited steps')
    finally:
        evolve_joint.process = checked_process


def audit(root):
    require(sha(root/'evaluated.json')==EVALUATED and sha(root/'flow-registration.json')==REGISTERED,
            'not the pinned stage-eight run')
    with recorded_order(root):
        pipeline(root,None)
    print('Verified original 64 + 32 + 16 opening lists, 14 groups of eight, and complete sealed pipeline.')


if __name__=='__main__':
    audit(Path(sys.argv[1]).resolve())
