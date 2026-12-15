"""G3 behavioral replay and readout calculus. No optimizer or persistent state."""
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'validation_graph'))
import reference as ref

PIN = '90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a'
BATCH = 'g3-first-100-001'
TAGS = tuple(f'{lane}{i}' for lane in 'abcd' for i in range(25))
SEATS = ('h0','h1')
DENOMINATOR = len(TAGS)*len(SEATS)
TOL = 2e-11
require, finite = ref.require, ref.finite


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',',':'), allow_nan=False)+'\n').encode()


def sha(raw):
    return sha256(raw).hexdigest()


def checked(path, expected):
    raw = path.read_bytes()
    require(sha(raw)==expected, 'digest '+path.name)
    return raw


def parents():
    cfg = ref.strict(checked(ROOT/'intent_batch/contract.json', PIN))
    exact([cfg['batch'],cfg['tags'],cfg['roles'],cfg['learning']['denominator']],
          [BATCH,list(TAGS),list(SEATS),DENOMINATOR],'contract layout')
    w = ref.model((ROOT/'intent_graph/model.json').read_bytes(),cfg['graphModel'])
    checked(ROOT/'intent_modules/model.json', cfg['modulesModel'])
    return cfg,w


def exact(a,b,why):
    require(ref.same(a,b),why)


def near(a,b,why,tol=TOL):
    if b is None:
        require(a is None, why)
    else:
        ref.match(a,b,why,tol)


def positive(i):
    return type(i) is int and i>0


def uniform(tag, seat, draw):
    require(tag in TAGS and seat in SEATS and positive(draw),'draw identity')
    raw = f'dda-g3-first/1|{tag}|{seat}|{draw}'.encode('ascii')
    return (int(sha(raw)[:13],16)+.5)/2**52


def categorical(prob,u):
    acc = 0.
    for k,mass in enumerate(prob):
        acc += mass
        if acc>u:
            return k
    return len(prob)-1


def behavior(*,tag,seat,nextDraw,cueUsed,keep,keepScore,legal,mask,scores,signal):
    """Use positions in the original legal array. None denotes keep; -1 is empty."""
    require(tag in TAGS and seat in SEATS and type(cueUsed) is bool and positive(nextDraw),'scope')
    require(type(legal) is type(scores) is type(mask) is list and
            len(legal)==len(mask)==len(scores)<=64 and all(map(positive,legal)) and
            len(set(legal))==len(legal) and all(type(x) is bool for x in mask)
            and all(map(finite,scores)), 'domain')
    require((keep is None and keepScore is None) or positive(keep) and finite(keepScore),'keep')
    if signal is not None:
        require(positive(signal['goal']) and type(signal['confirmed']) is type(signal['covered']) is bool,
                'signal')
    clue = None if signal is None else signal['goal']
    # Tuple order is significant for ties, serial summation and inverse CDF.
    actions = [] if keep is None else [(None,keep,'keep',keepScore)]
    for j,(room,allowed,value) in enumerate(zip(legal,mask,scores)):
        if allowed:
            require(room!=keep,'unmasked keep duplicate')
            actions.append((j,room,'investigate' if room==clue else 'patrol',value))
    require(actions or not legal,'nonempty_domain_without_choice')
    if not actions:
        reason = 'empty'
    elif len(actions)==1:
        reason = 'forced'
    elif keep is None:
        reason = 'open'
    elif (not cueUsed and signal is not None and signal['confirmed'] and not signal['covered']
          and any(a[2]=='investigate' for a in actions)):
        reason = 'cue'
    else:
        reason = 'greedy'
    g = dict(schema='intent-behavior/1', contract=PIN, tag=tag, reason=reason, draw=None,
             u=None,pKeep=None,p=[0.]*len(legal),chosenProb=None,logProb=None)
    if not actions:
        return dict(choice='empty',goal=None,index=-1,g3=g)
    if reason in ('open','cue'):
        sizes = Counter(a[2] for a in actions)
        logits = [v-math.log(sizes[group]) for _,_,group,v in actions]
        peak = max(logits)
        masses = [math.exp(x-peak) for x in logits]
        scale = 0.
        for mass in masses:
            scale += mass
        probs = [x/scale for x in masses]
        g.update(draw=nextDraw,u=uniform(tag,seat,nextDraw))
        k = categorical(probs,g['u'])
    else:
        k = max(range(len(actions)),key=lambda i:actions[i][3])
        probs = [float(i==k) for i in range(len(actions))]
    for (j,_,_,_),p in zip(actions,probs):
        if j is None:
            g['pKeep'] = p
        else:
            g['p'][j] = p
    require(probs[k]>0,'nonpositive chosen probability')
    g.update(chosenProb=probs[k],logProb=math.log(probs[k]))
    j,goal,choice,_ = actions[k]
    return dict(choice=choice,goal=goal,index=j,g3=g)


