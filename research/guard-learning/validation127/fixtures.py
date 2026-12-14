"""Handwritten event fragments, not replayed games. T=30 for all examples."""
from copy import deepcopy
from evidence import SEATS, Fault, need, raw, sha, digest


# t, seat, event. A number in pick specifies K. Terminal is the first success at 30.
A=(1,0,'pick2')
F=(2,0,'send')
C=(8,0,'close')
GOOD={
 'no_tickets':([],[],[]),
 'delayed':([A,F,C],[[1,2]],[[2,8]]),
 'not_sent':([A,C],[[1,2]],[]),
 'same_frame':([A,F,(2,0,'close')],[[1,2]],[]),
 'last_tick':([(30,0,'pick2'),(30,0,'send'),(30,0,'cut')],[],[]),
 'same_seq':([A,(1,1,'pick3'),F,(3,1,'send'),C,(12,1,'close')],[[1,2]],[[2,12]]),
 'reenter':([A,F,(3,0,'cached'),(4,0,'send'),C],[[1,2]],[[2,8]]),
 'restored':([A,F,C,(10,0,'restore'),(15,0,'close')],[[1,2]],[[2,8],[10,15]]),
 'adjacent':([A,F,C,(8,0,'pick3'),(8,0,'send'),(30,0,'cut')],[[1,2],[8,9]],[[2,30]]),
 'empty_forced':([(1,0,'pick0'),(4,0,'pick1'),(6,0,'send'),C],[],[[6,8]]),
 'tied_gaps':([(10,0,'pick2'),(10,0,'send'),(20,0,'close')],[[10,11]],[[10,20]])
}
BAD=[
 ('delayed','callback','seat','h1','callback'),
 ('same_seq','actions','actor','h0','close'),
 ('delayed','actions','issued',1,'dispatch'),
 ('not_sent','actions','issued',2,'dispatch'),
 ('delayed','enter','episode','foreign','runtime owner'),
 ('delayed','route_inputs','binding','wrong','wire'),
 ('delayed','ranks','id',12,'request'),
 ('delayed','callback_return','seq',2,'callback'),
 ('delayed','return','frame',0,'time order'),
 ('restored','seek_enter','goal',999,'seek owner'),
 ('adjacent','before','previous',None,'missing receipt'),
 ('delayed','closure','lost',True,'incomplete runtime'),
 ('delayed','execution','seq',7,'execution owner')
]


def inputs(name):
    game='synthetic-'+name
    ids=[11,12,13]
    E,R={},{}
    def emit(k,t,**d):
        E[len(E)+1]=dict(kind=k,tick=t,data=d)
    def put(channel,**d):
        n=len(R)+1
        R[n]=dict(channel=channel,frame=t,episode=game,ordinal=n,data=deepcopy(d))
    t=0
    put('starts',episode=game,ids=ids[:2])
    for tick in range(31):
        emit('life_motion',tick)
        if tick in (0,30):
            states=[dict(id=a,dead=False,down=a==13 and tick==30,lastattacker=11) for a in ids]
            lines=['DDARAID removed=False dead=False id={id} down={down} lastattacker=11'.format(**d)
                   for d in states]
            emit('life_sample',tick,refs=[],raw=lines,positions=[dict(state=d,removed=False) for d in states])
    calls=[0,0]
    fresh=[0,0]
    seq=[0,0]
    prev=[None,None]
    active={}
    counter=0
    for t,i,op in GOOD[name][0]:
        s=SEATS[i]
        if op.startswith('pick') or op=='cached':
            calls[i]+=1
            put('enter',seat=s,call=calls[i],origin=4)
            if op=='cached':
                put('return',seat=s,call=calls[i],target=20)
                continue
            fresh[i]+=1
            counter+=1
            k=int(op[-1])
            n=seq[i]+1
            legal=list(range(20,20+k))
            goal=20 if k else 0
            put('before',seat=s,previous=prev[i])
            key=dict(seq=n,game=game,seat=s,call=fresh[i],frame=t)
            wire=raw(dict(context=dict(key,legal=legal,origin=4),
                          packet=dict(rows=[dict(id=a,values=[0]*6) for a in legal]))).decode().strip()
            h=sha(wire.encode())
            put('route_inputs',wire=wire,binding=h)
            put('ranks',seat=s,seq=n,episode=game,id=ids[i],frame=t,legal=legal,
                pick=dict(actual=goal,status='external'),previousSeq=prev[i]['seq'] if prev[i] else None)
            data=dict(policy='toy',ticket=dict(key,binding=h),index=0 if k else -1,target=goal)
            emit('life_request',t,slot=i,id=ids[i],seq=n)
            emit('neural',t,**data,counter=counter-1)
            emit('choice',t,**data,count=k,n=counter)
            if k:
                seq[i]+=1
                put('execution',seat=s,seq=n,goal=goal,legal=legal)
                active[i]=(t,legal,[])
            put('return',seat=s,call=calls[i],target=goal or None)
        elif op in ('send','restore'):
            put('seek_enter',seat=s,active=seq[i] if op=='send' else 0,goal=20)
            if op=='restore':
                seq[i]+=1
                put('execution',seat=s,seq=seq[i],goal=20,legal=None)
                active[i]=(t,None,[])
            for event in ('callback','callback_return','seek_return'):
                put(event,seat=s,seq=seq[i],goal=20)
            active[i][2].append(t)
        else:
            start,legal,cb=active.pop(i)
            prev[i]=dict(actor=s,episode=game,seq=seq[i],target=20,start=start,end=t,reason=op,
                         outcome='censored' if op=='cut' else 'done',issued=cb[0] if cb else None,
                         requests=len(cb),legal=legal)
            put('actions',**prev[i])
    t=30
    put('closure',episode=game,lost=False,fallbacks=0,end=t,sampled=t,counts=dict(zip(SEATS,seq)))
    put('senses')
    put('positions')
    emit('life_endpoint',t,win=True,terminal=True,refs=[])
    return dict(E=E,R=R,ids=ids,game=game,model='toy',cursor=0)


def positive(analyze):
    out={}
    for name,(_,a,c) in GOOD.items():
        result=analyze(inputs(name))
        both=result['stats']['both']
        need((both['new']['runs'],both['flight']['runs'])==(a,c),'hand expectation',name)
        need(name!='tied_gaps' or len(both['flight']['longest'])==2,'ties')
        out[name]=digest(result)
    return out


def preflight():
    import intervals
    pos=positive(intervals.analyze)
    neg=[]
    for name,kind,field,value,reason in BAD:
        b=inputs(name)
        x=[v for v in b['R'].values() if v['channel']==kind][-1]
        (x if field in ('frame','episode') else x['data'])[field]=value
        try:
            intervals.analyze(b)
        except Fault as err:
            need(err.args[0]==reason,'wrong refusal',kind,reason,err.args)
            neg.append([name,kind,field,reason])
        else:
            raise Fault('accepted',kind,field)
    need(len(pos)+len(neg)<=24,'example budget')
    return dict(positive=pos,rejected=neg)
