"""Whole-episode updates, pinning the behavior snapshot before reading any reward."""
from pathlib import Path
from dataclasses import dataclass
import argparse, sys, json, math

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'policy110'))
import head as h
from head import need, encode, digest, sha, read, write

VERSION='whole-return-oracle/112-V.1'
INPUT='ad9a80a5063fa102c4b4b21b7b73893a5f59014ccbb6256e21cc29e76bbf42fe'
SKIP='66e10478dca412ca2df6a58084bd990545089570bed92b17d9cfe313f04d0ecf'
SEATS=('h0','h1')


def keys(d,names):
    need(type(d) is dict and set(d)==set(names.split()),'fields '+names)


def same(a,b):
    return encode(a)==encode(b)


@dataclass(frozen=True)
class Anchor:
    state: str
    policy: str
    start: int

    def restore(self,cp):
        need(type(self.start) is int and 0<=self.start<2**63 and self.start==cp['cursor']
             and self.policy==cp['policy'] and self.state==digest(cp),'snapshot/start')
        if cp['step']==0 and cp['previous'] is not None:
            # A skipped batch before step one advances the clock only. 110 requires
            # an exact fresh initialization for step zero, so validate it explicitly.
            need(h.valid_sha(cp['previous']) and same(cp,dict(h.start(),cursor=self.start,previous=cp['previous'])),
                 'initial clock checkpoint')
        else:h.restore(cp,self.state)
        return cp['model']


def behavior(req,out,model,counter):
    keys(req,'wire counter frame game legal mask origin seat seq')
    keys(out,'ticket policy maskHash counter draw legacy index target probability evaluation')
    wire=req['wire']
    obj=json.loads(wire,object_pairs_hook=h.strict)
    keys(obj,'context packet')
    c,p=obj['context'],obj['packet']
    keys(c,'game opening geometry frame seat seq call origin legal')
    keys(p,'version rows')
    need(all(type(c[k]) is str and c[k] for k in ('game','opening','geometry')) and c['seat'] in SEATS and
         all(type(c[k]) is int and c[k]>0 for k in ('call','seq','frame','origin')) and
         all(same(c[k],req[k]) for k in ('game','frame','seat','seq','origin','legal')),'context')
    legal,mask=c['legal'],req['mask']
    need(type(legal) is list and all(type(k) is int and k>0 and k!=c['origin'] for k in legal)
         and len(set(legal))==len(legal) and p['version']=='route-descriptor/1' and type(p['rows']) is list,'legal')
    for row in p['rows']:keys(row,'id values')
    need(same(legal,[x['id'] for x in p['rows']]),'legal order')
    ticket={k:c[k] for k in ('game','seat','seq','call','frame')}
    ticket['binding']=sha(wire.encode())
    need(same(ticket,out['ticket']) and out['policy']==digest(model) and
         out['maskHash']==sha(encode(mask).rstrip()),'ticket')
    need(0<=counter<2**63 and same(req['counter'],counter) and same(out['counter'],counter)
         and out['draw']==h.unit('sample',counter),'draw clock')
    rows=[x['values'] for x in p['rows']]
    scores,probs,best,_=h.forward(model,rows,mask)
    idx,chance=h.pick(probs,best,out['draw'])
    ev=out['evaluation']
    keys(ev,'scores probabilities greedy index probability')
    legacy=max((j for j,b in enumerate(mask) if b),key=lambda i:h.linear(model['base'],rows[i]),default=-1)
    need(same([idx,idx,best,legacy,legal[idx] if idx>=0 else 0],
              [out['index'],ev['index'],ev['greedy'],out['legacy'],out['target']]),'selection')
    for key,values in [('scores',scores),('probabilities',probs)]:
        need(type(ev[key]) is list and len(ev[key])==len(values) and
             all(h.real(x) and abs(x-y)<=h.TOL for x,y in zip(ev[key],values)),key)
    need(all(0<=x<=1 and (enabled or x==0) for enabled,x in zip(mask,ev['probabilities']))
         and h.real(out['probability']) and h.real(ev['probability']) and
         out['probability']==ev['probability']==(ev['probabilities'][idx] if idx>=0 else 0.)
         and abs(out['probability']-chance)<=h.TOL and
         (sum(mask)>1 or out['probability']==chance),'old probability')
    return c,(rows,mask,idx)


