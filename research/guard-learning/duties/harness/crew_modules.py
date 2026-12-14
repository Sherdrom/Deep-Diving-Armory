"""Name-bound extension registry and crew-value/2 offline checkpoints."""
from copy import deepcopy
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from random import Random
import re

from harness import crew_gru as v1
from harness.crew_gru import check, fields, dump, pin

PARENT = 'd2037e07bfdfa6eb76b252240b7bae07b453962aaccfc356edbed4c2413d9efc'
FORMAT = 'crew-value/2'
INPUTS = tuple(v1.CONFIG['active'])
BASE = dict(encoder1=['first'],encoder2=['second'],gru=['reset','update','candidate'],readout=['readout'])
HEADS = dict(value=('binary',[1],['value']), correction=('linear',[1],['duty']),
             candidate=('masked',['K',6,1],['rank','utility']),coordination=('linear',[4],['coord']))
DEFAULT = sorted(['feature.'+s for s in INPUTS]+['head.value'])
OPT = dict(kind='Adam',rate=0.005,beta1=0.9,beta2=0.999,epsilon=1e-8,weight_decay=0.0)


def ordered(names):
    items=list(names)
    check(len(items)==len(set(items)),'duplicate module')
    return sorted(items)


class Registry:
    """Code declares approved types before loading. A file cannot register a plugin."""
    def __init__(self):
        self.extra={}

    def add(self,name,kind,width=1,version=1):
        check(type(version) is int and version>0 and type(width) is int and 1<=width<=64,'descriptor')
        check(re.fullmatch(r'[a-z][a-z0-9_]*',name) and name!='enabled' and kind in ('feature','binary'),'extension kind')
        if kind=='binary':
            check(width==1,'binary width')
        q=('feature.' if kind=='feature' else 'head.')+name
        check(q not in self.extra and name not in (INPUTS if kind=='feature' else HEADS),'name conflict')
        self.extra[q]=dict(kind=kind,width=width,version=version)
        return self

    def layout(self,n):
        check(type(n) is int and n in (64,96),'unsupported width')
        shapes=dict(first=[n,25],second=[32,n+1],update=[32,65],reset=[32,65],candidate=[32,65],
                    readout=[16,33],value=[1,17],duty=[1,17],coord=[4,17],rank=[16,23],utility=[1,17])
        columns=list(INPUTS)+['reserved.'+str(i) for i in range(4,24)]
        modules={}
        def register(q,kind,shape,names,missing,version=1):
            modules[q]=dict(version=version,kind=kind,shape=shape,owns={k:shapes[k] for k in names},
                            missing=missing,default_on=q in DEFAULT or q in BASE)
        for k in INPUTS:
            register('feature.'+k,'bit',[1],[],'required')
        for name,keys in BASE.items():
            register(name,'shared',[shapes[k] for k in keys],keys,'required')
        for name,(kind,shape,names) in HEADS.items():
            register('head.'+name,kind,shape,names,'legacy')
        for q,decl in sorted(self.extra.items()):
            k=decl['width']
            if decl['kind']=='feature':
                shapes[q]=[n,k]
                columns.extend(q+'.'+str(i) for i in range(k))
                register(q,'adapter',[k],[q],'zero',decl['version'])
            else:
                shapes[q]=[1,17]
                register(q,'binary',[1],[q],'legacy',decl['version'])
        return modules,columns,shapes


def zeros(n,k):
    return [[0.]*k for _ in range(n)]


def numeric(v):
    return type(v) in (float,int) and isfinite(v)


def matrix(a,shape):
    n,k=shape
    check(type(a) is list and len(a)==n and all(type(r) is list and len(r)==k and
          all(type(t) is float and isfinite(t) for t in r) for r in a),'tensor shape or value')


def trial_parent():
    # Synthetic fixture is a different format lineage with a single, fixed test identity.
    return dict(config=v1.CONFIG,weights=v1.initialize(),fixture=True)


def origin(fixture):
    return pin(trial_parent()) if fixture else PARENT


def mask(columns,enabled):
    return [int(('feature.'+c if j<4 else c.rsplit('.',1)[0]) in enabled)
            for j,c in enumerate(columns)]


def plan(modules,objective,selected):
    check(objective in modules and objective.startswith('head.'),'objective')
    names=ordered(selected)
    check(names and all(q in modules and modules[q]['owns'] and
          (not q.startswith('head.') or q==objective) for q in names),'train set')
    return dict(loss=objective,selected=names)


