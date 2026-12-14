"""Small hand-authored clocks and control failures. No simulated world or native IDs."""
from copy import deepcopy
from frozen import PARENT, Refused, encode, key, require, sha
from intake import GEOM, read_pair
from pair import TOY, binding, clock, frozen_streams, merge, sample

HEADER=dict(namespace=TOY,parent=PARENT,batch='toy-both',jobs=['toy-left','toy-right'],start=229)


def slot(cp,i):
    h=HEADER
    name=h['jobs'][i]
    ids=[11,22,33]
    pid=20+i
    e,r=[],[]
    def event(t,kind,**data):
        e.append(dict(tick=t,worlds=200+t,pid=pid,kind=kind,game=name,data=data))
    def put(t,channel,**data):
        r.append(dict(frame=t,ordinal=len(r)+1,episode=name,channel=channel,data=data))
    event(0,'boot',fixture=True)
    event(0,'binding',episode=name,slot=i,batch=h['batch'],cursor=229,**dict(policy=PARENT['model'],state=PARENT['state']))
    event(0,'stage',ids=ids,round=0,physics=1,**{'global':2})
    event(0,'life_start',episode=name,ids=ids,mode='no-manager',rule='n8-single-life/1')
    put(0,'starts',ids=ids[:2],episode=name)
    refs=[]
    deaths={}
    count=0
    for t in range(31):
        if (not i and t==2) or (i and t==30):
            j=2 if i else 0
            mark=dict(tick=t,slot=j,id=ids[j])
            event(t,'life_end',same=True,key=mark,cause=None,killer=None,state=dict(id=ids[j],hull=4,captured=False,dead=True,down=True,lastattacker=0))
            refs.append(mark)
            deaths[j]=True
        if not i and t in (1,3):
            s='h'+str(count)
            c=clock(229,i,count)
            rows=[[1,1,1,.5,1.,.4],[.5,1,0,1.,0,.6]]
            legal=[41,44]
            part=dict(game=name,frame=t,seat=s,seq=1,call=1)
            packet=dict(version='route-descriptor/1',rows=[dict(id=a,values=x) for a,x in zip(legal,rows)])
            wire=encode(dict(context=dict(part,origin=4,geometry=GEOM,opening='dda-duty-27255',legal=legal),
                             packet=packet)).decode().strip()
            token=dict(part,binding=sha(wire.encode()))
            mask=[True]*2
            ev,u,_=sample(cp['model'],rows,mask,c)
            goal=legal[ev['index']]
            event(t,'life_request',slot=count,id=ids[count],seq=1)
            event(t,'reserved',batch=h['batch'],counter=c,k=count,slot=i,ticket=token)
            event(t,'neural',ticket=token,policy=PARENT['model'],counter=c,maskHash=sha(encode(mask).rstrip()),
                  evaluation=ev,index=ev['index'],target=goal,probability=ev['probability'],draw=u)
            event(t,'choice',n=count+1,ticket=token,index=ev['index'],target=goal,policy=PARENT['model'])
            put(t,'enter',seat=s,call=1,origin=4)
            put(t,'before',seat=s,previous=None)
            put(t,'route_inputs',wire=wire,binding=token['binding'])
            put(t,'ranks',episode=name,seat=s,frame=t,seq=1,id=ids[count],previousSeq=None,legal=legal,
                pick=dict(actual=goal),room=4)
            put(t,'execution',seat=s,seq=1,goal=goal,origin=4,legal=legal)
            put(t,'return',seat=s,call=1,target=goal)
            if count:
                put(t,'seek_enter',seat=s,goal=goal,active=1,origin=4)
                for k in ('callback','callback_return','seek_return'):
                    put(t,k,seat=s,seq=1,goal=goal)
            put(t,'actions',episode=name,actor=s,seq=1,origin=4,target=goal,start=t,end=t,requests=count,
                issued=t if count else None,legal=legal,previousSeq=None,reason='fixture',outcome='interrupted')
            count+=1
        positions=[dict(id=a,x=0,y=0,hull=4) for j,a in enumerate(ids) if j not in deaths]
        event(t,'life_motion',positions=positions,refs=refs[:])
        if t%30==0:
            states=[dict(id=p['id'],hull=4,dead=False,captured=False,down=p['id']==33 and t==30,
                         lastattacker=22 if p['id']==33 and t==30 else 0) for p in positions]
            raw=['DDARAID removed=False entrantVitalityLoss=0 '+' '.join(str(k)+'='+str(v) for k,v in d.items()) for d in states]
            event(t,'life_sample',positions=[dict(position=p,state=s,loss=0,removed=False) for p,s in zip(positions,states)],
                  refs=refs[:],raw=raw,bodies=1,round=t/60,physics=1+t/60,**{'global':2+t/60})
    event(30,'life_endpoint',win=not i,terminal=True,states=states,refs=refs,decisions=count)
    put(30,'closure',episode=name,end=30,sampled=30,counts=dict(h0=1-i,h1=1-i),lost=False,fallbacks=0)
    put(30,'senses')
    put(30,'positions')
    source=dict(slot=i,episode=name,pid=pid,actors=ids,batch=h['batch'],parent=PARENT,scope=TOY,status='PASS',
                authorized=False,updates=0,at90=dict(ticks=30,win=not i),count=count)
    return source,e,r


