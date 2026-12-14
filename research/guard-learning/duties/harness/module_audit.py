"""Independent formulas and checkpoint comparisons. No experiment update code imported."""
from copy import deepcopy
from math import exp,fsum,isfinite,log,sqrt,tanh
import json
from operator import mul
from pathlib import Path
import sys

from harness import crew_modules as core,crew_gru as v1,crew_example as ex,module_study as flow
from harness.crew_gru import dump,check,fields,pin


def distance(a,b):
    if type(a) is list:
        check(type(b) is list and len(a)==len(b),'shape')
        return max((distance(x,y) for x,y in zip(a,b)),default=0.)
    if type(a) is dict:
        check(a.keys()==b.keys(),'keys')
        return max(distance(a[k],b[k]) for k in a)
    if isinstance(a,float):
        check(isfinite(b),'numeric')
        return abs(a-b)
    check(a==b,'discrete output')
    return 0.


def reference(state,frames):
    # An independent scalar forward. Never materialize virtual columns or use compiled sessions.
    weights=state['weights']
    def affine(k,x):
        return [fsum(map(mul,row,x))+row[-1] for row in weights[k]]
    def sig(x):
        return 1/(1+exp(-x))
    h=[0.]*32
    for f in frames:
        x=[f[key] for key in ('role','own_bit','executed_duty','changed_room')]
        pre=affine('first',x)
        extra=f['stay_fraction'][0]
        a=[tanh(v+extra*row[0]) for v,row in zip(pre,weights[ex.FEATURE])]
        b=list(map(tanh,affine('second',a)))
        z=list(map(sig,affine('update',b+h)))
        r=list(map(sig,affine('reset',b+h)))
        n=list(map(tanh,affine('candidate',b+list(map(mul,h,r)))))
        h=[nb+(old-nb)*k for old,nb,k in zip(h,n,z)]
    v=list(map(tanh,affine('readout',h)))
    return {'head.value':sig(affine('value',v)[0]),ex.HEAD:sig(affine(ex.HEAD,v)[0])}


def loss(state,objective):
    items=ex.batch(objective)
    total=[]
    for item in items:
        score=reference(state,item['frames'])[objective]
        total.append(-log(score if item['target'] else 1-score))
    return fsum(total)/len(items)


def backward_check(state,objective,gradient):
    errors={}
    for layer,rows in gradient.items():
        _,i,j=max((abs(v),i,j) for i,row in enumerate(rows) for j,v in enumerate(row)
                  if (layer==ex.FEATURE or j<len(row)-1) and
                     (layer not in ('candidate','reset','update') or j>=32))
        w=state['weights'][layer][i]
        saved=w[j]
        w[j]=saved+1e-5
        plus=loss(state,objective)
        w[j]=saved-1e-5
        minus=loss(state,objective)
        w[j]=saved
        err=abs((plus-minus)/2e-5-rows[i][j])
        check(err<2e-7,'gradient '+layer)
        errors[layer]=err
    return errors


def outputs(model,extra=True):
    engine=core.Session(model)
    result=[]
    for sample in ex.batch(ex.HEAD):
        engine.start()
        for i,entry in enumerate(sample['frames']):
            x=entry if extra else {k:v for k,v in entry.items() if k!='stay_fraction'}
            result.append(engine.observe(x['role'],x,ex.options(i)))
    return result


def assess(before,after,ledger,objective,selected,tensors,count):
    fields(ledger,'objective','selected','dataset','steps')
    check(ledger['dataset']==pin(ex.batch(objective)) and ledger['objective']==objective
          and ledger['selected']==[selected] and len(ledger['steps'])==count,'branch')
    seed=deepcopy(before.state)
    end=after.state
    seed['training']=dict(loss=objective,selected=[selected])
    frozen=set(seed['weights'])-set(tensors)
    def frozen_key(s):
        return pin({k:[s['weights'][k],s['moments'].get(k)] for k in frozen})
    check(frozen_key(seed)==frozen_key(end),'frozen parameters or momentum changed')
    changed={key for key,mat in seed['weights'].items() if dump(mat)!=dump(end['weights'][key])}
    check(changed==set(tensors),'selected movement')
    initial=loss(seed,objective)
    errors=backward_check(seed,objective,ledger['steps'][0]['gradient'])
    clocks={}
    for record in ledger['steps']:
        fields(record,'loss','gradient','after')
        check(set(record['gradient'])==changed and abs(record['loss']-loss(seed,objective))<1e-11,'loss/gradient keys')
        for k,rows in record['gradient'].items():
            mat=seed['weights'][k]
            check(len(rows)==len(mat) and all(len(a)==len(b) for a,b in zip(mat,rows)),'gradient dimensions')
            if k not in seed['moments']:
                seed['moments'][k]=dict(t=0,m=[[0.]*len(r) for r in mat],v=[[0.]*len(r) for r in mat])
            slot=seed['moments'][k]
            slot['t']+=1
            t=slot['t']
            clocks[k]=t
            for i,row in enumerate(rows):
                for j,g in enumerate(row):
                    m=slot['m'][i][j]=.9*slot['m'][i][j]+(1-.9)*g
                    v=slot['v'][i][j]=.999*slot['v'][i][j]+(1-.999)*g*g
                    mat[i][j]-=.005*(m/(1-.9**t))/(sqrt(v/(1-.999**t))+1e-8)
        check(pin(seed)==record['after'],'Adam ledger')
    check(dump(seed)==dump(end),'unexpected state change')
    final=loss(end,objective)
    left,right=outputs(before),outputs(after)
    differences={k:max(distance(x[k],y[k]) for x,y in zip(left,right)) for k in left[0] if k!='enabled'}
    if selected.startswith('head.'):
        check(final<initial and {k for k,v in differences.items() if v}=={selected[5:]},'head isolation')
    if selected==ex.FEATURE:
        check(differences['value']>0 and final<initial and outputs(before,False)==outputs(after,False),'projection')
    return dict(start=initial,end=final,iterations=count,updated=sorted(changed),clocks=clocks,
                frozen=frozen_key(end),unchanged=len(frozen),max_change=differences,fd_error=errors)


