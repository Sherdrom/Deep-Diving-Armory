"""Named losses and explicit gradient ownership. Full sequence BPTT, no frozen clocks."""
from copy import deepcopy
from math import exp,isfinite,log1p,sqrt,tanh
from harness.crew_modules import Session,check,fields,numeric,validate,v1,zeros


def gradients(model,batch):
    s=model.state
    choice=s['training']
    check(choice and batch,'explicit training selection required')
    name=choice['loss']
    desc=s['modules'][name]
    kind=desc['kind']
    session=Session(model)
    w=session.w
    selected={k for q in choice['selected'] for k in s['modules'][q]['owns']}
    grad={k:zeros(len(s['weights'][k]),len(s['weights'][k][0])) for k in sorted(selected)}
    needs_body=any(not q.startswith('head.') for q in choice['selected'])
    def back(key,src,d):
        # Only the selected tensors own derivatives. A frozen layer can transmit an adjoint.
        dx=[0.]*len(src)
        for i,(a,row) in enumerate(zip(d,w[key])):
            for j,v in enumerate(src):
                dx[j]+=row[j]*a
            if key in selected:
                bucket=grad[key][i]
                size=len(bucket)-1
                for j in range(size):
                    bucket[j]+=src[j]*a
                bucket[-1]+=a
            if key=='first':
                pos=24
                for adapter in session.adapters:
                    n=len(w[adapter][i])
                    if adapter in selected:
                        for j in range(n):
                            grad[adapter][i][j]+=a*src[pos+j]
                    pos+=n
        return dx

    def dtanh(d,y):
        return [v*(1-z*z) for v,z in zip(d,y)]

    loss=0.
    for sample in batch:
        fields(sample,'frames','target',*(['option'] if kind=='masked' else []))
        check(sample['frames'],'empty sequence')
        session.start()
        tape=[]
        for frame in sample['frames']:
            h,cache=session.advance(frame['role'],frame,training=True)
            tape.append(cache)
        u=v1.dense(w['readout'],h,tanh)
        y=sample['target']
        if kind=='binary':
            check(numeric(y) and 0<=y<=1,'binary label')
            key=next(iter(desc['owns']))
            z=v1.dense(w[key],u)[0]
            loss+=max(z,0)+log1p(exp(-abs(z)))-y*z
            du=back(key,u,[(v1.sigmoid(z)-y)/len(batch)])
        elif kind=='masked':
            option,valid=sample['option']
            check(valid is True and len(option)==6 and all(map(numeric,option)) and numeric(y),'legal option')
            a=v1.dense(w['rank'],u+option,tanh)
            delta=v1.dense(w['utility'],a)[0]-y
            loss+=delta*delta/2
            da=back('utility',a,[delta/len(batch)])
            du=back('rank',u+option,dtanh(da,a))[:len(u)]
        else:
            key=next(iter(desc['owns']))
            check(type(y) is list and len(y)==len(w[key]) and all(map(numeric,y)),'vector label')
            delta=[z-t for z,t in zip(v1.dense(w[key],u),y)]
            loss+=sum(v*v for v in delta)/2
            du=back(key,u,[v/len(batch) for v in delta])
        if not needs_body:
            continue
        dh=back('readout',h,dtanh(du,u))
        for x,a,b,p,q,z,r,joint,n in reversed(tape):
            dn=dtanh([v*(1-g) for v,g in zip(dh,z)],n)
            dz=[v*(prev-new)*g*(1-g) for v,prev,new,g in zip(dh,p,n,z)]
            dj=back('candidate',joint,dn)
            dr=[v*prev*g*(1-g) for v,prev,g in zip(dj[len(b):],p,r)]
            dq=[i+j for i,j in zip(back('reset',q,dr),back('update',q,dz))]
            db=[i+j for i,j in zip(dj,dq)]
            da=back('second',a,dtanh(db,b))
            back('first',x,dtanh(da,a))
            dh=[v*g+i*f+j for v,g,i,f,j in zip(dh,z,dj[len(b):],r,dq[len(b):])]
    check(isfinite(loss) and all(isfinite(v) for t in grad.values() for row in t for v in row),'nonfinite gradient')
    return loss/len(batch),grad


def update(model,batch):
    """One full-batch Adam step. Allocate new selected tensors; never mutate a frozen reference."""
    s=model.state
    validate(s,model.registry,model.fixture)
    loss,grad=gradients(model,batch)
    opt=s['optimizer']
    b,c=opt['beta1'],opt['beta2']
    weights=s['weights'].copy()
    moments=s['moments'].copy()
    for key,deriv in grad.items():
        rows,cols=len(deriv),len(deriv[0])
        slot=deepcopy(moments[key]) if key in moments else dict(t=0,m=zeros(rows,cols),v=zeros(rows,cols))
        t=slot['t']=slot['t']+1
        target=zeros(rows,cols)
        for i,row in enumerate(deriv):
            m,v=slot['m'][i],slot['v'][i]
            for j,d in enumerate(row):
                m[j]=b*m[j]+(1-b)*d
                v[j]=c*v[j]+(1-c)*d*d
                target[i][j]=weights[key][i][j]-opt['rate']*(m[j]/(1-b**t))/(sqrt(v[j]/(1-c**t))+opt['epsilon'])
        weights[key],moments[key]=target,slot
    new=dict(s,weights=weights,moments=moments)
    validate(new,model.registry,model.fixture)
    model.state=new
    return dict(loss=loss,gradient=grad)
