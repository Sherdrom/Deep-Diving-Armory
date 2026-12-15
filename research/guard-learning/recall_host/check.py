"""Standard-library replay, no torch, game or training entry. Stream full traces without retaining bulk."""
import ast
from collections import Counter
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import random
import runpy
import subprocess
import sys
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from build import PINS, build, sha

# Only inert dataclasses, synthetic map constructors and conditions. No fit/optimizer imports.
SOURCES={
    'recall.py': ('4cb7d3b512f197c3e5f2f6c9d5b1a934d55f1ba920f88f01b18aa43b2c3ecdf3', {'Signal'}),
    'fit.py': ('27b2706dba37a40d3a45e4f5f32ffdb037c5c8840ba30e5f038ec7c19a8dd8cb',
               {'Map','layout','hops','Point','observe'}),
    'compare.py': ('1d76f12aa7d506fac9aa7527269a7504a6682d1c1d0bb6eb489d87fa01537fca', {'scenario'}),
}
CASES=('new_confirmed','new_covered','new_unconfirmed','ongoing','old_reserved',
       'blocked_old','expired','old_only')
MODES=('off','raw','guarded')
HEADS=('space','cooperation','state','interaction')


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def examples():
    env=dict(dataclass=dataclass,replace=replace,random=random,require=need,
             SEED=446921,HZ=60,ORDERS={'check':(13,14,15,16)},LENGTHS=(16,48,80,120))
    for name,(pin,names) in SOURCES.items():
        data=(ROOT/'intent_recall'/name).read_bytes()
        need(sha(data)==pin,'generator '+name)
        tree=ast.parse(data)
        tree.body=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
        need({n.name for n in tree.body}==names,'synthetic generator')
        exec(compile(tree,name,'exec'),env)
    return SimpleNamespace(**env)


