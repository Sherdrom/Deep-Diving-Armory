"""Read only the paired BCL observations. Numerics here are Python float64 with fsum."""
from collections import Counter
import math


def need(ok,why):
    if not ok:
        raise ValueError(why)


def geometry(d,goal):
    graph={n['id']:n for n in d['graph']}
    ax,ay=d['ax'],d['ay']
    origin=[n for n in graph.values() if n['hull']==d['origin']]
    dist={}
    if origin:
        first=min(origin,key=lambda n:((ax-n['x'])**2+(ay-n['y'])**2,n['id']))['id']
        queue=[first]
        dist[first]=0
        for u in queue:
            for v in graph[u]['links']:
                if v not in dist:
                    dist[v]=dist[u]+1
                    queue.append(v)
    points={}
    for n in sorted(graph.values(),key=lambda n:(n['x'],n['y'],n['id'])):
        x,y=n['x'],n['y']
        if n['hull']!=goal or n['id'] not in dist or not n['links'] or n['transit']:
            continue
        u,v=2*x/d['width'],2*y/d['height']
        if max(abs(u),abs(v))<=1:
            points.setdefault((x,y),(n['id'],[u,v,abs(u),abs(v),min(1,math.hypot(x-ax,y-ay)/1500),
                min(1,len(n['links'])/4),min(1,dist[n['id']]/24),1-max(abs(u),abs(v))]))
    return [i for i,row in points.values()],[row for i,row in points.values()]


def score(head,x):
    def dot(row,v):
        need(len(row)==len(v)+1,'shape')
        return math.fsum([row[-1]]+[a*b for a,b in zip(row,v)])
    return dot(head['score'][0],[math.tanh(dot(row,x)) for row in head['hidden']])


