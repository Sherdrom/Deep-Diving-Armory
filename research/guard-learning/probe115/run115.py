"""Single new private batch. No resume or retry mode."""
import sys
from types import FunctionType
from build115 import HERE,FILES,KEY,RULE,root,read,sha,hashes,check,need,base,m
import batch
import verify115 as reader
import monitor115

def gate(t):
    p=t/'evidence'
    check(t)
    pre=read(p/'precheck.json')
    need(pre['verified'] and pre['entry']==sha(t/'tree/Probe.dll') and pre['fixtureAssembly']==sha(t/'bin/Flow.dll')
         and pre['groups']<=40 and pre['children']<=10 and len(pre['negative'])>=10 and
         pre['binaries']==hashes(t/'bin') and pre['host']==sha(t/'tree/Probe'),'preflight')
    for k,h in pre['source'].items():need(sha(p/k)==h,k)
    for k in FILES:need(sha(HERE/k)==sha(p/'source'/k),k)
    need(sha(p/'source/audit.py')==sha(HERE/'verify115.py') and (p/'entry.cs').read_text()==m.source(t),'reader or entry')
    job,=read(p/'jobs.json')
    need(job['episode']==KEY and job['lifeRule']==RULE and job['seed']==27255 and job['build']==read(p/'source.json')['dda'],'job')
    for k,h in zip(['testflow','testzero'],pre['receipts']):
        need(sha(p/k/'receipt.json')==h and reader.accept(p/k,True)['status']=='FIXTURE_ONLY','fixture integrity')
    need(pre['faults']==[reader.failed(p/'faults'/k,k) for k in ('early','pipe','withhold','hang')],'recovery evidence')
    return p

def invoke(t,args):
    env=dict(vars(batch),gate=gate,audit=reader,inspector=monitor115.inspector,supervise=monitor115.supervise)
    if args==['seal']:return FunctionType(batch.seal.__code__,env)(t)
    need(len(args)==2 and args[0]=='formal','phase')
    return FunctionType(batch.formal.__code__,env)(t,args[1])

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'python3 -B')
    invoke(root(sys.argv[1]),sys.argv[2:])
