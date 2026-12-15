"""Future first-batch native gate. No issuing, discovery, fallback or synthetic entry."""
import argparse
import math
import os
from pathlib import Path
import pwd
import sys
import zipfile
from hashlib import sha256

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import core as c
    import learner
    import replay
else:
    from . import core as c, learner, replay

require, exact = c.require,c.exact
BATCH = 'g3-first-001'
RESULT = 'step-0001'
TOL = 1e-10


def registry():
    # Do not follow HOME, the input directory, or a caller's output/lock option.
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    root = home/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/BATCH
    require(root.resolve()==root and root.is_dir(),'external registration missing')
    return root


def digest(x,field):
    require(type(x) is str and replay.HEX.fullmatch(x),field+' SHA256')
    return x


def file_bytes(path,pin):
    require(path.is_file() and not path.is_symlink(),'missing or linked '+path.name)
    return c.checked(path,digest(pin,path.name))


def archive_check(path,pin):
    digest(pin,'archive')
    require(path.is_file() and not path.is_symlink() and zipfile.is_zipfile(path),'archive expected')
    h = sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):
            h.update(block)
    exact(h.hexdigest(),pin,'archive digest')


def check_reference(other,bindings,sums):
    replay.keys(other,'schema data denominator samples loss gradient','gradient fields')
    exact([other[k] for k in ('schema','data','denominator','samples')],
          ['intent-gradient/1',bindings['data'],8,sums['samples']],'gradient source')
    c.near(other['loss'],sums['loss'],'independent loss',TOL)
    require(type(other['gradient']) is list and len(other['gradient'])==65,'gradient size')
    for j,(theirs,ours) in enumerate(zip(other['gradient'],sums['gradient'])):
        c.near(theirs,ours,f'independent gradient[{j}]',TOL)


def check_review(review,ident):
    for k,v in dict(schema='intent-native-review/1',status='PASS_NATIVE_REVIEW',
                    batch=BATCH,source='native',contract=c.PIN,graphModel=ident['graphModel'],
                    modulesModel=ident['modulesModel'],program=ident['program']).items():
        exact(review[k],v,'native review '+k)
    return {k:digest(review[k],k) for k in
            ('archive','data','contract','graphModel','modulesModel','program','gradient')}


def check_approval(doc,bindings):
    # The reviewer registers the only permitted digest out of band. Never issue a grant here.
    replay.keys(doc,set(bindings)|{'schema','batch','scope','initialStep','steps','output'},'approval fields')
    for k,v in bindings.items():
        exact(doc[k],v,'approval '+k)
    exact([doc[k] for k in ('schema','batch','scope','initialStep','steps','output')],
          ['intent-update-approval/1',BATCH,'readouts-only',0,1,'readouts.json'],'approval scope')


def inspect_inputs(archive,folder,pin):
    ident = learner.identity()
    review = c.ref.strict(file_bytes(folder/'review.json',pin))
    bindings = check_review(review,ident)
    bindings['review'] = pin
    archive_check(archive,bindings['archive'])
    raw = file_bytes(folder/'batch.json',bindings['data'])
    expected = c.ref.strict(file_bytes(folder/'gradient.json',bindings['gradient']))
    cfg,w = c.parents()
    games = learner.check_batch(raw,bindings['data'],cfg,native_archive=bindings['archive'])
    results,terms,sums = learner.measure(cfg,w,games)
    check_reference(expected,bindings,sums)
    exact(learner.identity(),ident,'implementation changed')
    evidence = dict(batch=BATCH,bindings=bindings,denominator=8,samples=len(terms),games=results,
                    termsSha256=c.sha(c.encode(terms)),loss=sums['loss'],norm=sums['norm'],
                    checkedGradient=c.sha(c.encode(sums['gradient'])),clipFactor=sums['clipFactor'],
                    clippedSha256=c.sha(c.encode(sums['clipped'])))
    return evidence,w,sums


def publish_file(path,payload):
    with path.open('xb') as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())


