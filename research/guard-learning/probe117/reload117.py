"""Read-only entry for both scopes and the archived 116 reload case. No executable or optimizer imports."""
import sys,hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'source' if (HERE/'source/release117.py').exists() else HERE))
from release117 import need,sha,read,E,RECEIPTS

def previous(base):
    need(sha(base/'receipt.json')==RECEIPTS[E] and
         sha(base/'source/review116.py')=='f47b93ccdaf41beb732818487d120e9e2bd088e7774f8526c06dd14f38ca056c','116 reader')
    sys.path.insert(0,str(base/'source'))
    import review116 as review
    p=base/'reload'
    sys.path.insert(0,str(p/'source'))
    import plan116
    plan116.bind(p,True)
    import verify115 as v
    sys.addaudithook(v.audit111.guard)
    p=v.Evidence(p)
    frozen=read(base/'freeze.json')
    for k,h in frozen['cases']['reload'].items():need(v.sha(p/k)==h,k)
    for k,h in frozen['fixed'].items():need(sha(base/k)==h,k)
    review.verify(p,'reload',v,plan116)
    obj=review.summary(base)
    v.old.compare_file(base/'receipt.json',obj)
    return review.encode(obj)

def check(base,fixture,portable):
    import plan116
    plan116.bind(base,fixture)
    import verify115 as v
    sys.addaudithook(v.audit111.guard)
    p=v.Evidence(base)
    if portable:
        transport=read(base/'transport.json')
        paths=sorted(str(f.relative_to(base)) for f in base.rglob('*.sb'))
        need(len(paths)==(8 if fixture else 28) and sorted(transport)==paths,'SB count')
        for name in paths:
            raw=(base/name).read_bytes()
            restored=(p/name).read_bytes()
            old=name.endswith('/isolation.sb') and 'small' in Path(name).parts
            need((b'$HOME/Library/' in raw)==(not old) and (b'/Users'+b'/') not in raw and (raw==restored)==old and
                 transport[name]==dict(transfer=sha(base/name),original=v.sha(p/name)),'SB transport '+name)
    obj=v.accept(p,fixture)
    v.compare_file(p/'receipt.json',obj)
    return v.encode(obj)

if __name__=='__main__':
    args=sys.argv[1:]
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'use -I -B')
    if args==['reload']:output=previous(Path.cwd())
    else:
        need(len(args)==2 and args[0] in ('fixture','native') and args[1] in ('portable','local'),'scope')
        output=check(Path.cwd(),args[0]=='fixture',args[1]=='portable')
    sys.stdout.buffer.write(output)
