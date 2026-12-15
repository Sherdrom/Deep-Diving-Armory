"""Fresh Python interpreter, projected readers only. Synthetic tapes, no native admission."""
import copy
import json
from pathlib import Path
import sys


def main(t):
    sys.path.insert(0,str(t/'pending/source'))
    import audit122  # same import chain as the gate
    import decode, evalspec as spec, boundary, protocol
    from contract import key, read, need, encode

    def rejects(fn,why):
        try:
            fn()
        except ValueError as exc:
            need(why in str(exc),str(exc))
        else:
            raise AssertionError('accepted '+why)

    def check(lane,index,flow):
        p=t/'output'/lane
        docs=spec.worker(p)
        j=docs['plan']['jobs'][index]
        job=docs['jobs'][index]
        g=j['episode']
        ev,raw=[],[]
        for x in flow:
            data=x['data']
            if x['kind']=='row':
                raw.append(dict(ordinal=len(raw)+1,channel=data['channel'],episode=g,
                                frame=x['tick'],data=data['value']))
            else:
                ev.append(dict(x,game=g,pid=101+spec.LANES.index(lane),worlds=200+x['tick']))
        expected=dict(episode=g,index=index,job=key(j),deployment=key(job),permit=key(docs['permit']),
                      plan=key(docs['plan']),baseline=decode.WEIGHTS,cursor=0,source=j['source'],
                      packet=j['packet'],authorized=False)
        spec.exact(decode.one(ev,'binding'),expected,'C# deployment')
        stage=decode.one(ev,'stage')
        ids=stage['ids']
        spec.exact(stage['profile'],[dict(d,id=str(i)) for i,d in zip(ids,job['profile'])],'profile')
        def command(cmd,answer):return dict(kind='command',data=dict(cmd=cmd,answer=answer))
        status=['DDASTAGED '+' '.join(k+'='+v for k,v in x.items()) for x in reversed(stage['profile'])]
        commands=[command('roster deep_ghost_hunter_elite 0',['DDACAST id='+str(i) for i in ids[1::-1]]),
                  command('roster ddacrew 1',['DDACAST id='+str(ids[2])]),command('stage status',status)]
        spec.roster(commands,ids,stage['profile'])
        rejects(lambda:spec.roster(commands,[ids[0],ids[2],ids[1]],stage['profile']),'deployed roster')
        rejects(lambda:spec.roster(commands+[command('stage status',status[:-1])],ids,stage['profile']),
                'stage identities')
        def analyze(events=ev,rows=raw):
            return decode.analyze(p,events,rows,docs['plan'],j,job,docs['permit'],True,None,[])
        r=analyze()
        boundary.feedback(r,g)
        first,second=index,1-index
        need(r['verdict']['ticks']==60 and r['samples']==3 and r['frames']==61 and
             [(x['key']['id'],x['key']['tick']) for x in r['deaths']]==[(ids[first],3),(ids[second],33)]
             and [x['tick'] for x in r['removed']]==[4],'life scope')
        bad=copy.deepcopy(ev)
        next(x for x in bad if x['kind']=='life_end')['data']['key']['id']=ids[second]
        rejects(lambda:analyze(bad),'unconfirmed death')
        if j['arm']=='F':
            need(r['follow'][first]==0 and r['follow'][second]==1 and r['stats']['new']==0,'active follow')
            bad=copy.deepcopy(ev)
            next(x for x in bad if x['kind']=='follow_sample' and x['tick']==30)['data']['id']=ids[first]
            rejects(lambda:analyze(bad),'follow monitoring gap')
        else:
            need([x['previous'] for x in r['requests']]==[None,1,None,1] and
                 [x['counter'] for x in r['requests']]==([0,1,2,3] if j['arm']=='L' else [None]*4)
                 and len(r['stats']['deadlines'])==1 and r['stats']['feedback']==2
                 and r['stats']['closed']==r['stats']['callbackRows']==4,'deadline, choice or closure')
            bad=copy.deepcopy(raw)
            prior=next(x['data']['previous'] for x in bad if x['channel']=='before' and x['data']['previous'])
            prior['actor']='h'+str(second)
            rejects(lambda:analyze(rows=bad),'deadline inside call')
            bad=copy.deepcopy(raw)
            prior=next(x['data']['previous'] for x in bad if x['channel']=='before' and x['frame']==32)
            prior['seq']=True  # Python equality alone would treat True as the integer 1.
            rejects(lambda:analyze(rows=bad),'personal feedback')
            bad=copy.deepcopy(raw)
            next(x for x in bad if x['channel']=='ranks')['data']['id']=ids[second]
            rejects(lambda:analyze(rows=bad),'N rank')
            bad=copy.deepcopy(ev)
            next(x for x in bad if x['kind']=='life_request' and x['tick']==31)['data']['slot']=first
            rejects(lambda:analyze(bad),'dead or foreign request')
        r['offset']=dict(events=0,runtime=0)
        return spec.detail(r)

    # The projected cleanup reader must still distinguish live, unbound and retired callbacks.
    module='367c218b-7f67-4b55-b3bb-d522f824b6d7'
    b=dict(kind='husk',character=0,transformed=3,phase=4,handle=0,module=module,
           manager=-1,controller=-1,item=-1,method=100686146)
    def callback(link,after=0):
        owner=dict(handle=0,component=-1,item=-1,module=module,method=100686146,binding=link)
        report=dict(round=1,before=1,pending=1,stopped=1,after=after,refusal='',owners=[owner],**{'pass':0})
        protocol.check_callbacks(report,1,dict(coroutines=1,characters=4),1,
                                 [dict(live=True,active=['Barotrauma.GameMain'],mvid=module)],[link])
    callback(b)
    rejects(lambda:callback(b,1),'coroutine boundary')
    rejects(lambda:callback(dict(b,transformed=0)),'husk iterator')
    rejects(lambda:callback(dict(b,method=100686147)),'callback registration')
    flows=json.load(sys.stdin)
    sys.stdout.buffer.write(encode({k:[check(k,i,f) for i,f in enumerate(flows[k])] for k in spec.LANES}))


if __name__=='__main__':
    main(Path(sys.argv[1]))
