"""Offline checks only. Does not import the update worker."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from paircheck import read, parent, expected, need, checked, key, encode, readonly
from pair import clock, sample
from frozen import Refused


def run():
    cp = parent(read('code/scope'))
    def reject(fn):
        try:
            fn()
        except Refused:
            return
        raise AssertionError('wrongly accepted')
    reject(lambda: clock(2**63-2,0,0))
    reject(lambda: clock(279,2,0))
    reject(lambda: checked(encode(cp),cp['policy']))
    reject(lambda: sample(cp['model'],[],[True],279))
    start = cp['cursor']
    first = [clock(start,0,k) for k in range(3)]
    second = [clock(start,1,0)]
    need(sorted(second+first)==[start,start+1,start+2,start+4], 'interleaving')
    none = expected(cp,dict(next=start+6,feedback='SKIP'))
    need(none['model']==cp['policy'] and none['checkpoint']==key(dict(cp,cursor=start+6))
         and none['velocity']==cp['velocity'] and none['step']==cp['step'], 'no update')
    ev,u,g = sample(cp['model'],[],[],start)
    need(ev['index']==-1 and not any(g) and 0 < u < 1, 'empty')
    one,u,g = sample(cp['model'],[[.1,.1,.8,.5,.25,.2]],[True],start+1)
    need(one['index']==0 and one['probability']==1 and not any(g), 'forced')
    print('8/8 offline')


if __name__=='__main__':
    sys.addaudithook(readonly)
    run()
