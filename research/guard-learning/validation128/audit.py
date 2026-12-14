"""One sealed run and an independent read-only cross-check. See README.md."""
import math
import sys
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
OUT=HERE.parent
sys.path.insert(0,str(HERE))
from sources import (BASE, PINS, CASES, IMPL, COLUMNS, EPS, NEAR, raw, parse, sha, need,
                     Fault, Archive, bind, check_result, forbid)

FILES='README.md audit.py sources.py classes.py countercheck.py checks.py verify.sh'.split()


def save(name,value):
    with (OUT/name).open('xb') as f:
        f.write(raw(value))


def get(name):
    return parse((OUT/name).read_bytes())


def child(mode):
    import subprocess
    r=subprocess.run([sys.executable,'-I','-B',str(HERE/'audit.py'),mode],capture_output=True)
    if r.returncode:
        raise Fault('reader',mode,r.stderr.decode().splitlines()[-1][:600])
    return parse(r.stdout)


def compare(x,y,where):
    if type(x)==float or type(y)==float:
        need(type(x) in (float,int) and type(y) in (float,int) and abs(x-y)<=EPS,
             'numeric',where,x,y)
        return abs(x-y)
    need(type(x)==type(y),'type',where)
    if type(x)==dict:
        need(x.keys()==y.keys(),'keys',where)
        return max((compare(x[k],y[k],where+'/'+k) for k in x),default=0.)
    if type(x)==list:
        need(len(x)==len(y),'length',where,len(x),len(y))
        return max((compare(a,b,where+'/'+str(i)) for i,(a,b) in enumerate(zip(x,y))),default=0.)
    need(x==y,'different',where,x,y)
    return 0.


def design():
    return dict(schema='ordered-six-alias/128-V',base=BASE,inputs=PINS,cases=CASES,
        code={k:sha((HERE/k).read_bytes()) for k in FILES},contract=IMPL,columns=COLUMNS,
        checks=sha((OUT/'fixtures.json').read_bytes()),
        binding='zip,receipt,policy,state,prior,cursor,127 ticket,raw wire,rank,mask,neural,choice,draw',
        classes='legal only, exact equality of all six GetDouble coordinates, no rounding; native score ties separate',
        counts='one per multi; 44+8+17, no dispatch/delivery/outcome weighting; sum G within tickets only',
        diagnostic='per-ticket sum of probabilities of items in size>1 classes, equal ticket mean',
        entropy='nats; H(index)=H(class)+sum(classMass*ln(size)); pooled share=sum(within)/sum(index)',
        typical='among picks with substitutes, distance to all-ticket mean mass within EPS of minimum then earliest counter',
        checksNumeric=dict(abs=EPS,nearL2=NEAR,exactZero='analytic centered components all zero',
             alternate='complex-step log softmax 1e-18, group sort, complement, conditional entropy',
             primary='binary64, analytic centered d score, tuple bins, archived probabilities after verification'),
        limits=dict(episodes=3,handwritten=24,primary=1,alternate=1,updates=0,engine=0,authorization=0,
                    firstMismatch='retain and stop'))


def seal():
    import classes,checks
    need(HERE.name=='code' and not (OUT/'design.json').exists(),'fresh directory')
    sample=checks.examples(classes)
    second=child('examples')
    maxerr=compare(sample,second,'synthetic')
    save('fixtures.json',dict(positive=list(sample['positive']),negative=sample['rejections'],
                              development=dict(case='repeat',first='prob/0',main=0.9591261837767961,
                             second=0.9343511947231908,fix='reference base omitted neighbor_age24; added before seal'),
                              maxAbs=maxerr,main=sha(raw(sample)),independent=sha(raw(second))))
    d=design()
    save('design.json',d)
    with (OUT/'design.sha256').open('x') as f:
        f.write(sha(raw(d))+'  design.json\n')


def check():
    data=raw(design())
    need((OUT/'design.json').read_bytes()==data and
         (OUT/'design.sha256').read_text()==sha(data)+'  design.json\n','seal')
    return sha(data)


def process(reader,model,row):
    t,x,mask,source=row
    c=t['counter']
    u=reader.draw(c)
    need(u==source['draw'],'draw',c)
    # Metadata is never passed to forward. Compare the complete emitted distribution first.
    pred=reader.forward(model,x,mask,u)
    error=check_result(pred,source['evaluation'],source['index'],c)
    metric=reader.classify(x,mask,pred,source['evaluation'])
    need(metric['selected']==source['index'],'choice',c)
    return dict(ref=t,metrics=metric,forward=pred,scorerAbs=error)


def avg(y):
    return math.fsum(y)/len(y)


