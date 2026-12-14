"""Read-only entry for both scopes. No executable or optimizer imports."""
import sys,hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'source' if (HERE/'source/release119.py').exists() else HERE))
from release119 import need,sha,read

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
    if not fixture:
        freeze=sha(base/'freeze.json')
        need(read(base/'spent.json')==dict(plan=plan116.B.pin,freeze=freeze,
             marker=hashlib.sha256((freeze+'\n').encode()).hexdigest(),attempts=1,retries=0),'exclusive start')
    obj=v.accept(p,fixture)
    v.compare_file(p/'receipt.json',obj)
    return v.encode(obj)

if __name__=='__main__':
    args=sys.argv[1:]
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'use -I -B')
    need(len(args)==2 and args[0] in ('fixture','native') and args[1] in ('portable','local'),'scope')
    output=check(Path.cwd(),args[0]=='fixture',args[1]=='portable')
    sys.stdout.buffer.write(output)
