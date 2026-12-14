"""Offline seal only. The reviewer supplies the pair, parent, capture and audited input pins."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from paircheck import ROOT, read, key, sha, need, inspect_pair, package, parse, encode


def freeze(request):
    spec = read('code/scope')
    need(request['scope']==key(spec) and request['permission']=='one-native-pair-if-verified'
         and request['batch']==spec['batch'] and request['plan']==spec['pins']['plan']
         and request['origin']==str(ROOT) and request['maxUpdates']==1
         and request['binding']==spec['pins']['bindings'] and request['step']==spec['step']+1, 'scope')
    need(set(p.name for p in ROOT.iterdir())=={'code','deps','verify.sh'},'not a fresh root')
    code = {str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in sorted(ROOT.rglob('*')) if p.is_file()}
    design = dict(request,fixed=code)
    package(design)
    _,audit,proof,_ = inspect_pair(design)
    need(key(audit)==design['audit'] and key(proof)==design['proof']
         and key(proof['full']['gradient'])==design['gradient'],'different preflight')
    with (ROOT/'design.json').open('xb') as f:
        f.write(encode(design))
    print(key(design))


if __name__=='__main__':
    freeze(parse(Path(sys.argv[1]).read_bytes()))