def validate(s,registry,fixture):
    fields(s,'format','fixture','parent','width','modules','columns','mask','enabled','training',
           'weights','optimizer','moments','history')
    check(s['format']==FORMAT and s['fixture'] is fixture and s['parent']==origin(fixture),'parent or format')
    modules,columns,shapes=registry.layout(s['width'])
    check(dump(s['modules'])==dump(modules) and columns==s['columns'],'descriptor or column order')
    check(ordered(s['enabled'])==s['enabled'] and set(s['enabled'])<=set(modules)-set(BASE)
          and dump(s['mask'])==dump(mask(columns,s['enabled'])),'activation mask')
    if s['training'] is not None:
        fields(s['training'],'loss','selected')
        check(plan(modules,s['training']['loss'],s['training']['selected'])==s['training'],'selection')
    check(s['optimizer']==OPT and set(s['weights'])==set(shapes) and set(s['moments'])<=set(shapes),'state keys')
    for name,shape in shapes.items():
        matrix(s['weights'][name],shape)
        if name in s['moments']:
            slot=s['moments'][name]
            fields(slot,'t','m','v')
            check(type(slot['t']) is int and slot['t']>0,'clock')
            for k in ('m','v'):
                matrix(slot[k],shape)
            check(all(x>=0 for row in slot['v'] for x in row),'second moment')
    events=s['history']
    check(events and events[0]==dict(op='import-v1',source=s['parent'],optimizer='fresh'),'origin event')
    active=set()
    width=64
    for e in events[1:]:
        fields(e,'op','source','names')
        check(re.fullmatch('[0-9a-f]{64}',e['source']) and e['names']==ordered(e['names']),'migration')
        names=set(e['names'])
        if e['op']=='attach':
            check(names and not names&active,'attachment')
            active.update(names)
        elif e['op']=='remove':
            check(names and names<=active,'removal')
            active-=names
        else:
            check(e['op']=='64-to-96' and width==64 and not names,'migration path')
            width=96
    check(width==s['width'] and active==set(registry.extra),'migration outcome')


class Model:
    def __init__(self,state,registry,fixture=False):
        validate(state,registry,fixture)
        self.registry=deepcopy(registry)
        self.state=deepcopy(state)
        self.fixture=fixture

    @classmethod
    def import_v1(cls,obj,*,fixture=False):
        check(pin(obj)==origin(fixture) and obj['config']==v1.CONFIG,'untrusted v1')
        reg=Registry()
        modules,columns,_=reg.layout(64)
        return cls(dict(format=FORMAT,parent=pin(obj),fixture=fixture,width=64,modules=modules,
            columns=columns,mask=mask(columns,DEFAULT),enabled=DEFAULT,training=None,weights=obj['weights'],
            optimizer=OPT,moments={},history=[dict(op='import-v1',source=pin(obj),optimizer='fresh')]),reg,fixture)

    def save(self,path):
        validate(self.state,self.registry,self.fixture)
        data=dump(self.state)
        with Path(path).open('xb') as f:
            f.write(data)
        return sha256(data).hexdigest()

    @classmethod
    def load(cls,path,expected,registry,*,fixture=False):
        data=Path(path).read_bytes()
        check(sha256(data).hexdigest()==expected,'checkpoint digest')
        obj=json.loads(data)
        check(dump(obj)==data,'noncanonical checkpoint')
        return cls(obj,registry,fixture)

    def status(self,name):
        s=self.state
        check(name in s['modules'],'unknown module')
        return dict(descriptor=deepcopy(s['modules'][name]),inference=name in BASE or name in s['enabled'],
                    train=s['training'] is not None and name in s['training']['selected'])

    def enable(self,name,on=True):
        s=self.state
        check(name in s['modules'] and name not in BASE and type(on) is bool,'unknown or required')
        enabled=set(s['enabled'])
        (enabled.add if on else enabled.discard)(name)
        s['enabled']=sorted(enabled)
        s['mask']=mask(s['columns'],s['enabled'])
        return self

    def select(self,objective=None,selected=()):
        self.state['training']=None if objective is None and not selected else plan(self.state['modules'],objective,selected)
        return self

    def adapt(self,target):
        """Attach OR unload external modules, explicitly. Never silently remap a checkpoint."""
        s=deepcopy(self.state)
        a,b=self.registry.extra,target.extra
        check(all(a[k]==b[k] for k in a.keys() & b.keys()),'version or dimension change')
        plus,minus=b.keys()-a.keys(),a.keys()-b.keys()
        check(bool(plus)!=bool(minus),'one migration at a time')
        s['history'].append(dict(op='attach' if plus else 'remove',source=pin(self.state),names=sorted(plus or minus)))
        s['modules'],s['columns'],shapes=target.layout(s['width'])
        for q in plus:
            s['weights'][q]=zeros(*shapes[q])
        for q in minus:
            del s['weights'][q]
            s['moments'].pop(q,None)
        s['training']=None
        s['enabled']=sorted(set(s['enabled'])-minus)
        s['mask']=mask(s['columns'],s['enabled'])
        return Model(s,target,self.fixture)

    def widen(self,width):
        check(self.state['width']==64 and type(width) is int and width==96,'only 64-to-96')
        s=deepcopy(self.state)
        s['history'].append(dict(op='64-to-96',source=pin(self.state),names=[]))
        s['width']=width
        s['modules'],_,_=self.registry.layout(width)
        rng=Random(87001)
        for name in ['first','second']+sorted(k for k in self.registry.extra if k.startswith('feature.')):
            tensors=[s['weights'][name]]
            if name in s['moments']:
                tensors.extend(s['moments'][name][key] for key in ('m','v'))
            for i,t in enumerate(tensors):
                if name=='second':
                    for row in t:
                        row[-1:-1]=[0.]*32
                elif name=='first' and not i:
                    t.extend([[rng.uniform(-0.1,0.1) for _ in range(4)]+[0.]*21 for _ in range(32)])
                else:
                    t.extend(zeros(32,len(t[0])))
        return Model(s,self.registry,self.fixture)


