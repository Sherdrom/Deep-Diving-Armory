"""Read-only arithmetic witness, fresh-process reload and archived receipt verification."""
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
OPT = dict(name='momentum-ascent/1',rate=0.24,momentum=0.5,outputOnly=2)


def stop_writes(name,args):
    if ((name=='open' and args[2] & (3|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        or name.startswith(('socket.','ctypes.','subprocess.','os.spawn','os.system','os.exec','os.fork',
                            'os.remove','os.mkdir','os.chmod','os.link','os.rename','os.truncate','os.kill'))):
        raise PermissionError('read only')


def need(x, reason):
    if not x:
        raise ValueError(reason)


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def h(x):
    return sha(enc(x))


def read(name):
    raw = (ROOT/(name+'.json')).read_bytes()
    x = json.loads(raw)
    need(enc(x)==raw,'canonical '+name)
    return x


def distance(x,y):
    need(len(x)==len(y)==64 and all(type(v) in (float,int) and math.isfinite(v) for v in x+y), 'vector')
    e = max(abs(a-b) for a,b in zip(x,y))
    need(e<=2e-12, 'arithmetic disagreement')
    return e


def validate(config, data):
    cp, ind, proof = (data[k] for k in ('parent','independent','proof'))
    s, grant = config['scope'],config['grant']
    real = config['domain']=='native'
    need(real or config['domain']=='fixture','domain')
    need(cp['step']==s['step']==cp['model']['step'] and cp['cursor']==s['start'] and cp['seed']==110
         and cp['optimizer']==OPT and cp['step']>=OPT['outputOnly'] and h(cp)==s['parent']['state']
         and cp['policy']==h(cp['model'])==s['parent']['model'], 'parent')
    need(cp['schema']==('six-checkpoint/1' if real else 'fixture-checkpoint/132')
         and cp['model']['schema']==('ordered-six-residual/1' if real else 'fixture-model/132'), 'domain crossing')
    b = proof['binding']
    need(b['grant']==grant['binding']==s['pins']['bindings'] and b['anchor']==h(cp)
         and b['independent']==h(ind) and b['policy']==cp['policy'] and b['records']==s['records']
         and b['batch']==s['batch']==grant['batch'] and b['games']==s['games'] and len(set(b['games']))==2
         and b['source']==config['domain'] and all(b[k]==v for k,v in s['pins'].items()),'input identity')
    if real:
        need(b['archive']==config['capture'][1]==ind['source'] and ind['eligibility'] is True,'native eligibility')
    full, slots = proof['full'],proof['perEpisode']
    need(full['denominator']==ind['denominator']==len(slots)==2 and full['start']==s['start']==grant['start']
         and grant['step']==s['step']+1 and grant['limit']==1, 'grant')
    counts = [slot['draws'] for slot in slots]
    need(all(type(n) is int and 0<=n<=1000000 for n in counts),'counts')
    end = s['start']+2*max(counts)
    need(end==full['next']==grant['end'] and end<2**63-1, 'cursor')
    ret = ind['retirement']
    used = []
    seen = set()
    signals = 0
    sums = []
    for i,u in enumerate(slots):
        need(u['slot']==i and u['game']==s['games'][i] and u['record']==s['records'][i] and
             type(u['reward']) is int and u['reward'] in (-1,1), 'episode')
        rows = [t for t in proof['terms'] if t['slot']==i]
        need(len(rows)==counts[i] and sum(t['candidates']>1 for t in rows)==u['multi'],'denominator')
        for k,t in enumerate(rows):
            need(t['k']==k and t['counter']==s['start']+i+2*k and t['binding'] not in seen,'duplicate or moved')
            seen.add(t['binding'])
            used.append(t['counter'])
            distance(t['gradient'],t['gradient'])
            if t['candidates']>1:
                signals += 1
            else:
                need(not any(t['gradient']),'nonzero forced')
        total = [u['reward']*math.fsum(row['gradient'][d] for row in rows) for d in range(64)]
        need(total==u['signed'],'episode reward')
        sums.append(total)
    need(len(used)==len(proof['terms']) and ret['counts']==counts and ret['next']==end
         and ret['used']==sorted(used) and ret['skipped']==sorted(set(range(s['start'],end))-set(used)),
         'retirement')
    gradient = [(a+b)/2 for a,b in zip(*sums)]
    need(gradient==full['gradient'] and full['feedback']==('SIGNAL' if signals else 'SKIP'), 'pair arithmetic')
    if real and 'gradient' in config['expected']:
        need(h(gradient)==config['expected']['gradient'],'prior gradient')
    distance(ind['reference'],gradient)
    return cp,full


def expected(config,data):
    cp,full = validate(config,data)
    m = cp['model']
    if full['feedback']=='SIGNAL':
        v = [math.fsum((g,u/2)) for g,u in zip(full['gradient'],cp['velocity'])]
        w = [math.fsum((x,d*0.24)) for x,d in zip(m['theta'],v)]
        m = dict(m,parent=h(m),theta=w,step=m['step']+1)
        c = dict(cp,model=m,policy=h(m),previous=h(cp),step=m['step'],velocity=v,cursor=full['next'])
    else:
        c = dict(cp,cursor=full['next'])
    return dict(model=h(m),state=h(c),velocity=c['velocity'],theta=m['theta'],
                cursor=c['cursor'],step=c['step'],gradient=h(full['gradient']))


def inputs():
    return dict(parent=read('parent'),independent=read('independent'),proof=read('optimizer-proof'))


def reload(config,data):
    exp = expected(config,data)
    need(read('expected')==exp,'precommit')
    cp,proof,ind = data['parent'],data['proof'],data['independent']
    n = exp['step']
    model,c = read('model-'+str(n)),read('state-'+str(n))
    need(c['model']==model and h(c)==exp['state'] and c['policy']==h(model)==exp['model']
         and n==c['step']==model['step'] and c['seed']==110 and c['cursor']==exp['cursor']
         and c['optimizer']==OPT and model['base']==cp['model']['base'], 'checkpoint')
    g = ind['reference']
    if proof['full']['feedback']=='SIGNAL':
        need(c['previous']==h(cp) and model['parent']==cp['policy'], 'lineage')
        v = [x*.5+y for x,y in zip(cp['velocity'],g)]
        w = [x+.24*y for x,y in zip(cp['model']['theta'],v)]
    else:
        need(c==dict(cp,cursor=exp['cursor']),'skip')
        v,w = cp['velocity'],model['theta']
    delta = [y-x for x,y in zip(cp['model']['theta'],model['theta'])]
    return dict(model=h(model),state=h(c),gradientError=distance(proof['full']['gradient'],g),
                velocityError=distance(c['velocity'],v),thetaError=distance(model['theta'],w),
                changed=sum(x!=0 for x in delta),velocityChanged=sum(a!=b for a,b in zip(cp['velocity'],c['velocity'])),
                norm=math.sqrt(math.fsum(d*d for d in delta)),checked=64,cursor=c['cursor'],step=n)


def verify(config,data):
    need(config['domain']=='native' and data==inputs(),'source bytes')
    report = reload(config,data)
    d,claim,it,spent,repeat,r = map(read,('design','claim','intent','spent','reentry','receipt'))
    need(report==read('reload') and h(d)==it['design']==claim['design']==r['design']
         and h(it)==claim['intent'] and h(config)==d['request']==it['request'] and
         claim['binding']==data['proof']['binding'] and h(claim)==spent['claim'] and
         it['proof']==h(data['proof'])==r['proof'] and h(read('expected'))==it['expected'] and
         it['audit']==h(data['independent']) and it['gradient']==h(data['proof']['full']['gradient']),
         'proof chain')
    for path,pin in {**d['files'],**r['files']}.items():
        need(sha((ROOT/path).read_bytes())==pin,'digest '+path)
    need(repeat==dict(cached=h(spent),updates=0,forwards=0,consumed=0) and
         r['updates']==spent['updates']==int(data['proof']['full']['feedback']=='SIGNAL')
         and r['reentryUpdates']==0 and r['activeAuthorization'] is False and r['model']==report['model']
         and r['checkpoint']==report['state'] and r['cursor']==report['cursor']
         and r['parent']==data['parent']['policy'] and r['previous']==h(data['parent'])
         and r['batch']==config['scope']['batch'] and r['denominator']==2 and r['source']==config['capture'][1]
         and r['grant']==config['grant']['binding'] and r['reload']==report,'receipt')
    edge = read('pair')
    with ZipFile(ROOT/edge['update']['file']) as z:
        paths = edge['update']['paths']
        need(len(z.namelist())==4 and set(z.namelist())==set(paths.values()),'bundle')
        for k,f in paths.items():
            need(z.read(f)==(ROOT/f).read_bytes(),'bundle '+k)
    need(sha((ROOT/edge['update']['file']).read_bytes())==edge['update']['sha256']
         and edge['capture']==dict(file=config['capture'][0],sha256=config['capture'][1],path='evidence/native'),
         'pair descriptor')
    return r


if __name__=='__main__':
    sys.addaudithook(stop_writes)
    config = read('request')
    mode = sys.argv[1]
    if mode=='preflight':
        prediction = expected(config,json.load(sys.stdin))
        result = dict(expected=h(prediction),gradient=prediction['gradient'],
                      next=prediction['cursor'],step=prediction['step'])
    elif mode=='expected':
        result = expected(config,inputs())
    elif mode=='reload':
        result = reload(config,inputs())
    elif mode=='verify':
        result = verify(config,json.load(sys.stdin))
    else:
        raise ValueError('mode')
    sys.stdout.buffer.write(enc(result))