def summary(dataset):
    d=[x['metrics'] for x in dataset]
    def col(k):
        return [m[k] for m in d]
    def describe(k):
        v=col(k)
        return dict(total=math.fsum(v),mean=avg(v),minimum=min(v),maximum=max(v))
    sizes=Counter(col('classSize'))
    return dict(tickets=len(d),K=describe('K'),G=describe('G'),
        distinctRatioMean=avg([x['G']/x['K'] for x in d]),
        multiSlots=sum(col('multiSlots')),ticketsWithDuplicates=sum(m['K']>m['G'] for m in d),
        selectedNonSingleton=sum(x>1 for x in col('classSize')),
        chosenSizes={str(k):sizes[k] for k in sorted(sizes)},
        selectedSizeMean=avg(col('classSize')),mass=describe('mass'),
        H=describe('H'),Hclass=describe('Hclass'),Hwithin=describe('Hwithin'),
        withinFraction=math.fsum(col('Hwithin'))/math.fsum(col('H')),
        meanFraction=avg([m['Hwithin']/m['H'] for m in d]),
        allOne=col('G').count(1),zero=col('gradFlag').count('zero'),near=col('gradFlag').count('near'),
        minGradientNorm=min(col('gradL2')),maxGradientSpread=max(col('maxWithinGradAbs')),
        maxEntropyResidual=max(abs(m['H']-m['Hwithin']-m['Hclass']) for m in d),
        tieTickets=sum(bool(v) for v in col('sameScoreOtherInput')),
        tieGroups=sum(map(len,col('sameScoreOtherInput'))),
        noNextReceipt=sum(x['ref']['receivedR'] is None for x in dataset),
        censored=sum(x['ref']['outcome']=='censored' for x in dataset))


def rollup(allrows):
    need([x['ref']['counter'] for x in allrows]==list(range(160,229)),'coverage')
    result={}
    for name in ['115','117','119','all']:
        for seat in ['h0','h1','both']:
            group=[z for z in allrows if (name=='all' or z['ref']['game']==name)
                   and (seat=='both' or z['ref']['seat']==seat)]
            result[name+'-'+seat]=summary(group)
    mean=result['all-both']['mass']['mean']
    options=[z for z in allrows if z['metrics']['classSize']>1]
    eg=None
    if options:
        delta=min(abs(z['metrics']['mass']-mean) for z in options)
        z=next(v for v in options if abs(v['metrics']['mass']-mean)<=delta+EPS)
        m=z['metrics']
        j=next(j for j,g in enumerate(m['groups']) if m['selected'] in g)
        eg=dict(ref=z['ref'],K=m['K'],G=m['G'],mass=m['mass'],selected=m['selected'],
                members=m['groups'][j],classMass=m['prob'][j],score=z['forward']['scores'][m['selected']],
                prob=z['forward']['probabilities'][m['selected']],gradL2=m['gradL2'])
    return dict(groups=result,representative=eg)


def verify():
    import countercheck
    need('classes' not in sys.modules,'reader independence')
    seal_id=check()
    need(get('once.json')==dict(seal=seal_id),'run lock')
    index=Archive('127')
    rows=[]
    opposite=[]
    file_hashes={}
    errors=dict(maxScore=0.,maxProbability=0.,crossMetric=0.,crossGrad=0.,crossForward=0.)
    for i in reversed(range(3)):
        n=CASES[i][0]
        model,joined=bind(i,index,True)
        name=n+'.json'
        locked=get(name)
        need(len(locked)==len(joined),'reader count',n)
        file_hashes[name]=sha(raw(locked))
        for prev,source in zip(reversed(locked),joined):
            row=process(countercheck,model,source)
            key=n+'/'+str(row['ref']['counter'])
            compare(prev['ref'],row['ref'],key+'/ref')
            e=compare(prev['metrics'],row['metrics'],key+'/metrics')
            errors['crossMetric']=max(e,errors['crossMetric'])
            for k in row['forward']:
                e=compare(prev['forward'][k],row['forward'][k],key+'/'+k)
                target='crossGrad' if k=='gradients' else 'crossForward'
                errors[target]=max(e,errors[target])
            for j,k in enumerate(('maxScore','maxProbability')):
                errors[k]=max(errors[k],row['scorerAbs'][j],prev['scorerAbs'][j])
                need(errors[k]<=EPS,'archived score',key)
            rows.append(prev)
            opposite.append(row)
    rows.reverse()
    opposite.reverse()
    saved=get('summary.json')
    need(raw(saved)==raw(rollup(rows)),'summary binding')
    # Independent unrounded results must support every group, not only the pooled estimate.
    compare(saved,rollup(opposite),'rollup')
    file_hashes['summary.json']=sha(raw(saved))
    return dict(status='AUDIT_MATCH',schema='ordered-six-alias/128-V',design=seal_id,
                files=file_hashes,episodes=3,overall=saved['groups']['all-both'],
                example=saved['representative'],abs=EPS,errors=errors,
                handExamples=24,starts=0,updates=0,authorization=False)


def once():
    import classes
    phase='source'
    save('once.json',dict(seal=check()))
    try:
        side=Archive('127')
        allrows=[]
        for i in range(3):
            n=CASES[i][0]
            phase='input '+n
            model,joined=bind(i,side)
            stage=[]
            for x in joined:
                phase='ticket '+str(x[0]['counter'])
                stage.append(process(classes,model,x))
            save(n+'.json',stage)
            allrows.extend(stage)
        phase='summaries'
        save('summary.json',rollup(allrows))
        phase='second reader'
        save('receipt.json',child('verify'))
    except Exception as err:
        import traceback
        save('STOP.json',dict(phase=phase,error=type(err).__name__,first=str(err)[:720],
            at=[[Path(t.filename).name,t.lineno] for t in traceback.extract_tb(err.__traceback__)],retry=False))
        raise


if __name__=='__main__':
    op,=sys.argv[1:]
    if op in ('examples','verify'):
        sys.addaudithook(forbid)
        if op=='verify':
            result=verify()
        else:
            import checks,countercheck
            result=checks.examples(countercheck)
        sys.stdout.buffer.write(raw(result))
    elif op=='seal':
        seal()
    elif op=='once':
        once()
    else:
        raise SystemExit('verify | examples | seal | once')