class Session:
    """A snapshot per caller. start() clears both private recurrent states."""
    def __init__(self,model):
        self.s=deepcopy(model.state)
        self.w=self.s['weights']
        self.adapters=sorted(k for k in self.w if k.startswith('feature.'))
        first=self.w['first']
        self.w['first']=[r[:-1]+[v for name in self.adapters for v in self.w[name][i]]+[r[-1]]
                         for i,r in enumerate(first)]
        self.start()

    def start(self):
        self.memory={}

    def pack(self,role,frame,training=False):
        check(type(role) is int and role in (0,1) and type(frame) is dict and
              set(INPUTS)<=frame.keys()<=set(INPUTS)|{q[8:] for q in self.adapters},'input fields')
        raw=[frame[k] for k in INPUTS]
        v1.validate(raw+[0]*20)
        check(raw[0]==role,'wrong role')
        x=raw+[0]*20
        for q in self.adapters:
            size=self.s['modules'][q]['shape'][0]
            data=frame.get(q[8:],[0.]*size)
            check(type(data) is list and len(data)==size and all(map(numeric,data)),'feature shape')
            use=training and q in self.s['training']['selected']
            x.extend(data if use or q in self.s['enabled'] else [0.]*size)
        for i in range(4):
            if not self.s['mask'][i]:
                x[i]=0
        return raw,x

    def advance(self,role,frame,training=False):
        raw,x=self.pack(role,frame,training)
        ident,h=self.memory.get(role,(raw[:3],[0.]*32))
        check((role in self.memory or raw[3]==0) and raw[:3]==ident,'sequence order or role')
        h,cache=v1.step(self.w,x,h)
        self.memory[role]=(ident,h)
        return h,cache

    def observe(self,role,frame,options=()):
        h,_=self.advance(role,frame)
        out=v1.heads(self.w,h,options)
        out['enabled']=[k[5:] for k in self.s['enabled'] if k.startswith('head.')]
        v=v1.dense(self.w['readout'],h,v1.tanh)
        for q in self.s['modules']:
            if q.startswith('head.') and q[5:] not in HEADS:
                out[q[5:]]=v1.sigmoid(v1.dense(self.w[q],v)[0])
        return out

    @staticmethod
    def output(raw,branch,fallback):
        return raw[branch] if branch in raw['enabled'] else fallback

    @staticmethod
    def duty(table,role,own_bit):
        # Opening assignment is always the frozen, pre-assignment interface.
        return v1.duty(table,role,own_bit)
