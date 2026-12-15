"""Dry run the actual projection, controller compilation and readback. No apphost or grant."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
TAGS=[k+str(i) for k in 'abcd' for i in range(25)]
FIXTURES='57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff'
pr=runpy.run_path(str(HERE/'project.py'))
once=pr['once']
old=(ROOT/'modules_host/check.py').read_text()
unit=runpy.run_path(str(ROOT/'modules_host/check.py'))
sha,need,read,rejected=(unit[n] for n in ('sha','need','read','rejected'))


def samples(root):
    need(root.resolve()==root and sha(root/'bcl.json')==FIXTURES,'synthetic data identity')
    m=read(root/'bcl.json')
    need(m['source']=='synthetic' and m['contract']==pr['CONTRACT'] and
         all((root/f).resolve()==root/f and sha(root/f)==v for f,v in m['files'].items()),'mutated hand input')
    return [root/'samples'/k for k in TAGS]+sorted((root/'extra').iterdir())


def stage(t,root):
    for d in samples(root)[:100]:
        tag=d.name
        out=t/'fixture'/tag[0]/'capture'
        out.mkdir(parents=True,exist_ok=True)
        for k in ('intent','point','modules','graph','joint'):
            (out/(('spatial' if k=='point' else k)+tag[1:]+'.jsonl')).write_bytes((d/(k+'.jsonl')).read_bytes())


def compile_host(work,root):
    issue=runpy.run_path(str(HERE/'issue.py'))
    projected=issue['generate']()
    need({p.name:p.read_text() for p in (work/'kit').iterdir()}==projected,'kit source')
    # All negative cases use the inert BCL manifest, never an approval or review.
    inputs=issue['inventory']()
    check=issue['channel']
    rejected(lambda:check(inputs,(root/'bcl.json','f'*64)))
    rejected(lambda:check(inputs,(root/'bcl.json',FIXTURES)))
    wrong=deepcopy(inputs)
    wrong['files'][issue['READER']]='0'*64
    rejected(lambda:check(wrong,None))
    need(sys.modules.pop('host_patch') is issue['host'],'wrong host helper')
    # Keep the frozen no-apphost harness through both managed compiles and PE checks.
    src=old[old.index('def prepare('):old.index('def records_for(')]
    src=once(src,src[src.index('        need(sha(archive)'):src.index('        result=subprocess.')],
             '        stage(t,archive)\n')
    src=once(src,"schema='modules-host-offline/1'", "schema='g3-host-offline/1'")
    src=once(src,'    driver=w.Window(work)',"""    driver=w.Window(work)
    need(not w.gate.capture_ok() and w.gate.KIT_REVIEW is None,'not closed')
    need(w.gate.PROGRAM==sha(work/'kit/g3-program.json'),'program digest')""")
    src=once(src,"        report=json.loads(result)", """        report=json.loads(result)
        report['transport']=json.loads(subprocess.check_output(
            [sys.executable,'-I','-B','-S',Path(__file__).with_name('checks.py'),p],timeout=60))""")
    ns=dict(unit,NAME=issue['NAME'],__file__=str(HERE/'check_host.py'),stage=stage)
    exec(compile(src,'frozen BCL compiler','exec'),ns)
    ns['prepare'](work,root)


def envelope(p,case,raw,events,records,counts,v,e):
    # A synthetic tail tests tape framing only, never boot/physical motion/terminal attribution.
    src=old[old.index('def framed('):old.index('def review(')]
    for a,b in [("lane='a' if mode=='shadow' else 'b'", "lane,i=case['tag'][0],int(case['tag'][1:])"),
                ("episode='bcl_'+case,ordinal=0", "episode=case['game'],ordinal=i"),
                ("seal=dict(index=0","seal=dict(index=i"),("k+'0.jsonl'","k+str(i)+'.jsonl'"),
                ("    result=check()", """    other=worker.with_name('b' if lane=='a' else 'a')
    rejected(lambda:v.reconstruct(other,job,ev,raw,recs,stats))
    result=check()"""),("return 3","return 4")]:
        src=once(src,a,b)
    ns=dict(unit)
    exec(compile(src,'synthetic tape framing','exec'),ns)
    return ns['framed'](p,'active',case,raw,events,records,counts,v,e)


def review(p,root):
    # Reuse the same audit hook, complete journal and five flat readers as the offline image.
    src=old[old.index('def review('):old.index('    stats=Counter()')]
    src=once(src,"    need(sha(archive)==FIXTURES,'unrecognized fixture')","    samples(archive)")
    src=src.replace('patrol-modules-','patrol-g3-').replace('igm-claim','ig3-claim')
    src=once(src,"wrong['study']['matrix']['a'].reverse()", "wrong['study']['matrix']['a'][0]='shadow'")
    src=once(src,"for slot in 'ab':","for slot in 'abcd':")
    src=once(src,"rules.LIMITS['total']==600","rules.LIMITS['total']==6000")
    src=once(src,"boundary.LIMITS['gate']==180","boundary.LIMITS['gate']==420")
    src+= """    return v,s,e,monitor,replay_clock\n"""
    ns=dict(unit,samples=samples)
    test=old[old.index('def supervisor('):old.index('def timing(')]
    exec(compile(once(test,'waves.now()-181','waves.now()-421'),'quad checks','exec'),ns)
    exec(compile(src,'frozen preflight','exec'),ns)
    v,s,e,monitor,timing=ns['review'](p,root)
    need(not v.gate.capture_ok() and e['study']['kitReview'] is None and
         sha(p/'g3-program.json')==e['study']['program'] and len(e['registry']['openings'])==1,
         'G3 draft scope')
    checks={
        'evalguard.py':['with exclusive(', 'diagnostic.authority(', 'diagnostic.deployment(',
                        'diagnostic.chain(', 'external consumption', 'patrol-g3-claims'],
        'run.py':['evalguard.launch(', 'evalguard.current(', 'spent.json', 'revoked'],
        'diagnostic.py':['intent_spec.capture_ok()', 'patrol-g3-approval/1'],
        'verify.py':['intent_spec.capture_ok()', 'G3_CAPTURE_ONLY', 'patrol-g3-audit/1',
                     'patrol-g3-consumption/1','patrol-g3-approval/1'],
        'reconcile.py':['verify_gate.reconstruct(', 'pick = ev['],
        'journal.py':["proposal['sample'] is None","idx,err=choice['index'],None"],
        'protocol.py':['drained','intent_seal','native_end']}
    for name,anchors in checks.items():
        code=(p/'source'/name).read_text()
        need(all(a in code for a in anchors),'host source '+name)
    need(not any((p/'source'/f).exists() for f in ('learner.py','authority_reader.py','GraphReceiver.cs'))
         and 'GraphSession' in (p/'projected/Resident.cs').read_text(),'extra controller')
    plan_steps={}
    for lane in 'abcd':
        out=p.parent/'output'/lane
        jobs=read(out/'jobs.json')
        need(len(jobs)==25 and all(j['seed']==27255 and v.gate.exact_job(j) for j in jobs),'W107')
        for i,j in enumerate(jobs):
            need(j['episode'].endswith(f'-{lane}-{i}-L'),'worker order')
            plan_steps[lane+str(i)]=j['episode']
    need(len(set(plan_steps.values()))==100 and e['study']['parentDraws']==0,'collision or draw')
    neg=[]
    for field,value in [('seeds',[27255,27262]),('training',True),('schema','patrol-modules-draft/1')]:
        rejected(lambda:s.validate(dict(e,**{field:value}),read(p/'engine.json')))
        neg.append(field)
    for field in ('contract','reader','program','kitReview','batch','parentDraws'):
        rejected(lambda:s.validate(dict(e,study=dict(e['study'],**{field:1})),read(p/'engine.json')))
        neg.append(field)
    stats=Counter()
    reasons=Counter()
    errors=[0.]*6
    tickets={}
    for folder in samples(root):
        case=read(folder/'case.json')
        def rows(k):
            return [json.loads(line) for line in (folder/(k+'.jsonl')).read_bytes().splitlines()]
        raw,events=rows('runtime'),rows('events')
        streams={k:rows('point' if k=='spatial' else k) for k in ('graph','modules','joint','intent','spatial')}
        recs,counts=unit['records_for'](raw,events,streams['graph'])
        ticket_view=read(folder/'records.json')
        need(len(recs)==len(ticket_view) and all({k:r[k] for k in part}==part
            for r,part in zip(recs,ticket_view)),'full journal mismatch')
        def check(data,records):
            return v.review(case['mode'],case['game'],case['actors'],data,raw,events,records,p,
                            dict(spatial=dict(policy=e['study']['point'])))
        high=check(streams,recs)
        independent=high['review']
        g3=independent['behavior']
        errors=[max(a,b) for a,b in zip(errors,high['errors']+[high['spatial']['maxScoreError'],
                independent['maxG1'],independent['maxG2'],g3['maxError']])]
        need(g3['tag']==case['tag'] and high['calls']==counts['choose'] and
             high['ranks']==len(recs) and counts['draws']==0,'journal coverage')
        reasons.update(g3['reasons'])
        for proposal in (r['data'] for r in streams['graph'] if r['kind']=='proposal'):
            if proposal['g3']['draw'] is None:
                continue
            order=([None] if proposal['keepScore'] is not None else [])+[
                i for i,valid in enumerate(proposal['mask']) if valid]
            legacy=max(order,key=lambda i:proposal['keepScore'] if i is None else proposal['scores'][i])
            stats['differentFromFirstMax']+=int(legacy!=proposal['index'])
            stats['sampledKeep']+=int(proposal['choice']=='keep')
        stats.update(cases=1,decisions=g3['decisions'],draws=g3['draws'],ranks=len(recs),calls=high['calls'],
                     joint=len(streams['joint']),feedback=counts['feedback'],closed=counts['closed'])
        if folder.parent.name=='samples':
            tickets[case['tag']]=recs
            stats['envelopeRejects']+=envelope(p,case,raw,events,recs,counts,v,e)
        if folder.name=='a0':
            for field,value in [('draw',9),('u',.87),('p',[0.]),('reason','greedy'),('logProb',0.),
                                ('contract','0'*64),('tag','a1')]:
                copy=deepcopy(streams)
                for k in ('graph','joint'):
                    next(x for x in copy[k] if x['kind']=='proposal')['data']['g3'][field]=value
                rejected(lambda:check(copy,recs))
                neg.append('proposal.'+field)
            rejected(lambda:check(streams,[dict(recs[0],counter=0)]+recs[1:]))
            neg.append('parent draw')
            copy=deepcopy(streams)
            copy['joint'].pop()
            rejected(lambda:check(copy,recs))
            neg.append('joint')
    need(stats['cases']==132 and min(reasons.values())>0 and len(reasons)==5,'matrix')
    need(stats['differentFromFirstMax'] and stats['sampledKeep'],'exercise non-greedy and sampled keep')
    print(json.dumps(dict(source='synthetic',contract=pr['CONTRACT'],fixture=FIXTURES,bcl=stats,
              reasons=reasons,maxErrors=errors,monitor=monitor,timing=timing,rejections=neg,
              program=e['study']['program'],reader=e['study']['reader'],kitReview=None,
              programRejections=3,checkedSource=checks,
              jobs=plan_steps,fullRecords=tickets,trained=False,parentDraws=0,grants=0,updates=0)))


if __name__=='__main__':
    os.umask(0o077)
    need(Path.cwd()==ROOT,'run from guard-learning')
    if sys.argv[1]=='--read':
        review(Path(sys.argv[2]),Path(sys.argv[3]))
    else:
        compile_host(Path(sys.argv[1]),Path(sys.argv[2]))