def compare(legacy,models):
    original=v1.Memory(legacy['weights'])
    sessions={k:core.Session(models[k]) for k in ('imported','attached','active','project','wide')}
    worst={k:0. for k in sessions}
    seen=set()
    for seq in ex.all_prefixes():
        role=seq[0]['role']
        original.start()
        for engine in sessions.values():
            engine.start()
        seen.add((role,seq[0]['own_bit'],seq[0]['executed_duty'],tuple(x['changed_room'] for x in seq)))
        for i,frame in enumerate(seq):
            x=[frame[k] for k in v1.CONFIG['active']]+[0]*20
            opts=ex.options(i)
            old=original.observe(role,x,opts)
            for name,engine in sessions.items():
                raw=engine.observe(role,frame,opts)
                hidden=engine.memory[role][1]
                dif=distance(original.slots[role][1],hidden)
                for k in ('value','correction','candidate','coordination'):
                    dif=max(dif,distance(old[k],raw[k]))
                    check(v1.output(old,k,'fallback')==engine.output(raw,k,'fallback'),'changed activation')
                worst[name]=max(worst[name],dif)
    check(len(seen)==256 and not any(worst.values()),'raw drift')
    for role in (0,1):
        for tab in ('00','01','10','11'):
            for bit in (0,1):
                check(core.Session.duty(tab,role,bit)==v1.duty(tab,role,bit)==int(tab[bit]),'legacy duty')
    return dict(sequences=len(seen),steps=len(seen)*6,K=[0,1,3],max_error=worst,duty_cases=16)


def registry_check(models):
    original,attached,active,project,wide,final,disabled,removed=(models[k] for k in
        ('imported','attached','active','project','wide','continuous','disabled','removed'))
    check(not original.state['moments'] and original.state['mask']==[1]*4+[0]*20,'fresh')
    check(original.adapt(ex.plugins(reverse=True)).state==attached.state,'order')
    check(not attached.status(ex.HEAD)['inference'] and not attached.status(ex.FEATURE)['inference']
          and not attached.status(ex.HEAD)['train'] and active.status(ex.HEAD)['inference']
          and final.status(ex.HEAD)['train'] and not final.status('head.value')['train'],'flags')
    check(outputs(attached)==outputs(attached,False) and outputs(active)==outputs(active,False),'zero influence')
    check(outputs(project)==outputs(wide),'widen outputs')
    first,second=project.state,wide.state
    for k,a in first['weights'].items():
        b=second['weights'][k]
        if k=='second':
            check(all(y==x[:-1]+[0.]*32+x[-1:] for x,y in zip(a,b)),'outgoing pad')
        elif k in ('first',ex.FEATURE):
            check(b[:64]==a and len(b)==96,'incoming rows')
        else:
            check(a==b,'retained weights')
    check(first['moments'][ex.FEATURE]['t']==second['moments'][ex.FEATURE]['t'] and
          all(second['moments'][ex.FEATURE][k]==first['moments'][ex.FEATURE][k]+[[0.]]*32
              for k in ('m','v')),'padded moments')
    check(removed.state['mask']==[1]*4+[0]*20 and not removed.registry.extra,'unload')
    off=outputs(disabled)
    detached=outputs(removed,False)
    check(off==outputs(disabled,False),'disabled path')
    for a,b in zip(off,detached):
        check(core.Session.output(a,'next_change',-1)==core.Session.output(b,'next_change',-1)==-1,'fallback')
        check({k:v for k,v in a.items() if k!='next_change'}==b,'removed drift')
    for name in ('project','wide','continuous'):
        out=outputs(models[name])
        for i,sample in enumerate(ex.batch(ex.HEAD)):
            for q,p in reference(models[name].state,sample['frames']).items():
                check(abs(p-out[i*6+5][q[5:]])<1e-12,'reference')
    # Interleave individuals, reverse role order, reset to the same starting state.
    s=core.Session(final)
    isolated=outputs(final)
    for order in ((0,1),(1,0)):
        s.start()
        for t in range(6):
            for j in order:
                index=(0,2)[j]
                frame=ex.batch(ex.HEAD)[index]['frames'][t]
                check(s.observe(j,frame,ex.options(t))==isolated[6*index+t],'role memory')
    return dict(registered=sorted(final.state['modules']),role_order=True,order_invariant=True,
                widened=[64,96],unloaded=True,active_mask=project.state['mask'])


