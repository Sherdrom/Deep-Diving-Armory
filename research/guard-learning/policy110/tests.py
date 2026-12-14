"""Preflight only. No optimization, environment rollout or seed search."""
import copy
import math
from head import (need, sha, digest, migrate, validate, forward, log_gradient, start,
                  restore, read, write, encode, validate_input)
from task import CASES, request, probes, bound
from client import invoke


def rejected(func,*args):
    try:
        func(*args)
    except (ValueError,KeyError,TypeError) as e:
        return str(e)
    raise AssertionError('negative fixture accepted')


def gradient_check():
    # Derivative of log likelihood at a fixed nonzero diagnostic parameter vector.
    m=migrate()
    m=dict(m,step=1,parent=digest(m),theta=m['theta'][:56]+[.04*(i-3) for i in range(8)])
    rows,mask=CASES['mask']
    a=2
    analytic=log_gradient(m,rows,mask,a)
    def loss(k,delta):
        w=m['theta'][:]
        w[k]+=delta
        return math.log(forward(dict(m,theta=w),rows,mask)[1][a])
    eps=1e-5
    numerical=[(loss(k,eps)-loss(k,-eps))/(2*eps) for k in range(64)]
    maximum=max(abs(x-y) for x,y in zip(analytic,numerical))
    need(maximum<1e-8 and max(map(abs,analytic[:56]))>.001 and max(map(abs,analytic[56:]))>.01,'gradient')
    return dict(parameters=64,epsilon=eps,maxAbs=maximum)


def preflight(work,out):
    m=migrate()
    initial=out/'initial.json'
    write(initial,m)
    examples=probes()
    errors={}
    answers=invoke(work,initial,[req for name,req in examples])
    for (name,req),answer in zip(examples,answers):
        bound(name,req,answer,m,errors)
    need(len(set(tuple(m['theta'][i:i+6]) for i in range(0,56,7)))==8,'hidden collapse')
    need(answers[8]['index']==answers[10]['index']==0 and answers[8]['target']!=answers[10]['target'],'tie')
    bad={}
    for key,spec in [('version',dict(m,schema='other')),('width',dict(m,theta=m['theta'][:-1])),
                     ('weight',dict(m,theta=[5.]+m['theta'][1:])),('base',dict(m,base=[0]*6)),
                     ('parent',dict(m,parent='bad')),('unknown',dict(m,answer=2))]:
        file=out/(key+'.json')
        write(file,spec)
        bad[key]=[rejected(validate,spec),invoke(work,file,[],reject=True)]
    name,req=examples[1]
    out0=answers[1]
    bad['digest']=invoke(work,initial,[req],expected='f'*64,reject=True)
    for key,mask in [('size',[True]),('none',[False,False]),('type',[1,False])]:
        bad[key]=[rejected(validate_input,CASES[name][0],mask),invoke(work,initial,[dict(req,mask=mask)],reject=True)]
    for key,d in [('seat',dict(req,seat='h1')),('order',dict(req,legal=req['legal'][::-1])),
                  ('frame',dict(req,frame=2)),('counter',dict(req,counter=-1))]:
        bad[key]=invoke(work,initial,[d],reject=True)
    for key,mutation in [('index',dict(index=1-out0['index'])),('mapping',dict(target=999)),
                         ('chance',dict(probability=out0['probability']*.9)),
                         ('draw',dict(draw=0.)),('model',dict(policy='b'*64)),
                         ('ticket',dict(ticket=dict(out0['ticket'],seq=2))),('mask',dict(maskHash='1'*64))]:
        bad[key]=rejected(bound,name,req,dict(out0,**mutation),m)
    stale=copy.deepcopy(out0)
    stale['probability']=stale['evaluation']['probability']=.25
    stale['evaluation']['probabilities']=[.25,.75]
    bad['changedVector']=rejected(bound,name,req,stale,m)
    cp=start()
    bad['checkpoint']=rejected(restore,dict(cp,cursor=3),digest(cp))
    result=dict(cases=len(examples),errors=errors,negative=bad,gradient=gradient_check(),answers=answers)
    write(out/'tests.json',result)
    return result