def episode(name,events,reward,start,model):
    """Validate the full ordered log before any differentiation. No limit on its length."""
    calls=dict.fromkeys(SEATS,0)
    seq=dict.fromkeys(SEATS,1)
    targets={}
    seen=set()
    links=set()
    samples=[]
    totals=dict(empty=0,forced=0,multi=0,issued=0,unissued=0,cache=0,delivered=0)
    last=0
    for e in events:
        kind=e['kind']
        if kind=='sample':
            keys(e,'case consumed issued kind output request')
            out=e['output']
            counter=start+len(samples)
            c,term=behavior(e['request'],out,model,counter)
            a,frame=c['seat'],c['frame']
            calls[a]+=1
            bind=out['ticket']['binding']
            need(c['game']==name and c['call']==calls[a] and c['seq']==seq[a] and bind not in seen
                 and e['consumed'] is True,'consumption')
            seen.add(bind)
            n=sum(term[1])
            totals['empty' if not n else 'forced' if n==1 else 'multi']+=1
            if n:
                need(type(e['issued']) is bool,'issued')
                totals['issued' if e['issued'] else 'unissued']+=1
                targets[bind]=(a,seq[a],out['target'])
                seq[a]+=1
            else:need(e['issued'] is None,'empty issued')
            samples.append((counter,bind,term))
        else:
            keys(e,'kind frame seat binding sourceSeq target executionSeq')
            a,frame=e['seat'],e['frame']
            target=targets.get(e['binding'])
            need(target and same(list(target),[a,e['sourceSeq'],e['target']]) and
                 type(frame) is int and (kind,e['binding']) not in links,'event link')
            links.add((kind,e['binding']))
            if kind=='cache':
                need(same(e['executionSeq'],seq[a]),'restored sequence')
                seq[a]+=1
                totals['cache']+=1
            else:
                need(kind=='delivery' and e['executionSeq'] is None,'delivery')
                totals['delivered']+=1
        need(frame>=last,'order')
        last=frame
    need(type(reward) is int and reward in (-1,1),'team return')
    return dict(episode=name,start=start,next=start+len(samples),draws=len(samples),**totals),samples,reward,last


def synthetic(cp,anchor,doc,pin):
    model=anchor.restore(cp)
    keys(doc,'schema state policy start syntheticOnly games')
    need(doc['schema']==VERSION and doc['syntheticOnly'] is True,'synthetic version')
    need(doc['state']==anchor.state and doc['policy']==anchor.policy and same(doc['start'],anchor.start),'batch start')
    cursor=anchor.start
    games=[]
    seen=set()
    for game in doc['games']:
        keys(game,'episode events terminal')
        name=game['episode']
        need(type(name) is str and name and name not in seen,'duplicate episode')
        seen.add(name)
        end=game['terminal']
        keys(end,'accepted complete episode frame reward')
        need(end['episode']==name and end['accepted'] is True and end['complete'] is True
             and type(end['frame']) is int and end['frame']>0,'terminal')
        item=episode(name,game['events'],end['reward'],cursor,model)
        need(end['frame']>item[3],'endpoint time')
        games.append(item)
        cursor=item[0]['next']
    need(pin in (INPUT,SKIP) and digest(doc)==pin,'sealed input')
    return games


def aggregate(items):
    need(len(items)>0,'empty batch')
    avg=[math.fsum(x['signed'][i] for x in items)/len(items) for i in range(64)]
    return dict(denominator=len(items),gradient=avg,start=items[0]['start'],next=items[-1]['next'],
                feedback='SIGNAL' if any(x['multi'] for x in items) else 'SKIP_NO_SIGNAL')


def _advance(cp,games):
    per=[]
    terms=[]
    for info,samples,reward,_ in games:
        need(info['start']==(per[-1]['next'] if per else cp['cursor']),'noncontiguous batch')
        start=len(terms)
        for counter,binding,step in samples:
            g=h.log_gradient(cp['model'],*step) if sum(step[1])>1 else [0.]*64
            terms.append(dict(counter=counter,binding=binding,gradient=g))
        signed=[reward*math.fsum(x['gradient'][i] for x in terms[start:]) for i in range(64)]
        per.append(dict(info,signed=signed,opposite=[-x for x in signed]))
    batch=aggregate(per)
    nxt=dict(cp,cursor=batch['next'],previous=digest(cp))
    if batch['feedback']=='SIGNAL':
        first=56 if cp['step']<h.OPT['outputOnly'] else 0
        v=[0. if i<first else h.OPT['momentum']*old+g for i,(old,g) in enumerate(zip(cp['velocity'],batch['gradient']))]
        theta=[x+h.OPT['rate']*d for x,d in zip(cp['model']['theta'],v)]
        m=dict(cp['model'],step=cp['step']+1,parent=cp['policy'],theta=theta)
        nxt.update(step=m['step'],policy=digest(m),model=m,velocity=v)
    Anchor(digest(nxt),nxt['policy'],nxt['cursor']).restore(nxt)
    return dict(state=nxt,terms=terms,perEpisode=per,full=batch)


def update(cp,anchor,batch,*,source,expected):
    if source=='synthetic':
        games=synthetic(cp,anchor,batch,expected)
    else:
        need(source=='native','source')
        from admission import native
        games=native(cp,anchor,batch,expected)
    return _advance(cp,games)


def export(result,dest):
    dest.mkdir()
    for k,v in result.items():write(dest/(k+'.json'),v)
    write(dest/'model.json',result['state']['model'])


def main():
    ap=argparse.ArgumentParser()
    for name in ('state','plan','out'):ap.add_argument(name,type=Path)
    for name in ('state-sha','model-sha','plan-sha'):ap.add_argument('--'+name,required=True)
    ap.add_argument('--cursor',type=int,required=True)
    ap.add_argument('--source',choices=['native','synthetic'],required=True)
    opts=ap.parse_args()
    cp,plan=read(opts.state),read(opts.plan)
    anchor=Anchor(opts.state_sha,opts.model_sha,opts.cursor)
    need(sha(opts.state.read_bytes())==anchor.state and sha(opts.plan.read_bytes())==opts.plan_sha,'input bytes')
    export(update(cp,anchor,plan,source=opts.source,expected=opts.plan_sha),opts.out)


if __name__=='__main__':
    sys.path.insert(0,str(HERE))
    sys.modules['whole']=sys.modules[__name__]
    main()
