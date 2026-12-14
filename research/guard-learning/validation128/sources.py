"""Read pinned members, never execute or extract archived code."""
import hashlib
import json
import math
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

BASE='17cb01bd680a03b3e512c51e5add547f9456155b'
LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PINS={
 '127':('inflight-127V-RWp5tiil','765f7a86b6f0320f43ca6ded5b4690e933cbae1cd1c15da7991f33be05e1888e',
        '28ba1951f6de93d44819bf508d0c34fe213266569b841feb515786317ff637cb'),
 '115':('probe115-pass-20261214-JN9StBSI','01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75',
        '0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb'),
 '117':('probe117-pass-20261214-OpTZKo3I','c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2',
        'fb56582d4bb3fd056f955aeffb2ee4b137e528bd3d6680c5af4d00757c33294a'),
 '119':('probe119-pass-20261214-8lH04Ivf','15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83',
        '46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff'),
 '110':('policy110-20261214-8FdRtjJx','0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996',
        'e01bed9357ac39b51cd03dc696ebd5246e18f076fac999b6b090568404b64d91'),
 '116':('team-feedback-116V-cQUVwmb9','0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c',
        '74f278aaba54ed3baf6dcc1d7f93980853a5d1675a87b55b7eab34c91a9d7068'),
 '118':('native-resume-118V-EFN3iXHO','3cb786ab08b1762f47beb316e54bed18ae6111b1c3ba71239be23d66364ea4f0',
        'ebbb78bea91197748faf678537a95e99f9c59fbb1a8d578920895979cdf47f2c')}
# archive, producer, step, counter, per-seat ticket counts, receipt-visible count, model and state
CASES=[
 ('115','110',8,160,[19,25],42,'845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6',
  '46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'),
 ('117','116',9,204,[4,4],6,'3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e',
  '5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749'),
 ('119','118',10,212,[8,9],15,'adccd5fc672b6a8698bd0ebd7d9f476f0d8a0d07fe380bf8d9f2bff62ea93265',
  '77ca2fc889f95d31877b6d11b7f9feae745af37821cd91051eb4a72481755e84')]
COLUMNS='own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5'.split()
IMPL={'policy110/Residual.cs':'d108f86db8557e2e98d1cea3a6ebefe04a1c09795326964a421ab307aedd0691',
      'policy110/head.py':'27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba',
      'pinned/research/guard-learning/duties/harness/route_events.py':
      '1598976c3ff0c544982bd970a3b54175bb538bd696e650da1cb9896417dd559c'}
EPS=2e-12
NEAR=1e-10


class Fault(ValueError):
    pass


