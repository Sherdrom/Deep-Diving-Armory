"""External one-shot approval. No training claims, checkpoint publication or permission issuer."""
import os
import time
from pathlib import Path
from controller import exclusive, save
from evalspec import key, need, exact, load, head, worker, LANES

ARCH = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'


def idle():
    root = ARCH/'scheduler'
    need(root.is_dir() and not root.is_symlink() and not os.path.lexists(root/'in-flight.json'),
         'unsettled training batch')


def authority(e,request,grant,at):
    need(type(grant['expires']) is int and at<grant['expires'],'expired evaluation')
    exact(grant,dict(schema='native-eval-approval/1',run=e['run'],request=request,evaluation=key(e),
          allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],engineStarts=2,delay=4,retries=0,
          games=2*len(e['seeds']),training=False,updates=0,expires=grant['expires']), 'approval mismatch')


def current(t):
    claim = load(t/'eval-claim.json')
    path = ARCH/'native-eval-approvals'/(claim['run']+'.json')
    need(time.time()<claim['expires'] and not os.path.lexists(t/'revoked') and
         path.is_file() and not path.is_symlink() and head.sha(path.read_bytes())==claim['approval'],
         'withdrawn or expired evaluation')


def reserve(t,v,rpin,apin):
    idle()
    e = load(t/'pending/eval.json',v['evaluation'])
    need(key(v)==rpin and head.valid_sha(apin) and e['run']==t.name and not (t/'revoked').exists(),
         'invalid run')
    for lane in LANES:
        worker(t/'output'/lane)
    path = ARCH/'native-eval-approvals'/(e['run']+'.json')
    need(not path.parent.is_symlink() and path.stat().st_uid==os.getuid()
         and not path.stat().st_mode & 0o077 and path.stat().st_nlink==1,'private external grant')
    grant = load(path,apin)
    at = time.time()
    authority(e,rpin,grant,at)
    claim = dict(run=t.name,request=rpin,evaluation=key(e),at=at,approval=apin,expires=grant['expires'])
    store = ARCH/'native-eval-claims'
    store.mkdir(mode=0o700,exist_ok=True)
    need(not store.is_symlink(),'claim store')
    save(store/(t.name+'.json'),claim)
    save(t/'eval-claim.json',claim)
    current(t)


def launch(t,v,rpin,apin,host):
    import control as c
    import waves
    with exclusive(ARCH/'scheduler'):
        reserve(t,v,rpin,apin)
        c.need(c.key(c.inventory(t/'tree'))==v['tree'],'deploy drift')
        waves.launch(t,v,rpin,host(c))
