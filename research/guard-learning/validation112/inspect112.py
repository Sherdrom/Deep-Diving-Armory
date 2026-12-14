"""Report integrity + compare already-computed JSON vectors. Never calls an engine or optimizer."""
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from vectors import TOL,VERSION,parse,need,sha


def first_difference(a,b,path='$'):
    if type(a) is dict and type(b) is dict:
        if set(a)!=set(b):
            return dict(path=path,missing=sorted(set(a)-set(b)),extra=sorted(set(b)-set(a)))
        for key in sorted(a):
            diff=first_difference(a[key],b[key],path+'.'+key)
            if diff is not None:
                return diff
        return None
    if type(a) is list and type(b) is list:
        if len(a)!=len(b):
            return dict(path=path,length=[len(a),len(b)])
        for i,(x,y) in enumerate(zip(a,b)):
            diff=first_difference(x,y,path+'['+str(i)+']')
            if diff is not None:
                return diff
        return None
    if type(a) is float and type(b) in (int,float) and math.isfinite(b) and abs(a-b)<=TOL:
        return None
    if type(a)==type(b) and a==b:
        return None
    return dict(path=path,expected=a,actual=b)


def inspect(p,candidate=None):
    def get(k):
        return parse((p/k).read_bytes())
    receipt=get('receipt.json')
    for name,h in receipt['files'].items():
        need(Path(name).name==name and sha((p/name).read_bytes())==h,'evidence hash '+name)
    design=get('design.json')
    for name,h in design['code'].items():
        need(Path(name).name==name and sha((p/name).read_bytes())==h,'source hash '+name)
    need(receipt['decision']=='PASS_SYNTHETIC_ONLY' and receipt['version']==VERSION and
         receipt['trainingAuthorized'] is False and receipt['optimizerApplied'] is False,'scope')
    primary=get('expected.json')
    numbers=get('numeric.json')
    need(first_difference(primary,get('independent.json')) is None,'batch comparison')
    need(first_difference(get('components.json'),numbers['components']) is None,'request comparison')
    need(len(numbers['difference'])==len(primary['full']['gradient'])==64 and
         max(abs(a-b) for a,b in zip(numbers['difference'],primary['full']['gradient']))<1e-8,'central')
    need(primary['full']['next']==179 and primary['noSignal']['feedback']=='SKIP_NO_SIGNAL' and
         not any(primary['noSignal']['gradient']),'cursor or skip')
    negatives=get('negatives.json')
    need(len(negatives)==24 and all(a['expected']==a['actual'] for a in negatives),'rejections')
    if candidate is not None:
        diff=first_difference(primary,parse(candidate.read_bytes()))
        need(diff is None,'first mismatch '+str(diff))
        print('external vectors match the sealed synthetic reference')
    print(receipt['decision'], 'cursor',primary['full']['next'],'max finite difference error',receipt['centralMax'])
    print('receipt SHA256',sha((p/'receipt.json').read_bytes()))


if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser()
    a.add_argument('folder',type=Path,nargs='?',default=Path(__file__).resolve().parent)
    a.add_argument('--candidate',type=Path,help='compare supplied expected.json-shaped data only')
    ns=a.parse_args()
    inspect(ns.folder,ns.candidate)