def verify_decision(d, expected):
    for key in ('choice','goal','index'):
        exact(d[key],expected[key],'selected '+key)
    g, want = d['g3'], expected['g3']
    require(type(g) is dict and g.keys()==want.keys(),'behavior fields')
    for key in ('schema','contract','tag','reason','draw'):
        exact(g[key],want[key],'behavior '+key)
    for key in ('u','pKeep','p','chosenProb','logProb'):
        near(g[key],want[key],'behavior '+key,0 if key=='u' else 2e-12)
    for a,b in zip([g['pKeep'],*g['p']],[want['pKeep'],*want['p']]):
        if b is not None:
            require(0<=a<=1 and (a==0)==(b==0) and (b!=1 or a==1),'probability support')
    if want['chosenProb'] is not None:
        require(0<g['chosenProb']<=1 and g['logProb']<=0,'chosen probability')
        near(g['chosenProb'], g['pKeep'] if expected['index'] is None else g['p'][expected['index']],
             'probability identity',0)
        if g['draw'] is not None:
            # A tiny accepted drift in a recorded probability must not cross the CDF.
            options = ([] if g['pKeep'] is None else [(None,g['pKeep'])])
            options += [(i,p) for i,p in enumerate(g['p']) if p>0]
            k = categorical([p for _,p in options],g['u'])
            exact(options[k][0],expected['index'],'recorded CDF changed action')


def dot(row,vec):
    require(len(row)==len(vec),'readout width')
    return math.fsum(x*y for x,y in zip(row,vec))


def hidden(weights,inputs):
    return [math.tanh(dot(row,inputs+[1.])) for row in weights]


def readouts(w,obs,out,b):
    """Exact activations feeding the 32 non-bias score weights and 32+1 value units."""
    g = b['g3']
    require(g['reason'] in ('open','cue'),'not sampled')
    options = [] if obs['goal'] is None else [(None,obs['goal'],g['pKeep'],out['keepScore'])]
    by_room = {room:i for i,room in enumerate(obs['ids'])}
    options.extend((j,by_room[room],g['p'][j],out['scores'][j])
                   for j,room in enumerate(obs['legal']) if obs['mask'][j])
    values = hidden(w['critic'],out['fused'])+[1.]
    near(dot(w['value'][0],values),out['value'],'critic')
    acts, probs, idx = [], [], None
    for j,i,p,s in options:
        x = obs['x'][i]
        a = hidden(w['actor'],out['fused']+out['nodes'][i]+x+[x[9],x[10]*(1-x[9])])
        near(dot(w['score'][0],a+[1.]),s,'actor')
        if j==b['index']:
            idx=len(acts)
        acts.append(a)
        probs.append(p)
    require(idx is not None and len(acts)>=2, 'readout selection')
    near(math.fsum(probs),1.,'mass',2e-12)
    return acts, probs, idx, values


def credit(acts,probs,idx,values,v,frame,end,win):
    """Derivative of loss. V contributes only to critic, never through the advantage."""
    require(type(win) is bool and 0<=frame<=end<=5400,'clock')
    reward = (1. if win else -1.) * .99**((end-frame)/60.)
    logp = math.log(probs[idx])
    diff = v-reward
    actor = [diff*(col[idx]-dot(col,probs)) for col in zip(*acts)]
    critic = [diff*x for x in values]
    require(len(actor)==32 and len(critic)==33 and all(map(finite,actor+critic)),'readout dimension')
    return dict(R=reward,V=v,logProb=logp,policy=diff*logp,baseline=.5*diff*diff,
                gradient=actor+critic)


def contribution(terms):
    """Unnormalised totals. A seat/game without opportunities adds zero."""
    return (math.fsum(t['policy'] for t in terms),math.fsum(t['baseline'] for t in terms),
            *(math.fsum(t['gradient'][j] for t in terms) for j in range(65)))


def combine(totals,count):
    require(len(totals)==len(TAGS),'incomplete totals')
    require(count>0,'no sampled decisions')
    actor,critic,*grad = (math.fsum(col)/DENOMINATOR for col in zip(*totals))
    require(len(grad)==65 and all(map(finite,grad)), 'batch gradient')
    norm = math.sqrt(dot(grad,grad))
    factor = 1./max(1.,norm)
    return dict(denominator=DENOMINATOR,samples=count,actorLoss=actor,valueLoss=critic,
                loss=actor+critic,gradient=grad,norm=norm,clipFactor=factor,
                clipped=[x*factor for x in grad])
