"""Test only. At an intentional deadline, explicitly switch to bounded wait4 before exit.
Production keeps every sample and rejects unknown identity without exceptions."""
from types import FunctionType, SimpleNamespace
import time, sys
from assemble import root,read,put,need,now
import small, watch


def run(t):
    w=read(t/'small/4/watch.json')
    need(w['mode']=='cutoff' and w['samples'][-1]['code']==-101 and w['fault']=='ValueError: unknown process'
         and w['exit']==124 and w['gone'] and w['waitPid']==w['pid'],'unexpected development history')
    # Only change the cadence of this one deterministic synthetic timer probe.
    # Never change how a sample is judged or reuse the wrapper for the live Probe.
    start=now()
    def sleep(dt):
        elapsed=now()-start
        time.sleep(max(dt,2.65-elapsed) if elapsed>2.1 else dt)
    fn=FunctionType(watch.supervise.__code__,dict(vars(watch),time=SimpleNamespace(sleep=sleep)))
    fn.__kwdefaults__=watch.supervise.__kwdefaults__
    case=FunctionType(small.small.__code__,dict(vars(small),supervise=fn))
    case(t,'cutoff')
    small.small(t,'normal')

if __name__=='__main__':
    run(root(sys.argv[1]))