def sync_dir(path):
    fd = os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def require_fresh(dest):
    require(not os.path.lexists(dest),'already reserved or committed; verify only')


def receipt(evidence,pin):
    return dict(schema='intent-step/1',status='COMMITTED',step=1,steps=1,momentum=0,lr=.003,
                output='readouts.json',readouts=pin,**evidence)


def verify_saved(dest,evidence,w,sums):
    require(dest.is_dir() and not dest.is_symlink() and {p.name for p in dest.iterdir()}==
            {'reservation.json','readouts.json','receipt.json'},'incomplete or unexpected publication')
    require(all(p.is_file() and not p.is_symlink() for p in dest.iterdir()),'linked output')
    require((dest/'reservation.json').read_bytes()==c.encode(evidence['bindings']),'reservation source')
    raw = (dest/'readouts.json').read_bytes()
    expected = receipt(evidence,c.sha(raw))
    require((dest/'receipt.json').read_bytes()==c.encode(expected),'commit receipt')
    obj = c.ref.strict(raw)
    replay.keys(obj,'schema batch step bindings score value','readouts fields')
    exact([obj[k] for k in ('schema','batch','step','bindings')],
          ['intent-readouts/1',BATCH,1,evidence['bindings']],'output identity')
    require(type(obj['score']) is type(obj['value']) is list and
            (len(obj['score']),len(obj['value']))==(32,33),'output dimensions')
    scale = max(1.,math.hypot(*sums['gradient']))
    for i,child in enumerate(obj['score']+obj['value']):
        parent = w['score'][0][i] if i<32 else w['value'][0][i-32]
        require(c.finite(child),'nonfinite readout')
        c.near(child-parent,-.003*sums['gradient'][i]/scale,f'saved delta[{i}]',2e-15)
    return expected


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['check','update','verify'])
    p.add_argument('archive',type=Path)
    p.add_argument('review_dir',type=Path)
    p.add_argument('review_sha256')
    p.add_argument('--approval-sha256')
    args = p.parse_args()
    if (args.command=='check') != (args.approval_sha256 is None):
        p.error('only update and verify require an external approval SHA256')
    if args.command=='update':
        require_fresh(registry()/RESULT)
    info,w,sums = inspect_inputs(args.archive,args.review_dir,args.review_sha256)
    if args.command=='check':
        report = dict(status='NATIVE_EVIDENCE_ONLY',authorized=False,steps=0,**info)
    else:
        root = registry()
        approval = c.ref.strict(file_bytes(root/'approval.json',args.approval_sha256))
        check_approval(approval,info['bindings'])
        info['bindings']['approval'] = args.approval_sha256
        dest = root/RESULT
        if args.command=='update':
            # No update API taking an arbitrary destination, weights or gradient.
            # A failed or interrupted reservation permanently blocks retry.
            require_fresh(dest)
            dest.mkdir(mode=0o700)
            sync_dir(dest.parent)
            publish_file(dest/'reservation.json',c.encode(info['bindings']))
            sync_dir(dest)
            old = w['score'][0][:32]+w['value'][0]
            require(len(old)==len(sums['clipped'])==65,'readout dimensions')
            new = [p-.003*g for p,g in zip(old,sums['clipped'])]
            payload = c.encode(dict(schema='intent-readouts/1',batch=BATCH,step=1,
                                    bindings=info['bindings'],score=new[:32],value=new[32:]))
            publish_file(dest/'readouts.json',payload)
            sync_dir(dest)
            # Only the final durable receipt makes the readouts consumable.
            publish_file(dest/'receipt.json',c.encode(receipt(info,c.sha(payload))))
            sync_dir(dest)
        report = verify_saved(dest,info,w,sums)
    sys.stdout.buffer.write(c.encode(report))


if __name__=='__main__':
    try:
        main()
    except (OSError,KeyError,IndexError,ValueError,TypeError,OverflowError) as exc:
        raise SystemExit('REJECT '+str(exc))