def need(ok,label,*where):
    if not ok:
        raise Fault(label,*where)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def raw(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def parse(b):
    def strict(pairs):
        need(len(pairs)==len(dict(pairs)),'duplicate field')
        return dict(pairs)
    def bad(k):
        raise Fault('invalid numeric',k)
    return json.loads(b,object_pairs_hook=strict,parse_constant=bad)


def forbid(event,args):
    if event=='open' and args[2] & (3|os.O_CREAT|os.O_APPEND|os.O_TRUNC):
        raise PermissionError('read only')
    if event.startswith(('socket.','subprocess.','ctypes.','os.fork','os.spawn','os.exec','os.system',
                         'os.posix_spawn','os.mkdir','os.remove','os.rename','os.chmod','os.rmdir','os.link',
                         'os.symlink','os.truncate','os.kill')):
        raise PermissionError('offline')


class Archive:
    def __init__(self,key):
        stem,zsha,rsha=PINS[key]
        data=(LIB/(stem+'.zip')).read_bytes()
        need(sha(data)==zsha,'archive',key)
        self.z=ZipFile(BytesIO(data))
        self.root='' if key=='110' else stem+'/'
        need(len(self.z.namelist())==len(set(self.z.namelist())),'duplicate member',key)
        self.r=parse(self.get('receipt.json',rsha))
        need(self.r['status']==('AUDIT_MATCH' if key=='127' else 'PASS'),'status',key)

    def get(self,name,h=None):
        d=self.z.read(self.root+name)
        need(not h or sha(d)==h,'member',name)
        return d

    def read(self,name,h=None):
        return parse(self.get(name,h))


def parent(model,state,prior,step,cursor):
    need(model['parent']==prior[0] and state['previous']==prior[1],'wrong parent',step)
    need(model['schema']=='ordered-six-residual/1' and state['schema']=='six-checkpoint/1' and
         model['step']==state['step']==step and state['cursor']==cursor and state['seed']==110 and
         state['model']==model and state['policy']==sha(raw(model)) and model['base']==[1,0,0,4,1,0.5]
         and len(model['theta'])==64 and all(math.isfinite(v) and abs(v)<=4 for v in model['theta']),
         'model',step)


def frozen(i,eng):
    n,src,step,b,_,_,mh,sh=CASES[i]
    p=Archive(src)
    prefix='primary/' if i==0 else ''
    m=p.get(prefix+f'model-{step}.json',mh)
    st=p.get(prefix+f'state-{step}.json',sh)
    need(eng.get('policy.json')==m and eng.get('state.json')==st,'runtime model',n)
    if not i:
        end=p.read('finish.json')
        need(end['final']==sh and p.r['final']==mh and end['checkpoint']==p.r['checkpoint'],'110 finish')
        prior=(sha(p.get('primary/model-7.json')),sha(p.get('primary/state-7.json')))
        for f,h in IMPL.items():
            if f.startswith('policy110/'):
                p.get(f,h)
    else:
        old=CASES[i-1]
        prior=old[-2:]
        need(p.r['source']==PINS[old[0]][1] and p.r['episode']=='p'+old[0]+'-27255-01' and
             p.r['step']==[step-1,step] and p.r['model']==mh and p.r['checkpoint']==sh and
             p.r['cursor']==[old[3],b] and p.r['updates']==1 and not p.r['activeAuthorization'],'producer',n)
    model=parse(m)
    parent(model,parse(st),prior,step,b)
    for f,h in IMPL.items():
        eng.get(f,h)
    return model


def require_rows(rows,mask):
    need(len(rows)==len(mask)<=64 and all(type(m) is bool for m in mask)
         and (not rows or any(mask)),'mask')
    for x in rows:
        need(len(x)==6 and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in x)
             and x[3] in {1/n for n in range(1,7)} and x[5] in {n/5 for n in range(1,6)},'six columns')


def check_token(a,ticket,model,counter,mask):
    need(a['ticket']==ticket,'wrong ticket',counter)
    need(a['policy']==model,'wrong policy',counter)
    need(type(a['counter']) is int and a['counter']==counter,'wrong counter',counter)
    need(a['maskHash']==sha(raw(mask).rstrip()),'mask hash',counter)


def check_result(r,ev,selected,counter):
    # Match the actual emitted double values, not the legacy N scores.
    vals=ev['scores']+ev['probabilities']
    need(len(r['scores'])==len(ev['scores'])==len(ev['probabilities']) and
         all(type(x) in (float,int) and math.isfinite(x) for x in vals),'evaluation shape',counter)
    e=[max(abs(x-y) for x,y in zip(ev[k],r[k])) for k in ('scores','probabilities')]
    need(max(e)<=EPS,'forward mismatch',counter,e)
    need(r['index']==selected==ev['index'] and ev['greedy']==r['greedy'] and
         ev['probability']==ev['probabilities'][selected] and
         abs(r['probabilities'][selected]-ev['probability'])<=EPS,'draw result',counter)
    return e