def check(folder,modes,base,order,models,records):
    graph,heads=models
    read=base.read
    streams=read(folder,'modules')
    joint=read(folder,'joint')
    need([e for e in joint if e['schema']=='intent-modules/1']==streams and
         [e for e in joint if e['schema']=='intent-graph/1']==read(folder,'graph'),'loss or reorder')
    stats=base.audit_game(folder,'active',[])
    enabled={k:v for k,v in zip(order,modes) if v!='off'}
    point={(r['seat'],r['seq']):r['data'] for r in read(folder,'point') if r['kind']=='choice'}
    ge=Counter()
    me=Counter()
    kinds=Counter()
    bykey={}
    g1_tasks={}
    g2_tasks={}
    messages={}
    obs={}
    latest={}
    new_ranks={}
    before_commit={}
    views={}
    attempts=set()
    expected={}
    maxerr=0.
    scored=Counter()
    for r in joint:
        k,d,s,frame=r['kind'],r['data'],r['seat'],r['frame']
        if r['schema']=='intent-graph/1':
            ge[s]+=1
            latest[s]=r
            if k=='observation':
                obs[s]=d
            if k=='proposal' and d['goal'] is not None:
                o=obs[s]
                i=o['ids'].index(d['goal'])
                pred=base.reference(graph,o)
                maxerr=max(maxerr,base.near(pred['fused'],d['fused']),base.near(pred['hidden'],d['after']))
                views[s,r['event']]=(d['goal'],o,pred,i)
            if k=='rank_bind' and d['target'] and 'space' in enabled:
                need(s not in new_ranks,'stale rank')
                new_ranks[s]=r
            if k in ('commit','keep','end'):
                t=d['task']
                if k=='end':
                    del g1_tasks[s]
                else:
                    g1_tasks[s]=(t['id'],t['seq'],d['proposal'])
                for h in enabled:
                    expected[s,h,r['event']]=k
            continue
        me[s]+=1
        h=r['module']
        mode=enabled.get(h)
        p=r['proposal']
        a=r['actor']
        task=(r['taskId'],r['seq'],p)
        need(mode in ('shadow','active') and mode==r['mode'] and r['game']=='bcl_'+folder.name and
             a=={'h0':31,'h1':52}[s] and r['event']==me[s] and r['ordinal']==sum(me.values()) and
             r['graphEvent']==(ge[s] or None),'event identity '+k)
        kinds[h+'.'+k]+=1
        bykey[s,r['event']]=r
        if k in ('commit','keep','end'):
            need(expected.pop((s,h,ge[s]),None)==k and latest[s]['kind']==k,'lifecycle')
            g=latest[s]['data']['task']
            need(task[:2]==(g['id'],g['seq']),'owner')
            if k=='end':
                need(g2_tasks.pop((s,h))==task and latest[s]['data']['reason']==d['reason'],'retire')
                continue
            need(g1_tasks[s]==task and d['binding']==g['binding'] and d['goal']==g['goal'] and
                 d['point']==g['point'] and d['deadline']==g['deadline'],'linked task')
            if k=='keep':
                need(g2_tasks[s,h][:2]==task[:2],'keep previous')
            else:
                need((s,h) not in g2_tasks,'double commit')
                if h=='space':
                    item=before_commit.pop(s)
                    need(item['kind']=='point' and item['proposal']==p and item['data']['binding']==d['binding']
                         and item['data']['point']==d['point'],'point->task')
            g2_tasks[s,h]=task
            continue
        if k=='point':
            rank=new_ranks.pop(s)
            need(h=='space' and task[:2]==(None,None) and s not in before_commit and
                 rank['frame']==frame and rank['data']['proposal']==p and rank['data']['rankSeq']==d['rankSeq'] and
                 rank['data']['binding']==d['binding'],'new point ownership')
            before_commit[s]=r
            legacy=point[s,d['rankSeq']]
            ids,rows=geometry(legacy,d['goal'])
            need(legacy['binding']==d['binding'] and d['goal']==views[s,p][0] and ids==d['ids'] and
                 legacy['ids']==ids and d['overflow']==(len(ids)>64),'point candidate domain')
            reason='overflow' if len(ids)>64 else 'empty' if not ids else 'single' if len(ids)==1 else None
            need(d['reason']==reason and len(d['rows'])==(0 if d['overflow'] else len(rows)),'geometry gate')
            for q,u in zip(rows,d['rows']):
                maxerr=max(maxerr,base.near(q,u))
            old=max(range(len(legacy['scores'])),key=legacy['scores'].__getitem__,default=-1)
            need(d['legacy']==old,'parent point')
        else:
            need(g2_tasks.get((s,h),(None,None,None))==task,'event linked to stale task')
        if k=='request':
            need(d['message'] not in messages and
                 d['outgoing']==(None if mode=='active' and d['include'] is False else d['goal']),'intent')
            messages[d['message']]=(r,set())
        elif k=='receive':
            msg,received=messages[d['message']]
            need(s!=msg['seat']==d['sender'] and d['senderTask']==msg['taskId'] and
                 d['senderProposal']==msg['proposal'] and msg['data']['outgoing']==d['goal'] and
                 d['room']==msg['data']['room'] and msg['frame']==frame and s not in received,'delivery')
            received.add(s)
        elif k=='sent':
            msg,received=messages.pop(d['message'])
            need(msg['seat']==s and d['accepted']==len(received) and d['goal']==msg['data']['outgoing'],'send')
        elif k=='query':
            need(d['added']==(mode=='active' and d['requested'] and not d['legacy']) and
                 d['returned']==(d['legacy'] or d['added']),'gait result')
        elif k=='ladder':
            need(d['apply']==(mode=='active' and d['requested']) and latest[s]['kind']=='seek' and
                 latest[s]['data']['sent'] and not latest[s]['data']['final'],'ladder authority')
            if d['apply']:
                key=s,task[0],d['ladder']
                need(key not in attempts,'duplicate attempt')
                attempts.add(key)
        elif k=='result':
            q=bykey[s,d['request']]
            need(q['kind']=='ladder' and q['data']['apply'] and q['frame']==frame and
                 q['data']['ladder']==d['ladder'],'no request')
        elif k=='successor':
            q=bykey[s,d['trigger']]
            need(q['kind']==('query' if h=='state' else 'result') and q['taskId']==task[0] and
                 q['frame']==d['at']<frame and q['proposal']==d['sourceProposal'],'invalid successor')
        if k not in ('point','request','query','ladder'):
            continue
        if k!='point' and d['local'] is None:
            need(d['reason'] and d['score'] is None and
                 (d['include'] is None if k=='request' else not d['requested']),'no evidence')
            continue
        goal,o,pred,i=views[s,p]
        x,scene=o['x'][i],o['scene']
        if k=='point':
            locals_=rows if reason is None else []
        else:
            need(goal==d['goal'],'wrong target')
            if k in ('query','ladder'):
                vitality,maximum,oxygen=d['status']
                need(maximum>0,'missing maximum')
                status=[max(0,min(1,vitality/maximum)),1,max(0,min(1,oxygen/100)),1]
            if k=='request':
                v=[x[0],x[2],x[3],x[4],x[5],x[6],scene[13],scene[14]]
            elif k=='query':
                v=status+[x[13],x[6],scene[7],scene[13]]
            else:
                need(x[9]==scene[6]==scene[15]==1 and scene[7]==0,'ladder preconditions')
                need(d['dx']==abs(d['actorX']-d['itemX'])<=50 and
                     d['dy']==d['toY']-d['fromY'] and abs(d['dy'])>=50,'ladder displacement')
                v=status+[min(d['dx']/200,1),min(abs(d['dy'])/400,1),int(d['dy']>0),
                                   scene[5] if scene[4] else 0]
            maxerr=max(maxerr,base.near(v,d['local']))
            locals_=[v]
        scores=[]
        for local in locals_:
            scores.append(score(heads[h],pred['fused']+pred['g'][i]+local))
        actual=d['scores'] if k=='point' else [d['score']]
        maxerr=max(maxerr,base.near(scores,actual))
        scored[h]+=len(scores)
        if scores:
            records.append(dict(game=r['game'],seat=s,frame=frame,event=me[s],proposal=p,module=h,
                                fused=pred['fused'],selectedG=pred['g'][i],local=locals_,scores=actual))
        if k=='point':
            pick=max(range(len(scores)),key=scores.__getitem__,default=None)
            applied=pick is not None and mode=='active'
            index=pick if applied else old
            need(d['choice']==pick and d['applied']==applied and d['index']==index and
                 d['point']==(ids[index] if index>=0 else d['original']),'point reduction')
        else:
            need((d['include'] if k=='request' else d['requested'])==(scores[0]>0),'binary reduction')
    need(not (expected or new_ranks or before_commit or g1_tasks or g2_tasks or messages) and not stats['parentDraws'],'open task or draw')
    need(kinds['interaction.result']==len(attempts),'unanswered interaction')
    return dict(stats,events=len(streams),scored=dict(scored),maxError=maxerr,kinds=dict(kinds))
