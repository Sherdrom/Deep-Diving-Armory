"""One .NET-only child, no gameplay. Fail closed before registration."""
import copy, json, os, shutil, subprocess, sys
from pathlib import Path
from build import root,read,put,need,sha,b
from proof import load,fixtures,compare
from watch import reap_until,live


def requests(p):
    def make(wire,reset):
        c=json.loads(wire)['context']
        return dict(wire=wire,reset=reset,**{k:c[k] for k in ('game','seat','seq','frame','origin','legal')})
    def case(seat,frame,seq,call,n,reset=False):
        ids=list(range(3,n+3))
        c=dict(game='restart',opening='unit',geometry='test',seat=seat,frame=frame,seq=seq,call=call,origin=1,legal=ids)
        packet=dict(version='route-descriptor/1',rows=[dict(id=i,values=[.3,.8,1.,.5,1.,.6]) for i in ids])
        return make(json.dumps(dict(context=c,packet=packet),separators=(',',':')),reset)
    first=case('h0',1,1,1,0,True)
    return [make(v['wire'],True) for v in read(p/'prefix.json')]+[first,case('h1',2,1,1,1),
            case('h0',3,1,2,3),case('h1',4,2,2,2),first]


def negatives(p):
    res=read(p/'cases.json')['responses'][0]
    packet=read(p/'prefix.json')[0]
    models=load(p)
    bad={}
    def reject(key,fn,*args):
        try:fn(*args)
        except ValueError as e:bad[key]=str(e)
        else:raise AssertionError(key)
    for key,changes in [('counter',dict(counter=161)),('draw',dict(draw=0)),('chance',dict(probability=0)),
        ('index',dict(index=-1)),('ticket',dict(ticket=dict(res['ticket'],seat='h1'))),
        ('mask',dict(maskHash='a'*64)),('model',dict(policy='b'*64))]:
        reject(key,compare,packet,dict(res,**changes),160,models)
    other=copy.deepcopy(res)
    other['evaluation']['probabilities'][0]+=.1
    reject('distribution',compare,packet,other,160,models)
    clock=[0.]
    def pause(dt):clock[0]+=dt
    need(not reap_until(lambda:False,.03,lambda:clock[0],pause) and .03<=clock[0]<.05,'finite wait')
    good=dict(code=0,pid=2,parent=1,birth=4,exe='/x',state=2,ip=0,children=0,fds=2)
    for k,v in [('pid',9),('parent',9),('birth',9),('exe','?'),('state',5),('ip',1),('children',1),('fds',0)]:
        reject(k,live,dict(good,**{k:v}),2,1,'/x',4)
    return dict(negative=bad,syntheticReapDeadline=clock[0])


def run(t):
    p=t/'evidence'
    wire=t/'wire'
    wire.mkdir()
    for f in ['state.json','policy.json','original.json']:shutil.copyfile(p/f,wire/f)
    shutil.copyfile(p/'original.json',p/'probe109/policy.json')
    req=requests(p)
    env=dict(HOME=str(wire),TMPDIR=str(wire),DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
             DOTNET_NOLOGO='1',PATH='/usr/bin:/bin')
    result=subprocess.run([b.old.DOTNET,t/'bin/Wire.dll'],cwd=wire,env=env,check=True,capture_output=True,
        input=b''.join((json.dumps(q)+'\n').encode() for q in req),timeout=10)
    need(not result.stderr,'wire diagnostics')
    put(p/'cases.json',dict(requests=req,responses=list(map(json.loads,result.stdout.splitlines())),assembly=sha(t/'bin/Wire.dll')))
    rows=fixtures(p)
    neg=negatives(p)
    put(p/'fixture-report.json',dict(neg,rows=rows))
    print('calls',[(r['seat'],r['counter'],r['index'],r['zeroIndex']) for r in rows],neg)
if __name__=='__main__':run(root(sys.argv[1]))
