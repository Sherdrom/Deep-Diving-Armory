"""Read-only validation of the release barrier and frozen R114 quality contract."""
from pathlib import Path
from types import FunctionType
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'probe114'))
import reader114 as old
from reader114 import need,read,rows,sha,encode,digest,Evidence,prepare,proof,audit111
KEY='p115-27255-01'
TEST='fixture-only-115'
RULE=old.RULE

def tail(folder,game,pid,fixture):
    events=rows(folder/'events.jsonl')
    raw=rows(folder/'runtime.jsonl')
    need(events and raw and all((folder/name).read_bytes().endswith(b'\n') for name in ('events.jsonl','runtime.jsonl')),'unfinished journal')
    kinds=[e['kind'] for e in events]
    need(kinds[:2]==['boot','binding'] and kinds[-2:]==['clear','done'] and
         all(kinds.count(k)==1 for k in ('boot','binding','stage','clear','done')) and
         kinds.count('life_endpoint')+kinds.count('endpoint')==1 and 'fault' not in kinds,'managed tail')
    boot=events[0]['data']
    need((boot.get('fixture') is True if fixture else 'fixture' not in boot) and
         events[1]['data']==dict(episode=game,cursor=160,policy=proof.MODEL,state=proof.STATE) and
         all(e['pid']==pid and e['game']==('' if j<kinds.index('load') else game) for j,e in enumerate(events)),'tail identity')
    clear,done=events[-2:]
    end,=[e for e in events if e['kind'] in ('life_endpoint','endpoint')]
    need(not any(clear['data'][k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split())
         and done['data']['dev'] is False and end['data']['terminal'] is True and end['tick']==clear['tick']==done['tick']
         and 0<done['tick']<=5400 and done['data']['worlds']==done['worlds'] and
         done['data']['policy']==proof.MODEL and done['data']['cursor']==160+kinds.count('choice')==160+kinds.count('neural')
         and end['data']['decisions']==kinds.count('neural'),'clear or done')
    need([x['channel'] for x in raw[-3:]]==['closure','senses','positions'] and
         all(x['episode']==game and x['ordinal']==j for j,x in enumerate(raw,1)) and
         raw[-3]['data']['end']==raw[-3]['data']['sampled']==done['tick'] and
         not raw[-3]['data']['lost'] and not raw[-3]['data']['fallbacks'],'journal tail')
    return dict(events=sha(folder/'events.jsonl'),runtime=sha(folder/'runtime.jsonl'),boot=boot['entry'],
                clear=len(events)-1,done=len(events),end=done['tick'],cursor=done['data']['cursor'],rows=len(raw))

def attest(fields,w,game,summary):
    need(len(fields)==10,'offer width')
    pid,parent,key,nonce,stamp,cold,hard,ev,raw,rc=fields
    need((pid,parent,key,nonce)==(str(w['pid']),str(w['owner']),game,w['nonce']),'offer identity')
    need(abs(float(cold)-w['cold'])<1e-6 and abs(float(hard)-w['hard'])<1e-6 and
         w['stageSend']<=float(stamp)<w['hard'],'offer deadline')
    need((ev,raw,rc)==(summary['events'],summary['runtime'],'0'),'capture commitment')
    return float(stamp)

def live(s,w,exe):
    need(s['code']==0 and s['pid']==w['pid'] and s['parent']==w['owner'] and s['birth']==w['birth']>0 and
         s['state'] in (2,3) and s['exe']==exe and s['fds']>0 and s['children']==s['ip']==0,'last live identity')

def handoff(w,exe,game,summary,tape):
    need([x['kind'] for x in tape]==['challenge','offer','validated','last','release','ack'],'handoff sequence')
    ch,offer,validated,last,release,ack=[x['data'] for x in tape]
    need(ch==dict(game=game,nonce=w['nonce'],owner=w['owner'],started=w['started'],exe=exe,cold=w['cold'],hard=w['hard'])
         and re.fullmatch('[0-9a-f]{64}',ch['nonce']) and w['owner']!=w['pid'] and
         w['started']<=float(w['ready'][1])<=w['stageSend']<=w['started']+w['staged']<w['cold']<w['hard'],'challenge')
    at=attest(offer,w,game,summary)
    after=attest(ack,w,game,summary)
    need(validated['summary']==summary and validated['at']>=at,'tail digest')
    need(last==dict(index=len(w['samples']),sample=w['samples'][-1]) and last['sample']['kind']=='live','final observation')
    live(last['sample'],w,exe)
    need(len(w['samples'])>=2 and w['samples'][-2]['at']<=validated['at']<last['sample']['at']<=release['at']
         and release==dict(at=release['at'],pid=w['pid'],birth=w['birth'],nonce=w['nonce'],index=last['index'])
         and release['at']<=after<=w['started']+w['elapsed']<w['hard'] and
         w['started']+w['elapsed']-release['at']<=5.1,'release order')
    audit111.watch(w,exe)
    return dict(challenge=w['nonce'],samples=last['index'],offered=at,lastLive=last['sample']['at'],
                released=release['at'],acknowledged=after,wait=w['started']+w['elapsed'],tail=summary)

def validate(d,w,game,fixture):
    intent=read(d/'intent.json')
    summary=tail(d,game,w['pid'],fixture)
    need(summary['boot']==intent['entry'],'boot digest')
    h=handoff(w,intent['exe'],game,summary,rows(d/'handoff.jsonl'))
    need(w['after']['code']==1 and w['deleted'] and not w.get('storageFault') and not (d/'errors.jsonl').exists(),'recovery')
    return h

def failed(d,mode):
    w=read(d/'watch.json')
    errors=rows(d/'errors.jsonl')
    need(w['fault']==errors[0]['data']['detail'] and errors[0]['kind']=='first'
         and w['pid']==w['waitPid'] and w['after']['code']==1 and w['gone'] and w['deleted']
         and w['reapedAt']<w['started']+w['limit'],'failed recovery')
    tape=rows(d/'handoff.jsonl')
    names=[x['kind'] for x in tape]
    need('ack' not in names and ('release' in names)==(mode=='hang') and
         ('offer' in names)==(mode!='early') and w['exit']==dict(early=0,pipe=125,withhold=124,hang=-9)[mode],'failure path')
    if mode=='hang':need(errors[1]['kind']=='signal' and errors[1]['data']['signal']=='KILL','signal evidence')
    try:validate(d,w,TEST,True)
    except ValueError as e:reason=str(e)
    else:raise ValueError('bad handoff accepted')
    return dict(mode=mode,exit=w['exit'],fault=w['fault'],rejected=reason,recovered=True)

def inputs(p,fixture):
    d,w,finish,job,ref=legacy_inputs(p,fixture)
    validate(d,w,job['episode'],fixture)
    if not fixture:
        pre=read(p/'precheck.json')
        need(pre['faults']==[failed(p/'faults'/k,k) for k in ('early','pipe','withhold','hang')],'failure evidence')
        need(len({w['nonce'],*[read(p/k/'fixture/watch.json')['nonce'] for k in ('testflow','testzero')],
                  *[read(p/'faults'/k/'watch.json')['nonce'] for k in ('early','pipe','withhold','hang')]})==7,'reuse')
        need(sha(p/'source/verify115.py')==sha(p/'source/audit.py') and pre['host']==read(p/'engine.json')['Probe']
             and all(read(p/k/'engine.json')['Probe']==pre['host'] for k in ('testflow','testzero')),'host pin')
    return d,w,finish,job,ref

# Scope the new identity and the additional gate to fresh function globals.
# The old validator, full event decoder, receipt builder and authorization table are immutable.
scope=dict(vars(old),KEY=KEY,TEST=TEST)
legacy_inputs=FunctionType(old.check_inputs.__code__,scope)
scope['check_inputs']=inputs
for fn in (old.compute,old.products,old.issue,old.accept):
    scope[fn.__name__]=FunctionType(fn.__code__,scope)
issue,accept=scope['issue'],scope['accept']

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1:] in ([],['fixture']),'offline')
    sys.addaudithook(audit111.guard)
    sys.stdout.buffer.write(encode(accept(Evidence.cwd(),bool(sys.argv[1:]))))