def suite(cp,tape,runs):
    raw=[slot(cp,1),slot(cp,0)]
    good=packed(raw)
    b=good['batch']
    require(b['counts']==[2,0] and b['denominator']==2 and b['used']==[229,231] and b['skipped']==[230,232]
            and b['gradient']==[v/2 for v in b['episodes'][0]['signed']]
            and [x['terminal']['reward'] for x in b['episodes']]==[1,-1],'toy positive')
    trial=tape['trials'][0]
    h=trial['header']
    journal=runs['0A'][0]
    ok=frozen_streams(trial,journal)
    failures={}
    def refuse(name,reason,fn):
        try:
            fn()
        except Refused as err:
            require(err.args[0]==reason,'wrong reason',name,reason,err.args)
            failures[name]=reason
            return
        raise Refused('not refused',name)
    def bad(name,reason,edit):
        v=deepcopy(ok)
        edit(v)
        refuse(name,reason,lambda:merge(cp,h,v))
    def change(e,k,v):
        e[k]=v
    bad('missing','missing slot',lambda x:x.pop())
    bad('repeated slot','duplicate slot',lambda x:change(x[1],'slot',0))
    bad('foreign batch','cross batch',lambda x:change(x[0],'header',dict(h,batch='other')))
    bad('foreign game','job',lambda x:change(x[0],'job',h['jobs'][1]))
    bad('no endpoint','missing terminal',lambda x:x[0]['items'].pop())
    bad('more than one reward','after terminal',lambda x:x[0]['items'].append(x[0]['items'][-1]))
    bad('not consumed','unconsumed',lambda x:change(x[0]['items'][0][0],'consumed',False))
    bad('wrong parity','stripe',lambda x:change(x[0]['items'][0][0],'counter',230))
    bad('duplicate ticket','duplicate ticket',lambda x:change(x[0]['items'][1][0],'ticket',x[0]['items'][0][0]['ticket']))
    bad('wrong binding','ticket',lambda x:change(x[0]['items'][0][0],'ticket','X'))
    bad('draw','draw',lambda x:change(x[0]['items'][0][1],'draw',0))
    refuse('parent','parent',lambda:merge(cp,dict(h,parent={}),ok))
    refuse('interrupted','interrupted',lambda:frozen_streams(trial,journal[:2]))
    refuse('counter limit','counter overflow',lambda:clock(2**63-2,0,0))
    def mutate(name,reason,edit):
        x=deepcopy(raw)
        edit(*x[1])
        refuse(name,reason,lambda:read_pair(cp,HEADER,x))
    mutate('no reserve','missing reservation',lambda s,e,r:e.remove(next(x for x in e if x['kind']=='reserved')))
    mutate('pid','same process',lambda s,e,r:change(s,'pid',21))
    mutate('sign','signed terminal',lambda s,e,r:change(s['at90'],'win',False))
    mutate('dead actor','request actor',lambda s,e,r:change([x for x in e if x['kind']=='life_request'][1]['data'],'slot',0))
    mutate('dropped clock','event tick',lambda s,e,r:e.remove(next(x for x in e if x['kind']=='life_motion' and x['tick']==6)))
    return dict(toy=key(good),toyBatch=b,toySource=raw,first=b['next'],rejected=failures)


def packed(raw):
    """Exercise the same member picker, never set the accepted scope on synthetic evidence."""
    from io import BytesIO
    from zipfile import ZipFile, ZipInfo
    from intake import unpack
    buf=BytesIO()
    groups=[]
    with ZipFile(buf,'w') as out:
        def put(path,b):
            out.writestr(ZipInfo(path),b)
            return dict(path=path,sha256=sha(b))
        for source,ev,rr in raw:
            root=str(source['slot'])+'/'
            result=dict(pid=source['pid'],episode=source['episode'],verdict=dict(source['at90'],complete=True),
                        binding=ev[1]['data'],trainingEligible=True,authorized=False,updates=0,fixture=True)
            rec=put(root+'round1.json',encode(result))
            ticket=dict(status='PASS',pid=source['pid'],activeTablesEmpty=True,authorized=False,updates=0,
                        episodes=[dict(game=source['episode'],record=rec['sha256'])],fixture=True)
            group=dict(source=source,receipt=put(root+'receipt.json',encode(ticket)),round=rec,
                       events=put(root+'events.jsonl',b''.join(map(encode,ev))),
                       runtime=put(root+'runtime.jsonl',b''.join(map(encode,rr))))
            for k in ('route_inputs','ranks','actions','closure'):
                group[k]=put(root+k+'.jsonl',b''.join(encode(r['data']) for r in rr if r['channel']==k))
            groups.append(group)
        receipt=put('receipt.json',encode(dict(status='PASS',technicalPass=True,accepted=2,training=False,
                    authorized=False,updates=0,fixture=True,units=[dict(receipt=g['receipt']['sha256']) for g in groups])))
    data=buf.getvalue()
    manifest=encode(dict(schema='pair-review/129',zip=sha(data),plan=HEADER,slots=groups,receipt=receipt))
    return unpack(data,manifest,sha(manifest),HEADER)
