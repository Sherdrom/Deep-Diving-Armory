"""One externally approved research update and two independent, read-only review commands."""
import argparse
import os
from pathlib import Path
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/'route_branch_fit')]
from decisions import D, DESIGN, LIB, P, ROOT, Z, encode, fields, key, need, read, same, sha
import fit
import window


def save(dst, data):
    with dst.open('xb') as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())


def protected(path, pin):
    v = read(path, pin)
    s = path.stat()
    need(stat.S_IMODE(s.st_mode)==0o600 and s.st_uid==os.getuid() and s.st_nlink==1, 'record permissions')
    return v


def source_code():
    names = ['policy110/head.py','probe109/policy.json','probe113/life.py',
             'route_context/branch.py','validation_context/alignment.py','validation_context/audit.py',
             'route_branch_fit/fit.py','route_branch_study/design.json']
    names.extend('route_branch_study/'+p for p in ('decisions.py','window.py','study.py'))
    return {name:sha((ROOT/name).read_bytes()) for name in names}


def identity(anchors, records, estimate):
    source = dict(run=window.RUN['fit'],audit=key(records),**anchors)
    return dict(schema='route-branch-research-request/1',design=DESIGN,fit=source,parent=P,
                rate=D['extension']['rate'],momentum=D['extension']['momentum'],initial=Z,
                software=source_code(), estimate=key(estimate),inputs=records['inputs'], games=4,
                pairedCalls=1,updatesPerBranch=1,officialUpdates=0,network=False,holdout=False)


def attest(cp, anchors, records, games):
    estimate = fit.estimate(cp, P['state'], games)
    fields(estimate, 'independent gradient', initial=Z, source=records['inputs'], denominator=4,
           parent=P['state'],rate=.24,momentum=.5)
    return estimate, identity(anchors, records, estimate)


def proposal(archive, anchors, dest):
    cp,games,records = window.review(archive,'fit',anchors)
    estimate, request = attest(cp,anchors,records,games)
    dest.mkdir(mode=0o700)
    for name,x in [('audit',records),('estimate',estimate),('request',request)]:
        save(dest/(name+'.json'),x)
    return dict(request=key(request),estimate=key(estimate),audit=key(records),
                multi=estimate['multi'],status=estimate['status'])


def input_records(archive, request):
    cp,games,records = window.review(archive,'fit',
                                    {k:request['fit'][k] for k in ('zip','request','approval','receipt')})
    estimate, rebuilt = attest(cp, {k:request['fit'][k] for k in ('zip','request','approval','receipt')},
                               records,games)
    same(rebuilt,request,'source, design or update implementation')
    return cp,games,records,estimate


def approval(request, expires):
    need(type(expires) is int and expires>0, 'approval expiry')
    return dict(schema='route-branch-research-approval/1',request=key(request),
                source=request['fit'],expires=expires,pairedCalls=1,officialUpdates=0,
                deployment=False,holdout=False,checkpoint=P['state'])


def receipt(request, auth, models):
    arms = {slot:dict(input=role,branch=key(models[role])) for slot,role in D['check']['slots'].items()}
    return dict(schema='route-branch-update/1',fit=request['fit'],updateApproval=key(auth),
                parent=P['state'],initial=Z,width=8,updates=1,games=4,arms=arms,
                constant=.25,officialUpdates=0)