def negatives(model,legacy,directory,index,fixture):
    rejected=[]
    def reject(name,fn):
        try:
            fn()
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name)
    for key,mutate in {
        'wrong-parent':lambda s:s.update(parent='0'*64),
        'format':lambda s:s.update(format='crew-value/3'),
        'column-order':lambda s:s['columns'].reverse(),
        'module-version':lambda s:s['modules'][ex.FEATURE].update(version=3),
        'missing':lambda s:s['weights'].pop('rank'),
        'invalid-number':lambda s:s['weights']['value'][0].__setitem__(0,float('nan')),
        'truncated':lambda s:s['weights']['reset'][1].pop(),
        'reserved':lambda s:s['mask'].__setitem__(7,1),
        'unknown':lambda s:s['modules'].update(untrusted={}),
        'wrong-slot':lambda s:s['moments']['value']['m'][0].pop(),
        'unknown-width':lambda s:s.update(width=128)
    }.items():
        st=deepcopy(model.state)
        mutate(st)
        reject(key,lambda:core.Model(st,ex.plugins(),fixture))
    reject('wrong-pin',lambda:core.Model.load(directory/'continuous.json','0'*64,ex.plugins(),fixture=fixture))
    reject('missing-registration',lambda:core.Model.load(directory/'continuous.json',index['continuous'],core.Registry(),fixture=fixture))
    reject('conflict',lambda:ex.plugins().add('next_change','binary'))
    reject('illegal-width',lambda:model.widen(64))
    reject('unknown-training',lambda:model.select('head.value',['other']))
    reject('objective-mismatch',lambda:model.select('head.value',[ex.HEAD]))
    reject('wrong-v1',lambda:core.Model.import_v1(dict(legacy,format='STOP'),fixture=fixture))
    item=ex.batch(ex.HEAD)[0]['frames'][0]
    reject('feature-size',lambda:core.Session(model).observe(0,dict(item,stay_fraction=[0,1])))
    reject('unknown-input',lambda:core.Session(model).observe(0,dict(item,unexpected=[0])))
    intact=core.Model.load(directory/'continuous.json',index['continuous'],ex.plugins(),fixture=fixture)
    rollback=core.Model.load(directory/'imported.json',index['imported'],core.Registry(),fixture=fixture)
    check(intact.state==model.state and rollback.state==core.Model.import_v1(legacy,fixture=fixture).state,'restore')
    return rejected


def inspect(*,directory,commit,fixture):
    folder=Path(directory)
    index=flow.read(folder/'index.json')
    check(pin(index)==commit,'manifest')
    expected={'imported','attached','active','project','wide','aux','value','continuous','resumed',
              'encoder1','encoder2','gru','readout','disabled','removed'}
    schedule=dict(project=('active','head.value',ex.FEATURE,[ex.FEATURE],4),
                  aux=('wide',ex.HEAD,ex.HEAD,[ex.HEAD],6),
                  value=('aux','head.value','head.value',['value'],5),
                  continuous=('value',ex.HEAD,ex.HEAD,[ex.HEAD],1),
                  resumed=('value',ex.HEAD,ex.HEAD,[ex.HEAD],1))
    for q,tensors in dict(encoder1=['first'],encoder2=['second'],gru=['update','reset','candidate'],readout=['readout']).items():
        schedule[q]=('continuous','head.value',q,tensors,1)
    check(set(index)==expected|{k+'-steps' for k in schedule},'coverage')
    models={}
    for k in sorted(expected):
        reg=core.Registry() if k in ('imported','removed') else ex.plugins(reverse=True)
        models[k]=core.Model.load(folder/(k+'.json'),index[k],reg,fixture=fixture)
    parent=flow.source(fixture)
    check(dump(models['imported'].state['weights'])==dump(parent['weights']),'v1 parameters')
    check(index['continuous']==index['resumed'] and index['continuous-steps']==index['resumed-steps'],'next step')
    changed={}
    for name,(before,loss_name,selected,keys,count) in schedule.items():
        ledger=flow.read(folder/(name+'-steps.json'))
        check(pin(ledger)==index[name+'-steps'],'step log')
        changed[name]=assess(models[before],models[name],ledger,loss_name,selected,keys,count)
    return dict(registry=registry_check(models),training=changed,compatibility=compare(parent,models),
                negative=negatives(models['continuous'],parent,folder,index,fixture),commit=commit,passed=True,
                updates=sum(a['iterations'] for a in changed.values()))


if __name__=='__main__':
    flow.restrict(True)
    request=json.load(sys.stdin)
    fields(request,'directory','commit','fixture')
    sys.stdout.buffer.write(dump(inspect(**request)))
