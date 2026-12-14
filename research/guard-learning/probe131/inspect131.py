"""Pure seal and receipt recheck, no run-controller import, archive or game installation required."""
import sys
from pathlib import Path
D=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(D/'source'),str(D/'code')]
from evidence import *
from journal import guard
import offline,project,build,spec122


def verify(d):
    request=sealed(d)
    inputs=read(d/'projection.json')
    for name,v in inputs['projected'].items():
        f=d/'origins'/name
        need(pin(f)==v['input'] and project.sources(name,f.read_text()).encode()==(d/'source'/name).read_bytes(),name)
    for name,v in inputs['copied'].items():need(pin(d/'source'/name)==v['input'],name)
    w=(d/'origins/watch.py').read_text()
    ref=(d/'origins/make.py').read_text()
    need((d/'source/watch.py').read_text()==(w[:w.index('def inspector(')]+w[w.index('def live('):w.index('def supervise(')]).rstrip()+'\n','watch projection')
    need((d/'source/make.py').read_text()==('from contract import key,read,need,sha\n'+ref[ref.index('def plan('):ref.index('def build(')]).rstrip()+'\n','plan projection')
    need(read(d/'build.json')['archives']==json.loads(encode(build.PACKS)) and
         inputs['source']==pin(d/'source.json') and inputs['engine']==pin(d/'engine.json'),'build inputs')
    need(inputs['host']==request['host']==read(d/'engine.json')['Probe'] and
         inputs['base127']==key(read(d/'source.json')['base']),'host / original')
    stats=offline.suite(d)
    need(pin(d/'offline.json')==key(stats),'preflight')
    need(not spec122.REVIEWED and key(spec122.draft(d))==DEPLOY,'native closed')
    refused=[]
    for x in request['order']:
        p=d/'plans'/x
        class Projection:
            def __truediv__(self,k):
                return (p if k in ('plan.json','jobs.json','permit.json','freeze.json') else d)/k
        try:spec122.check(Projection(),False,prelaunch=True)
        except ValueError as exc:
            need(str(exc)=='no independent native approval','unexpected preflight rejection '+str(exc))
            refused.append(x)
        else:raise ValueError('approval unexpectedly active')
        for k in ('plan','jobs','permit','freeze'):
            f=p/(k+'.json')
            need(f.read_bytes()==encode(read(f)),'canonical '+k)
    return dict(status='PENDING_REVIEW',request=key(request),sealed=request['tuples'],host=request['host'],
        images=request['imageByLabel'],observer=request['observer'],pe=read(d/'build.json')['metadata']['Probe.dll'],
        inventory=read(d/'inventory.json'),offline=key(stats),checks=stats['count']+len(refused),refusedWithoutExternal=refused,capturedGuards=stats['pressureRows'],
        projection=pin(d/'projection.json'),freshChildPreflight='approval-review-rejected',freshHandoff=False,
        attempts=0,nativeBoots=0,training=False,updates=0,enabled=False)


if __name__=='__main__':
    sys.addaudithook(guard)
    sys.stdout.buffer.write(encode(verify(D)))