def authorize_once(request, auth, dest):
    base = LIB/'route-branch-research-claims'
    base.mkdir(mode=0o700,exist_ok=True)
    need(base.is_dir() and base.resolve()==base and base.stat().st_uid==os.getuid() and
         stat.S_IMODE(base.stat().st_mode)==0o700, 'claim directory')
    slot = base/(window.RUN['fit']+'.json')
    if os.path.lexists(slot):
        prior = slot.read_bytes()
        # A spent key never calls the optimizer, even if the initial process stopped mid-write.
        claim = protected(slot,sha(prior))
        fields(claim, 'existing single-use key', request=key(request),approval=key(auth))
        need(dest.is_dir() and (dest/'receipt.json').is_file(), 'consumed, no publication')
        same(read(dest/'claim.json',key(claim)), claim, 'wrong archived consumption')
        return None
    now = time.time()
    need(0<now<auth['expires'], 'expired')
    claim = dict(schema='route-branch-research-claim/1',request=key(request),
                 approval=key(auth),at=now)
    save(slot,claim)
    fd = os.open(base,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return protected(slot,key(claim))


def apply(archive, draft, pin, grant, dest):
    """The only update call. No online worker, scheduler or official checkpoint is writable here."""
    request = read(draft/'request.json',pin)
    cp,games,records,estimate = input_records(archive,request)
    same(read(draft/'estimate.json',key(estimate)),estimate,'estimate changed')
    same(read(draft/'audit.json',key(records)),records,'audit changed')
    need(estimate['status']=='UPDATE' and estimate['multi']>0,'no multi-choice signal')
    auth = protected(LIB/'route-branch-research-approvals'/(window.RUN['fit']+'.json'),grant)
    same(auth,approval(request,auth['expires']),'wrong paired approval')
    need(dest.resolve()==dest and dest.parent.parent==Path('/private/tmp') and
         dest.parent.stat().st_uid==os.getuid() and not dest.parent.stat().st_mode&0o077,
         'private output')
    claim = authorize_once(request,auth,dest)
    if claim is None:
        result,_ = verify(archive,dest,grant)
        return dict(status='ALREADY_SPENT',updates=0,receipt=result['receipt'])
    dest.mkdir(mode=0o700)
    for name,x in [('request',request),('approval',auth),('claim',claim),('estimate',estimate),('audit',records)]:
        save(dest/(name+'.json'),x)
    models,report = fit.update_pair(cp,P['state'],games,estimate)
    verified = fit.verify_pair(cp,P['state'],games,estimate,models)
    same(verified,report,'update versus independent check')
    same(key(cp),P['state'],'mutated parent')
    pending = receipt(request,auth,models)
    for role in ('R','C'):
        need(models[role]['updates']==1 and any(models[role]['theta'][64:]),'no readout change')
        save(dest/(role+'.json'),models[role])
    save(dest/'report.json',report)
    save(dest/'receipt.json',pending)
    return dict(status='PAIRED_READOUT_ONLY',updates=1,officialUpdates=0,receipt=key(pending),
                R=key(models['R']),C=key(models['C']))


def verify(archive, dest, grant):
    """Compute expected snapshots directly, without invoking either optimizer or a state transition."""
    def local(name):
        path = dest/(name+'.json')
        return read(path,sha(path.read_bytes()))
    auth = read(dest/'approval.json',grant)
    request = read(dest/'request.json',auth['request'])
    same(auth,approval(request,auth['expires']),'approval scope')
    claim = local('claim')
    fields(claim,'claim',schema='route-branch-research-claim/1',request=key(request),approval=grant)
    need(0<claim['at']<auth['expires'],'expiry')
    cp,games,records,estimate = input_records(archive,request)
    same(local('estimate'),estimate,'rebuild estimate')
    same(local('audit'),records,'rebuild audit')
    branches = {role:local(role) for role in ('R','C')}
    report = fit.verify_pair(cp,P['state'],games,estimate,branches)
    same(local('report'),report,'paired math')
    need(estimate['status']=='UPDATE' and all(b['updates']==1 for b in branches.values()),'missing update')
    rec = receipt(request,auth,branches)
    same(local('receipt'),rec,'published receipt')
    return dict(receipt=key(rec),branches=rec['arms'],claim=claim,verified=key(report),updates=0),branches


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='op',required=True)
    for op,names in [('estimate','archive anchors pin draft'),('apply','archive draft pin grant dest'),
                     ('verify','archive dest grant'),('check','archive dest grant second anchors pin out')]:
        subp = sub.add_parser(op)
        for name in names.split():
            subp.add_argument(name,type=str if name in ('pin','grant') else Path)
    a = parser.parse_args()
    if a.op=='estimate':
        result = proposal(a.archive,read(a.anchors,a.pin),a.draft)
    elif a.op=='apply':
        result = apply(a.archive,a.draft,a.pin,a.grant,a.dest)
    else:
        result,branches = verify(a.archive,a.dest,a.grant)
        if a.op=='check':
            rec = read(a.dest/'receipt.json',result['receipt'])
            _,_,proof = window.review(a.second,'check',read(a.anchors,a.pin),rec,branches)
            save(a.out,proof)
            result = dict(status='CHECK_RECONSTRUCTED',audit=key(proof),receipt=result['receipt'],updates=0)
    sys.stdout.buffer.write(encode(result))


if __name__=='__main__':
    main()