def bind(number,side,reverse=False):
    case=CASES[number]
    n,src,step,b,per,delivered,mh,sh=case
    eng=Archive(n)
    model=frozen(number,eng)
    meta=side.r['episodes'][n]
    saved=side.read(n+'.json',meta['result'])
    game='p'+n+'-27255-01'
    doc=eng.read('episode.json',eng.r['record'])
    job,=eng.read('jobs.json')
    count=sum(per)
    need(saved['game']==meta['game']==doc['episode']==eng.r['episode']==job['episode']==game and
         job['seed']==27255 and job['mode']=='N' and doc['model']==mh and doc['checkpoint']==sh and
         doc['columns']==COLUMNS and doc['initialCursor']==b and doc['nextCursor']==b+count and
         doc['seed']==110 and eng.r['authorized'] is False and eng.r['updates']==0,'game',n)
    def tape(name):
        file=name+'.jsonl'
        binary=eng.get('27255/'+file,eng.r['raw'][file])
        if name in ('runtime','events'):
            need(sha(binary)==doc['evidence'][file],'journal',file)
        return dict(enumerate(map(parse,binary.splitlines()),1))
    E=tape('events')
    R=tape('runtime')
    wire_lines=tape('route_inputs')
    rank_lines=tape('ranks')
    inputs=[j for j,r in R.items() if r['channel']=='route_inputs']
    neuro=[j for j,r in E.items() if r['kind']=='neural']
    signed=doc['requests']
    tickets=saved['tickets']
    acts={x['input']:x for x in saved['actions']}
    need(E[2]['kind']=='binding' and E[2]['data']==dict(cursor=b,episode=game,policy=mh,state=sh) and
         E[len(E)]['data']['cursor']==b+count and
         all(len(z)==count for z in (inputs,neuro,wire_lines,rank_lines,signed,tickets,acts,saved['actions'])) and
         [x['input'] for x in tickets]==inputs and [x['neural'] for x in tickets]==neuro and
         meta['counts']['multi']==count and meta['counts']['received']==delivered,'roster',n)
    out=[]
    for off in (reversed(range(count)) if reverse else range(count)):
        counter=b+off
        t,q=tickets[off],signed[off]
        j,l=inputs[off],neuro[off]
        a=acts[j]
        v,rank=R[j]['data'],R[j+1]['data']
        need(v==wire_lines[off+1] and rank==rank_lines[off+1] and R[j+1]['channel']=='ranks' and
             R[j]['ordinal']==j and R[j]['episode']==game and
             v['binding']==sha(v['wire'].encode())==q['wire']==t['binding'],'wire',counter)
        payload=parse(v['wire'])
        c,pkt=payload['context'],payload['packet']
        s=c['seat']
        ids=c['legal']
        mask=q['mask']
        raw_rows=[u['values'] for u in pkt['rows']]
        require_rows(raw_rows,mask)
        need(pkt['version']=='route-descriptor/1' and c['opening']==job['opening'] and c['geometry']==job['geometry']
             and c==q['context'] and pkt==q['packet'] and s in ('h0','h1') and c['game']==game
             and [u['id'] for u in pkt['rows']]==ids==rank['legal'] and len(set(ids))==len(ids)>1 and
             all(mask) and t['count']==len(ids)==q['count'] and q['pg'] is True,'ordered legal',counter)
        nu=E[l]['data']
        pick=E[l+1]['data']
        token={k:c[k] for k in ('game','seat','seq','call','frame')}
        token['binding']=v['binding']
        check_token(nu,token,mh,counter,mask)
        k=nu['index']
        need(type(k) is int and 0<=k<len(ids) and mask[k] and
             E[l-1]['kind']=='life_request' and E[l+1]['kind']=='choice' and
             all(E[m]['game']==game and E[m]['pid']==doc['pid'] and E[m]['tick']==c['frame']
                 for m in (l-1,l,l+1)) and E[l-1]['data']==dict(slot=int(s[1]),id=rank['id'],seq=c['seq'])
             and rank['id']==doc['actors'][int(s[1])] and rank['seat']==s and rank['seq']==c['seq']
             and pick['ticket']==token==q['ticketData'] and pick['n']==off+1 and pick['policy']==mh and
             nu['draw']==q['draw'] and nu['probability']==q['probability']==nu['evaluation']['probability'] and
             k==pick['index']==q['consumed']==q['index']==t['index'] and
             ids[k]==nu['target']==pick['target']==rank['pick']['actual']==t['target']==q['target']==a['target']
             and rank['pick']['status']=='external','consumed',counter)
        need(all(q[f]==t[f] for f in ('seat','seq','frame','before','input','rank','choice','neural','counter','returnLine'))
             and t['seat']==s==a['seat'] and t['seq']==a['seq']==c['seq'] and t['frame']==c['frame']==R[j]['frame']
             and t['choice']==l+1 and t['rank']==j+1 and t['counter']==counter and
             a['close']==q['action']['close'] and a['receivedAt']==q['action']['receivedAt'],'127 ticket',counter)
        # Only rows and the mask enter either scorer. Join and labels remain outside.
        label=dict(game=n,step=step,seat=s,frame=c['frame'],seq=c['seq'],counter=counter,
                   E=l,choiceE=l+1,R=j,sideLine=off+1,closedR=a['close'],receivedR=a['receivedAt'],
                   outcome=a['outcome'],wire=t['binding'])
        out.append((label,[[float(x) for x in row] for row in raw_rows],mask,nu))
    need([sum(x[0]['seat']==s for x in out) for s in ('h0','h1')]==per and
         sum(x[0]['receivedR'] is not None for x in out)==delivered,'denominator',n)
    return model,out
