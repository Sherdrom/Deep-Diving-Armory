"""Offline crew value network. No data access or native dependencies."""
from hashlib import sha256
import json
from math import exp, sqrt, tanh, log1p, isfinite
from operator import add, mul
from random import Random
import sys

CONFIG = dict(api='crew-value/1', widths=[24,64,32,32,16], candidate=[6,16], coordination=4,
              active=['role','own_bit','executed_duty','changed_room'], mask=[1]*4+[0]*20,
              times=[0,60,120,180,240,300], enabled=['value'], roles=['outpost','hunter'])
RECIPE = dict(seed=86001,steps=16,rate=0.005,beta1=0.9,beta2=0.999,eps=1e-8,
              loss='mean final BCE',init='Glorot uniform, zero biases',optimizer='Adam')
BODY = ('first','second','update','reset','candidate','readout','value')


def check(ok,why):
    if not ok:
        raise ValueError(why)


def dump(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def pin(obj):
    return sha256(dump(obj)).hexdigest()


def fields(d,*expected):
    check(type(d) is dict and set(d)==set(expected),'unexpected fields')


def initialize(config=CONFIG):
    rng = Random(RECIPE['seed'])
    i,a,b,h,o = config['widths']
    f,k = config['candidate']
    def matrix(n,m,zero=False):
        r = sqrt(6/(n+m))
        return [[0. if zero else rng.uniform(-r,r) for _ in range(n)]+[0.] for _ in range(m)]
    return dict(first=matrix(i,a),second=matrix(a,b),update=matrix(b+h,h),reset=matrix(b+h,h),
                candidate=matrix(b+h,h),readout=matrix(h,o),value=matrix(o,1),duty=matrix(o,1,True),
                rank=matrix(o+f,k),utility=matrix(k,1),coord=matrix(o,config['coordination']))


def sigmoid(v):
    u = exp(-abs(v))
    return (1 if v>=0 else u)/(1+u)


def dense(w,x,act=None):
    y = [sum(map(mul,row,x))+row[-1] for row in w]
    return y if act is None else list(map(act,y))


def step(w,x,prev):
    a = dense(w['first'],x,tanh)
    b = dense(w['second'],a,tanh)
    q = b+prev
    z = dense(w['update'],q,sigmoid)
    r = dense(w['reset'],q,sigmoid)
    u = b+list(map(mul,r,prev))
    n = dense(w['candidate'],u,tanh)
    h = [g*p+(1-g)*v for g,p,v in zip(z,prev,n)]
    return h,(x,a,b,prev,q,z,r,u,n)


def heads(w,h,options=(),config=CONFIG):
    v = dense(w['readout'],h,tanh)
    scores = []
    for features,allowed in options:
        check(type(allowed) is bool and len(features)==config['candidate'][0] and all(map(isfinite,features)),'candidate')
        scores.append(dense(w['utility'],dense(w['rank'],v+features,tanh))[0] if allowed else None)
    return dict(value=sigmoid(dense(w['value'],v)[0]),correction=dense(w['duty'],v)[0],
                candidate=scores,coordination=dense(w['coord'],v),enabled=config['enabled'])


def validate(x):
    check(type(x) is list and len(x)==24 and all(type(i) is int and i in (0,1) for i in x)
          and not any(x[4:]),'input mask')


class Memory:
    def __init__(self,weights,config=CONFIG):
        self.w,self.config = weights,config
        self.start()

    def start(self):
        self.slots = {}

    def advance(self,role,x):
        validate(x)
        check(role in (0,1) and x[0]==role,'role binding')
        if role not in self.slots:
            check(x[3]==0,'first change')
            self.slots[role]=(x[:3],[0.]*self.config['widths'][3])
        key,h = self.slots[role]
        check(key==x[:3],'role state')
        h,_ = step(self.w,x,h)
        self.slots[role]=(key,h)
        return h

    def observe(self,role,x,options=()):
        return heads(self.w,self.advance(role,x),options,self.config)


def output(values,branch,legacy):
    """The prototype only enables value. Other outputs are diagnostics."""
    check(branch in ('candidate','coordination','correction','value'),'head')
    return values['value'] if branch=='value' and branch in values['enabled'] else legacy


def duty(table,role,bit,*,extended=False,weights=None):
    # Separate pre-assignment interface. No executed duty or other role's observation.
    check(role in (0,1) and bit in (0,1),'duty')
    base = int(table[bit])
    if extended:
        check(not any(weights['duty'][0]) and 'duty' not in CONFIG['enabled'],'duty must be disabled')
    return base


def validate_batch(x,y=None):
    check(len(x)>0 and len(x)%8==0,'incomplete openings')
    for j,seq in enumerate(x):
        check(len(seq)==6,'prefix')
        for t,row in enumerate(seq):
            validate(row)
            check(row[0]==j%2 and row[:3]==seq[0][:3] and (t or row[3]==0),'sequence identity')
        check(seq[0][2]==int(format(j//2%4,'02b')[j%2]),'duty position')
    if y is not None:
        check(len(y)==len(x) and y[::2]==y[1::2] and all(type(t) is int and t in (0,1) for t in y),'labels')


def zeros(w):
    return {k:[[0.]*len(row) for row in w[k]] for k in BODY}


def gradient(w,x,y):
    # Identical six-frame inputs have one forward and a sum of individual BCE derivatives.
    groups = {}
    for seq,label in zip(x,y):
        k = tuple(tuple(frame) for frame in seq)
        g = groups.setdefault(k,[0,0])
        g[0]+=1
        g[1]+=label
    grad = zeros(w)
    def back(layer,src,d):
        dx = [0.]*len(src)
        for a,weight,row in zip(d,w[layer],grad[layer]):
            row[-1]+=a
            for j,v in enumerate(src):
                row[j]+=v*a
                dx[j]+=weight[j]*a
        return dx
    def dt(d,out):
        return [v*(1-t*t) for v,t in zip(d,out)]
    loss = 0.
    for seq,(count,total) in groups.items():
        h = [0.]*len(w['update'])
        tape = []
        for frame in seq:
            h,cache = step(w,frame,h)
            tape.append(cache)
        v = dense(w['readout'],h,tanh)
        s = dense(w['value'],v)[0]
        loss+=count*(max(0,s)+log1p(exp(-abs(s))))-total*s
        dv = back('value',v,[(count*sigmoid(s)-total)/len(x)])
        dh = back('readout',h,dt(dv,v))
        for frame,a,b,p,q,z,r,u,n in reversed(tape):
            dn = [d*(1-g)*(1-t*t) for d,g,t in zip(dh,z,n)]
            dz = [d*(prev-t)*g*(1-g) for d,prev,t,g in zip(dh,p,n,z)]
            du = back('candidate',u,dn)
            dr = [v*prev*g*(1-g) for v,prev,g in zip(du[len(b):],p,r)]
            dq = list(map(add,back('update',q,dz),back('reset',q,dr)))
            da = back('second',a,dt([s+t for s,t in zip(du,dq)],b))
            back('first',frame,dt(da,a))
            dh = [d*g+v*f+t for d,g,v,f,t in zip(dh,z,du[len(b):],r,dq[len(b):])]
    return loss/len(x),grad


def predict(w,x,config=CONFIG):
    validate_batch(x)
    mem = Memory(w,config)
    pred,reset = [],[]
    for i,seq in enumerate(x):
        if not i%2:
            mem.start()
        for row in seq:
            state = mem.advance(i%2,row)
        pred.append(heads(w,state,config=config)['value'])
        # Every step starts at zero. Only the last prediction is retained.
        for row in seq:
            h,_ = step(w,row,[0.]*len(w['reset']))
        reset.append(heads(w,h,config=config)['value'])
    return dict(value=pred,reset=reset)


def probe(w,config=CONFIG):
    mem = Memory(w,config)
    ranks = [([1,0,0,0,0,0],True),([0]*6,False),([0,1,0,0,0,0],True)]
    return [mem.observe(1,[1,0,1,z]+[0]*20,ranks) for z in (0,1,0,1,1,0)]


def train(x,y,config=CONFIG):
    validate_batch(x,y)
    w = initialize(config)
    initial = pin(w)
    m,v = zeros(w),zeros(w)
    history = []
    b,c = RECIPE['beta1'],RECIPE['beta2']
    for i in range(1,RECIPE['steps']+1):
        loss,g = gradient(w,x,y)
        for name in BODY:
            for row,mr,vr,dr in zip(w[name],m[name],v[name],g[name]):
                for j,d in enumerate(dr):
                    mr[j]=b*mr[j]+(1-b)*d
                    vr[j]=c*vr[j]+(1-c)*d*d
                    row[j]-=RECIPE['rate']*(mr[j]/(1-b**i))/(sqrt(vr[j]/(1-c**i))+RECIPE['eps'])
        history.append(dict(iteration=i,bce=loss,gradient=g,after=pin(w)))
    model = dict(config=config,recipe=RECIPE,weights=w,initial=initial,train=pin(dict(x=x,y=y)))
    return dict(model=model,steps=history,identity=pin(model),probe=probe(w,config))


def worker(job):
    fields(job,'operation','payload')
    op,d = job['operation'],job['payload']
    if op=='fit':
        fields(d,'x','y')
        return train(**d)
    if op=='initial':
        fields(d)
        return initialize()
    check(op=='infer','operation')
    fields(d,'x','model','identity')
    model = d['model']
    check(pin(model)==d['identity'] and model['config']==CONFIG and model['recipe']==RECIPE,'reload')
    w = model['weights']
    return dict(predictions=predict(w,d['x']),probe=probe(w),identity=pin(model))


if __name__=='__main__':
    def restrict(event,args):
        if event in ('open','os.system','subprocess.Popen') or event.startswith('socket.'):
            raise RuntimeError('stdin only')
    sys.addaudithook(restrict)
    sys.stdout.buffer.write(dump(worker(json.load(sys.stdin))))
