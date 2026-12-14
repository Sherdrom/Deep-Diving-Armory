"""Admission and mutation checks. Never differentiate, even on a false acceptance."""
import sys,copy,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import whole as w, admission as a
from whole import digest,read,write,need,sha,Anchor

STATE='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
MODEL='845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6'
FORK='3d73f9a80a5b340c75ad89b6b9122948a94e02affbdfa206e87f48509157c6e9'


def negative(cp,anchor,doc,failures,archive):
    failures_seen=[]
    def reject(name,fn,*args):
        try:fn(*args)
        except ValueError as exc:failures_seen.append([name,str(exc)])
        else:raise AssertionError('accepted '+name)
    def locate(obj,path):
        for s in path.split('/'):obj=obj[int(s) if type(obj) is list else s]
        return obj
    for name,path,replacement in failures:
        altered=copy.deepcopy(doc)
        parent,k=path.rsplit('/',1) if '/' in path else (None,path)
        target=locate(altered,parent) if parent else altered
        if type(target) is list:k=int(k)
        if type(replacement) is dict:
            if 'delete' in replacement:del target[k]
            else:target[k]=locate(altered,replacement['copy'])
        else:target[k]=replacement
        reject(name,w.synthetic,cp,anchor,altered,w.INPUT)
    r=a.stored(archive/'episode.json',a.OLD_RECORD)
    s=a.stored(archive/'receipt.json',a.OLD_RECEIPT)
    need(s['status']=='PARTIAL' and not r['trainable'] and not s['trainingEligible'] and not r['verdict']['complete'],'old status')
    reject('112',a.admit,r,s)
    old=dict(r,trainable=True,verdict=dict(r['verdict'],complete=True))
    forged=dict(s,trainingEligible=True,status='PASS',record=digest(old))
    reject('relabel',a.admit,old,forged)
    reject('credential',a.admit,old,s)
    reject('fixture',a.admit,dict(old,episode='fixture-only-112',source='fixture-only'),
           dict(forged,episode='fixture-only-112',record=digest(dict(old,episode='fixture-only-112',source='fixture-only'))))
    fake=dict(schema='native-grant/1',state=anchor.state,policy=anchor.policy,start=anchor.start,entries=[])
    reject('self authorization',a.native,cp,anchor,fake,digest(fake))
    reject('wrong external state',Anchor('0'*64,anchor.policy,anchor.start).restore,cp)
    reject('wrong external cursor',Anchor(anchor.state,anchor.policy,175).restore,cp)
    need(len(failures_seen)==31,'case count')
    return failures_seen


if __name__=='__main__':
    p=Path(sys.argv[1])
    archive=Path(sys.argv[2])
    cp=read(p/'state.json')
    anchor=Anchor(STATE,MODEL,160)
    anchor.restore(cp)
    doc=read(p/'input.json')
    need(digest(doc)==w.INPUT and sha((p/'model.json').read_bytes())==MODEL,'inputs')
    fork=dict(cp,cursor=175,previous=STATE)
    tail=dict(doc,start=175,state=FORK,games=doc['games'][-2:])
    need(digest(fork)==FORK and digest(tail)==w.SKIP,'tail context')
    write(p/'fork.json',fork)
    write(p/'tail.json',tail)
    bad=negative(cp,anchor,doc,read(p/'mutations.json'),archive)
    write(p/'negatives.json',bad)
    print('reject',len(bad),bad,flush=True)
    for name in a.TESTS:
        v=a.fixture(archive,name,cp,anchor)
        write(p/(name+'.json'),v)
        print(v,flush=True)
