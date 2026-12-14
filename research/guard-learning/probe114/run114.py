"""Use the unchanged bounded 112 scheduler and 111 hard deadline. One new key only."""
import sys
from types import FunctionType
from make114 import a,root,HERE,FILES,base,KEY,RULE,pinned,need,sha,read,source,fixture_source
import batch
import reader114 as reader

def gate(t):
    p=t/'evidence'
    pinned(t)
    pre=read(p/'precheck.json')
    need(pre['verified'] and pre['entry']==sha(t/'tree/Probe.dll') and pre['fixtureAssembly']==sha(t/'bin/Flow.dll')
         and pre['groups']<=40 and pre['children']<=10 and len(pre['negative'])>=10,'precheck')
    for name,h in pre['source'].items():need(sha(p/name)==h,name)
    for k in FILES:need(sha(HERE/k)==sha(p/'source'/k),k)
    need(sha(p/'source/audit.py')==sha(HERE/'reader114.py'),'packaged reader')
    job,=read(p/'jobs.json')
    need(job['episode']==KEY and job['lifeRule']==RULE and job['seed']==27255 and job['build']==read(p/'source.json')['dda'],'one job')
    src=source(t)
    need((p/'entry.cs').read_text()==src and (p/'Fixture.cs').read_text()==fixture_source(src),'entry')
    reader.prior.edges(p)
    for k,h in zip(['testflow','testzero'],pre['receipts']):
        need(sha(p/k/'receipt.json')==h and reader.accept(p/k,True)['status']=='FIXTURE_ONLY','fixture')
    return p

def invoke(t,args):
    env=dict(vars(batch),gate=gate,audit=reader)
    if args==['seal']:return FunctionType(batch.seal.__code__,env)(t)
    need(len(args)==2 and args[0]=='formal','phase')
    return FunctionType(batch.formal.__code__,env)(t,args[1])

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'python3 -B')
    invoke(root(sys.argv[1]),sys.argv[2:])
