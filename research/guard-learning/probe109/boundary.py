"""Identical boundary checks online and on the sealed journal. No launch imports."""
def require(cond,reason):
    if not cond: raise ValueError(reason)

def classify(row,exe,reaped):
    require(not row['children'] and row['ip']==0 and row['probe']==[1,0,0],'external isolation')
    path,state=row['exe'],row['state']
    if state=='absent' or state.startswith('Z') or state.startswith('E'):
        require(reaped and ((path is None and state=='absent') or
            (state.startswith('Z') and path=='<defunct>') or
            (state!='absent' and path in [exe,'('+exe.split('/')[-1]+')'])),'unconfirmed exit')
        return 'exited'
    require(path in (exe,'/usr/bin/sandbox-exec') and row['rssKiB']>0 and
            state[:1] in ('I','R','S','U','D'),'live identity')
    return 'live'

def verify_watch(w,exe):
    require(w['waitPid']==w['pid']>0 and w['gone'] and not w['fault'] and w['exit']==0 and
            w['elapsed']<=w['limit'] and w['maxRSSBytes']>0,'wait4')
    samples=w['samples']
    last=-1
    for i,s in enumerate(samples):
        require(last<s['t']<=w['elapsed'] and s['pid']==w['pid'] and
                s['kind']==classify(s,exe,i==len(samples)-1),'watch sample')
        last=s['t']
    require(any(s['kind']=='live' and s['exe']==exe for s in samples),'no owned live process')