def encode(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def probes(o):
    for i in (1,2):
        x=o.x[i]
        yield dict(node=i,local=[[-.25,.12,.25,.12,.47,.4,.5,.75],
              [x[k] for k in (0,2,3,4,5,6)]+o.scene[13:15],
              o.extra[:4]+[x[13],x[6],o.scene[7],o.scene[13]],
              o.extra[:4]+[.1,.65,1.,o.scene[5]]])


def many(row):
    return any(any(r) for r in row)


def decision(y):
    return encode([y[k] for k in ('encoded','after','u','first','nodes','fused','value','scores','choice','modules')])


def run(work):
    dll=build(work)
    api=runpy.run_path(str(ROOT/'intent_port/build.py'))
    models=[ROOT/sub/'model.json' for sub in ('intent_graph','intent_modules','intent_recall')]
    command=[api['DOT'],dll,*models,PINS['intent_recall/model.json']]
    env=api['env'](work)
    test=subprocess.check_output([*command,'--self-test'],cwd=work,env=env,timeout=30)
    (work/'cases.json').write_bytes(test)
    gen=examples()
    report={key:Counter() for key in CASES}
    prefix=Counter()
    summaries=[]
    trace=hashlib.sha256()
    count=0
    with (work/'input.jsonl').open('xb') as tape,(work/'vectors.jsonl').open('xb') as vectors, \
            subprocess.Popen(command,cwd=work,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as cli:
        def send(x,save):
            nonlocal count
            line=encode(x)
            cli.stdin.write(line)
            cli.stdin.flush()
            data=cli.stdout.readline()
            need(data,'empty response at '+str(count))
            count+=1
            trace.update(line)
            trace.update(data)
            if save:
                tape.write(line)
                vectors.write(data)
            return json.loads(data)

        def series(index,prior,covered=False,stride=8):
            m=gen.layout('three',0) if not index else gen.layout('check',index+999,size=15,
                                                      duration=(16,48,80,120)[index%4])
            scope=[m.key+'/'+str(prior)+'/'+str(covered)+'/'+str(stride),'h0',17,1]
            save=index<=1
            def compare(o,mark,commit):
                x=dict(asdict(o),ids=m.ids,links=m.links,scope=scope,old=None,probes=list(probes(o)))
                a,b,c=[send(dict(x,mode=k,commit=commit and k=='guarded'),save) for k in MODES]
                need(a['rows']==b['rows']==c['rows'] and a['after']==b['after']==c['after'] and
                     a['encoded']==b['encoded']==c['encoded'],'memory or recurrent drift')
                need(not many(a['used']) and b['used']==b['rows'],'off or raw')
                r=1-(o.now-(2-m.age))/4
                rows=[[0.,0.] for _ in m.ids]
                if o.now>2 and r>0:
                    rows[prior]=[r,r if covered else 0.]
                need(a['rows']==rows,'timestamp or location')
                opened=(mark=='old_only')
                need(c['used']==(rows if opened else [[0.,0.]]*len(rows)),'read permission '+mark)
                need(decision(c)==decision(b if opened else a),'G1/G2 fallback '+mark)
                if not many(rows):
                    need(decision(b)==decision(a),'cold injection')
                return a,b,c
            for tick in m.times(stride)[:-1]:
                o=gen.observe(m,tick,stride,prior,covered)
                a,b,c=compare(o,'prefix',True)
                need([y['choice'] for y in (a,b,c)]==[0,0,0],'diverged forced prefix')
                if index:
                    prefix['entry' if tick<0 else 'forced']+=1
                    prefix['withMemory']+=int(many(c['rows']))
            result={}
            for name in CASES if not covered else ('old_only',):
                o=gen.scenario(m,prior,3-prior,name)
                a,b,c=compare(o,name,False)
                actions=[y['choice'] for y in (a,b,c)]
                need(all(i==o.keep or i in o.legal and o.mask[o.legal.index(i)] for i in actions),'mask')
                if name=='blocked_old':
                    need(prior not in actions,'masked choice')
                if index:
                    stats=report[name]
                    stats['cases']+=1
                    stats['read']+=int(many(c['used']))
                    stats['allEqual']+=int(decision(a)==decision(c))
                    for mode,choice in zip(MODES,actions):
                        stats[mode+'Old']+=int(choice==prior)
                        stats[mode+'New']+=int(choice==3-prior)
                        stats[mode+'SwitchedToOld']+=int(choice==prior and a['choice']!=prior)
                if name=='old_only':
                    result=dict(choices=actions,after=sha(encode(a['after'])),parent=sha(decision(a)),
                                reported=m.ids[prior],goals=[m.ids[j] for j in actions],
                                row=c['used'][prior],scores=[y['scores'][1:3] for y in (a,b,c)])
            need(send(dict(op='release',scope=scope),save)['released'],'close')
            return result

        for index in range(65):
            left,right=[series(index,prior) for prior in (1,2)]
            need(left['after']==right['after'] and left['parent']==right['parent'],'pair not matched')
            summaries.append([left,right])
        covered=series(0,1,True)
        slow=series(0,1,False,16)
        need(covered['row']==[.7375,.7375] and slow['row']==summaries[0][0]['row'],'cadence')
        need(summaries[0][0]['choices'][2]!=summaries[0][1]['choices'][2],'three rooms')
        cli.stdin.close()
        need(cli.stdout.read()==b'' and cli.wait(timeout=10)==0,'trailing output')
    (work/'pairs.json').write_bytes(encode(summaries))
    # The paired trial ends at the first unforced decision. No subsequent motion is invented.
    firstFree=sum(a['choices'][2]!=b['choices'][2] for a,b in summaries[1:])
    pin=lambda k:sha((work/k).read_bytes())
    return dict(schema='recall-bcl-review/1',native=False,training=False,checks=json.loads(test)['checks'],
                lines=count,allStreams=trace.hexdigest(),firstFreeOf64=firstFree,
                synthetic=report,prefix=prefix,three=summaries[0],covered=covered,
                files={k:pin(k) for k in ('Recall.dll','build.json','cases.json','input.jsonl',
                                           'vectors.jsonl','pairs.json')},sources={k:v[0] for k,v in SOURCES.items()})


if __name__=='__main__':
    import os
    os.umask(0o077)
    w=Path(sys.argv[1])
    result=run(w)
    (w/'receipt.json').write_bytes(encode(result))
    print(encode(result).decode(),end='')
