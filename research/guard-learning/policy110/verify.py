"""Read-only audit of finite artifacts. No policy process, rollout or optimizer calls."""
import json
import math
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))


def guard(event,args):
    if (event.startswith(('subprocess.','socket.','ctypes.','os.exec','os.spawn','os.posix_spawn'))
        or event in ('os.system','os.fork','os.kill','os.mkdir','os.rmdir','os.remove','os.rename','os.chmod','os.truncate')
        or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3)):
        raise RuntimeError('read-only audit')


if __name__=='__main__':
    if not (sys.flags.isolated and sys.dont_write_bytecode and __debug__):
        raise SystemExit('use python3 -I -B')
    sys.addaudithook(guard)

from head import OLD, SEED, TOL, OPT, need, digest, sha, encode, read, validate, start
from task import CASES, TASKS, BATCH, UPDATES, SPLIT, probes, request, bound


def near(a,b,why):
    need(len(a)==len(b) and max(abs(x-y) for x,y in zip(a,b))<=TOL,why)


def likelihood_terms(w,rows,mask,index):
    # Independent Jacobian: derivative of chosen score minus its categorical expectation.
    jac=[]; logits=[]
    for x in rows:
        vector=x+[1.]
        h=[math.tanh(math.fsum(v*z for v,z in zip(vector,w[i:i+7]))) for i in range(0,56,7)]
        j=[v*w[56+k]*(1-y*y) for k,y in enumerate(h) for v in vector]+h
        jac.append(j)
        logits.append(x[0]+4*x[3]+x[4]+.5*x[5]+math.fsum(a*b for a,b in zip(h,w[56:])))
    masses=[math.exp(x) if b else 0 for x,b in zip(logits,mask)]
    denominator=math.fsum(masses)
    return [z[index]-math.fsum(q*x for q,x in zip(masses,z))/denominator for z in zip(*jac)]


def verify(p):
    spec=read(p/'freeze.json')
    lock=sha((p/'freeze.json').read_bytes())
    need(not (p/'STOP').exists() and lock==digest(spec) and spec['old']==OLD
         and spec['seed']==SEED==110 and spec['tolerance']==TOL==2e-12
         and spec['optimizer']==OPT and spec['batch']==BATCH==8 and spec['updates']==UPDATES==8
         and spec['split']==SPLIT==4 and spec['anchor']==['anchor',0,1]
         and digest(spec['cases'])==digest(CASES) and digest(spec['tasks'])==digest(TASKS),'frozen plan')
    for path,h in spec['sources'].items():
        need(sha((p/path).read_bytes())==h,'source identity '+path)
    need(sha((p/'probe109/Policy.cs').read_bytes())==
         '41eb77f590f64b5afefb477ac914832c691697b853cac40add6e45a78ecbeeb1','prior C#')
    need(read(p/'attempt.json')==dict(freeze=lock,primary=1,recheck=1),'attempt')
    end=read(p/'finish.json')
    a,b=p/'primary',p/'replica'
    files={x.name:sha(x.read_bytes()) for x in a.iterdir()}
    need(files=={x.name:sha(x.read_bytes()) for x in b.iterdir()} and len(files)==5*UPDATES+4
         and end['replica']==digest(files) and end['freeze']==lock,'recheck')
    tests=read(p/'preflight/tests.json')
    need(spec['fixtures']==len(tests['negative'])==23 and all(tests['negative'].values()) and
         tests['gradient']['parameters']==64 and tests['gradient']['maxAbs']<1e-8,'preflight')
    states=[read(a/f'state-{n}.json') for n in range(UPDATES+1)]
    need(states[0]==start() and end['checkpoint']==digest(states[SPLIT]) and end['final']==digest(states[-1]),'restore')
    errors={}
    for n,cp in enumerate(states):
        validate(cp['model'])
        need(cp['model']['step']==n==cp['step'] and cp['cursor']==n*20 and cp['seed']==SEED
             and cp['optimizer']==OPT and cp['policy']==digest(cp['model'])==files[f'model-{n}.json']
             and digest(cp)==files[f'state-{n}.json'] and cp['model']['base']==states[0]['model']['base'],'checkpoint')
        if n:
            need(cp['previous']==digest(states[n-1]) and cp['model']['parent']==states[n-1]['policy'],'parent')
    anchors=[]
    for n in (0,UPDATES):
        answers=read(a/f'evaluation-{n}.json')
        need(len(answers)==len(probes())==20 and (n!=0 or answers==tests['answers']),'evaluation')
        for (name,req),out in zip(probes(),answers):
            bound(name,req,out,states[n]['model'],errors)
        need(answers[8]['index']==answers[10]['index'] and answers[8]['evaluation']==answers[10]['evaluation'],
             'identity invariance')
        anchors.append(answers[0]['index'])
    need(anchors==[0,1],'anchor')
    successes=[]; cursor=0
    for n,(cp,child) in enumerate(zip(states,states[1:])):
        w=cp['model']['theta']
        games=read(a/f'games-{n}.json')
        log=read(a/f'update-{n}.json')
        need(len(games)==BATCH==log['episodes'] and log['before']==digest(cp)
             and log['after']==digest(child) and read(a/f'actions-{n}.json')==
             [r for g in games for r in g['actions']],'behavior source')
        contributions=[]
        for j,g in enumerate(games):
            names=TASKS[j%2]
            need(g['episode']==f'unit-{n}-{j}' and set(g)=={'episode','actions','success'}
                 and len(g['actions'])==len(names)<=6,'episode')
            terms=[]; credit=0.
            for i,(name,out) in enumerate(zip(names,g['actions'])):
                req=request(name,g['episode'],i+1,cursor)
                rows,mask,index=bound(name,req,out,cp['model'],errors)
                credit+=rows[index][1]+rows[index][2]
                terms.append(likelihood_terms(w,rows,mask,index))
                cursor+=1
            need(g['success'] is (credit>=1.25*len(names)),'one terminal')
            contributions.append([(1 if g['success'] else -1)*math.fsum(x) for x in zip(*terms)])
        successes.append(sum(g['success'] for g in games))
        need(successes[-1]==log['successes'] and cursor==child['cursor'],'accounting')
        g=[math.fsum(z)/BATCH for z in zip(*contributions)]
        near(g,log['gradient'],'independent derivative')
        expected=[0 if n<2 and i<56 else .5*v+d for i,(v,d) in enumerate(zip(cp['velocity'],g))]
        near(expected,child['velocity'],'optimizer equation')
        near([x+.24*d for x,d in zip(w,expected)],child['model']['theta'],'parameter equation')
    initial,second,last=[states[i]['model']['theta'] for i in (0,2,-1)]
    need(initial[:56]==second[:56] and initial[56:]==[0.]*8 and initial[56:]!=second[56:]
         and initial[:56]!=last[:56] and initial[56:]!=last[56:],'frozen and updated groups')
    need(cursor==160 and 0<sum(successes)<64,'both outcomes')
    return dict(status='PASS',scope='synthetic-only',seed=SEED,freeze=lock,old=OLD,initial=states[0]['policy'],
                final=states[-1]['policy'],chain=[s['policy'] for s in states],checkpoint=end['checkpoint'],
                updates=8,episodes=64,success=sum(successes),failure=64-sum(successes),byBatch=successes,
                draws=cursor,anchor=anchors,errors=errors,gradient=tests['gradient'],negative=len(tests['negative']),
                verifiedFiles=len(files),totalRechecks=1,engineGames=0,nativeAcceptance=False)


if __name__=='__main__':
    print(json.dumps(verify(Path.cwd()),sort_keys=True,allow_nan=False))
