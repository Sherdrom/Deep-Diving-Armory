"""Copy only a preapproved immutable run plan into a private prepared evidence root."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import plan116 as plans
from plan116 import need,read,sha

INPUTS=('jobs.json','plan.json','parent.json','state.json','policy.json')

def stage(src,p,pin,*,fixture=False):
    # Both authorities must agree. No write or executable imports from src before approval.
    need(pin==sha((src/'plan.json').read_bytes()),'external plan pin')
    bound=plans.bind(src,fixture)
    need(p.resolve()==p and p.is_dir() and not any((p/k).exists() for k in
         ('freeze.json','STOP','27255','fixture','plan.json','parent.json')),'closed stage')
    old,=read(p/'jobs.json')
    job,=read(src/'jobs.json')
    need(dict(old,episode=job['episode'])==job and job['build']==read(p/'source.json')['dda'],'prepared job')
    # Only regular files inside the private template can be replaced.
    for name in INPUTS:
        path=p/name
        need(not path.is_symlink() and (not path.exists() or path.is_file() and path.stat().st_nlink==1),name)
        data=(src/name).read_bytes()
        need(sha(data)==getattr(bound,{'plan.json':'pin','policy.json':'model','state.json':'state','jobs.json':'job'}[name])
             if name!='parent.json' else sha(data)==plans.ANCHOR,'stage '+name)
        path.write_bytes(data)
    plans.check(p,fixture)
    return bound

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__ and len(sys.argv)==5 and sys.argv[1]=='stage',
         'stage APPROVED_INPUT_DIR PRIVATE_EVIDENCE_DIR PLAN_SHA')
    print(stage(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4]).pin)
