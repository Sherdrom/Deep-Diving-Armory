"""Manual transitions, isolated test domain only. Never uses a native pair or a gradient."""
import copy
import sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import resume
import bridge as b


def pack(p,blobs):
    with ZipFile(p,'x') as z:
        for k,v in sorted(blobs.items()):
            z.writestr(ZipInfo(k),v,compress_type=ZIP_DEFLATED)
    return dict(file=p.name,sha256=b.sha(p.read_bytes()))


def example(store,out,index,prev=None):
    files,tree=b.base(store)
    if prev is None:
        cp=tree['links'][-1]['state']
        req=[]
        source=dict(file='probe128-pass-20261214-27RESgwW.zip',sha256=b.BASE,path='evidence/dry')
        counts=b.canon(files['dry/receipt.json'])['retirement']['counts']
    else:
        f=prev/'evidence/dry'
        cp=b.get(prev/'evidence/chain/state.json')
        req=b.get(prev/'evidence/source/review.json')['request']['pairs']
        source=dict(pack(store/f'fixture-capture-{index-1}.zip',
                         {'flow/'+str(p.relative_to(f)):p.read_bytes() for p in f.rglob('*') if p.is_file()}),path='flow')
        counts=b.get(f/'receipt.json')['retirement']['counts']
    # Hand-set a single output coordinate; no data-dependent score, estimation or training call.
    child=copy.deepcopy(cp)
    step=cp['step']+1
    v=[0.0]*64
    v[-index]=0.125 if index%2 else -0.125
    model=child['model']
    model['theta'][-index]+=0.03 if index%2 else -0.03
    model.update(parent=cp['policy'],step=step)
    child.update(step=step,cursor=cp['cursor']+2*max(counts),previous=b.key(cp),policy=b.key(model),velocity=v)
    paths=dict(model=f'm/models/model-{step}.json',state=f'm/state-{step}.json',
               proof='proof/optimizer-proof.json',receipt='opaque/receipt.json')
    update=dict(pack(store/f'fixture-update-{index}.zip',{'fixture-only':b'hand written\n',
              paths['model']:b.encode(model),paths['state']:b.encode(child),
              paths['proof']:b.encode({'handwritten':index,'previous':b.key(cp)}),
              paths['receipt']:b.encode({'isolated':True,'example':index})}),paths=paths)
    request=dict(scope='fixture',batch=f'fixture-pair-{index}',episodes=[f'fixture-ex{index}-{k}' for k in b.KEYS],
                 pairs=req+[dict(capture=source,update=update)])
    rev,tree,o=b.draft(store,request,resume.code())
    b.save(out/f'request{index}.json',request)
    b.save(out/f'review{index}.json',rev)
    print(b.key(rev))


if __name__=='__main__':
    t=Path(sys.argv[1])
    example(t/'store',t,int(sys.argv[2]),Path(sys.argv[3]) if len(sys.argv)==4 else None)
