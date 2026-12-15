"""Portable evidence readback for BCL fixtures. Untrusted files are not executed or extracted."""
import hashlib
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import sys
import zipfile
from collections import Counter

HERE=Path(__file__).resolve().parent
audit=runpy.run_path(str(HERE/'audit.py'))
check=runpy.run_path(str(HERE/'check.py'))
base=check['base']
g2=check['g2']
need=base.need
FILES=('ModuleModel.cs','ModuleTasks.cs','ModuleInteraction.cs','project.py','build.py',
       'World.cs','Probes.cs','audit.py','check.py','verify.py','model.json','architecture.json','DESIGN.md')


def pins():
    return {f:base.sha((HERE/f).read_bytes()) for f in FILES}


def compare(groups):
    def raw(case,name,kind,which='active'):
        return [r for r in base.read(groups[which]/case,name) if r['kind']==kind]
    def at(case,kind,which='active'):
        return raw(case,'modules',kind,which)
    def trace(case,kind,which='active'):
        return [r['data'] for r in raw(case,'trace',kind,which)]
    def probes(case,why):
        return [r for r in at(case,'skip') if r['data']['reason']==why]
    for case in check['CASES']:
        def core(m):
            return {f.name:f.read_bytes() for f in (groups[m]/case).iterdir() if
                    f.name.endswith('.jsonl') and f.name not in ('modules.jsonl','joint.jsonl')}
        need(core('baseline')==core('off')==core('shadow'),'G1 drift '+case)
    for name in ('space','active'):
        row=at('geometry','point',name)[0]['data']
        need(row['choice']==0 and row['legacy']==1 and row['applied'] and row['point']==100 and
             trace('geometry','native',name)[0]['x']==1250 and
             trace('geometry','native','off')[0]['x']==1790,'distinct landing')
    for case,reason in [('nolanding','empty'),('overflow','overflow'),('single','single')]:
        q=at(case,'point')[0]['data']
        need(q['reason']==reason and not q['applied'] and not q['scores'],'point gate')
    need(at('inside_invalid','point_end')[0]['data']['reason']=='invalid' and
         at('inside_invalid','point_end')[0]['data']['inside'] and
         not any(r['tick']>=7 for r in trace('inside_invalid','native')),'retired inside point')
    need(any(r['data']['reason']=='reached' for r in at('entry','point_end')) and
         any(r['data']['reason']=='timeout' for r in at('timeout','point_end')),'finish gate')
    need([r['data']['goal'] for r in at('stall_clue','point')]==[20,50],'switch')
    need(len(at('listen','point'))==1 and len(trace('listen','native'))>1,'listen displacement')
    for name in ('cooperation','active'):
        receive=at('radio','receive',name)
        need(receive and receive[0]['seat']=='h1' and receive[0]['graphEvent'] is None and
             not at('mute','receive',name),'real receive order')
        recv=raw('radio','graph','observation',name)
        mute=raw('mute','graph','observation',name)
        need(recv[0]['data']['claim'][1] is None and recv[1]['seat']=='h1' and recv[1]['data']['claim'][1]==0 and
             recv[2]['seat']=='h0' and recv[2]['data']['claim'][1]>0 and
             mute[1]['data']['claim'][1] is None and recv[1]['data']['x']!=mute[1]['data']['x'],'claim feedback')
        need(at('room_only','receive',name)[1]['data']['goal'] is None and
             raw('room_only','graph','observation',name)[2]['data']['claim'][1]==.35 and
             at('room_only','receive','shadow')[1]['data']['goal']==20,'null is not withdrawal')
    for name in ('state','active'):
        need(trace('fit','gait',name)[0]['run'] and not trace('fit','gait','off')[0]['run'],'native gait')
        move=at('fit','successor',name)[0]
        need(move['frame']==2 and move['data']['x']-move['data']['x0']==60 and
             raw('fit','graph','observation',name)[1]['data']['scene'][5]==.16,'next progress')
        need(all(r['data']['reason']=='missing_status' and not r['data']['added'] for r in at('status','query',name)),
             'no status')
        need(any(r['data']['reason']=='inside' and not r['data']['added'] for r in at('entry','query',name)),
             'no final run')
    for name in ('interaction','active'):
        for suffix,accepted,climbing in [('climbed',True,True),('idle',True,False),('failed',False,False)]:
            c='ladder_'+suffix
            a=trace(c,'try',name)
            obs=[r for r in at(c,'successor',name) if r['module']=='interaction']
            need(len(a)==len(at(c,'result',name))==len(obs)==1 and
                 a[0]['accepted']==at(c,'result',name)[0]['data']['accepted']==accepted and
                 obs[0]['data']['climbing']==climbing and not trace(c,'try','shadow'),'interaction separation')
        need(trace('ladder_native','try',name)==trace('ladder_native','try','off') and
             not at('ladder_native','result',name),'native attempt duplicated')
        for c in check['LADDER']:
            if c not in ('ladder_climbed','ladder_idle','ladder_failed','ladder_native'):
                need(not trace(c,'try',name),'denied ladder '+c)
    for suffix,why in [('native','native_attempt'),('nohook','no_observer'),('failed','spent'),
                       ('busy','occupied'),('wrong','path'),('missing','missing_status'),('flat','range')]:
        need(probes('ladder_'+suffix,why),'missing guard '+suffix)
    need(at('ladder_low','ladder')[0]['data']['score']<0,'nonpositive interaction')
    need(not at('zero','commit') and any(r['data']['reason']=='dead' for r in at('death','end')) and
         any(r['data']['reason']=='safety' for r in at('safety','end')),'scope end')


def mutations(active,models):
    # Replace both copies of each row. A mere comparison of two identical streams cannot catch these.
    faults=[('geometry','point','taskId',1),('geometry','point','data.binding','wrong'),
            ('geometry','point','data.choice',1),('radio','receive','data.sender','h1'),
            ('fit','query','data.score',0.),('fit','successor','data.at',2),
            ('ladder_idle','result','data.request',1),('ladder_idle','ladder','mode','shadow'),
            ('ladder_idle','ladder','data.dy',-350),('stall_clue','point','graphEvent',97)]
    rejected=[]
    for case,kind,field,new in faults:
        def altered(f,name):
            data=base.read(f,name)
            if name in ('modules','joint'):
                row=next(e for e in data if e.get('schema')=='intent-modules/1' and e['kind']==kind)
                before=row
                for part in field.split('.')[:-1]:
                    before=before[part]
                key=field.split('.')[-1]
                if before[key]==new:
                    raise RuntimeError('ineffective mutation')
                before[key]=new
            return data
        try:
            audit['check'](active/case,['active']*4,SimpleNamespace(**dict(vars(base),read=altered)),g2.ORDER,models,[])
        except ValueError as e:
            rejected.append([case,kind,field,str(e)])
        else:
            raise ValueError('accepted mutation '+field)
    return rejected


def summarize(groups,modes,bad):
    models=(json.loads(g2.graph.model_bytes()),json.loads(g2.model_bytes())['heads'])
    compare(groups)
    results={}
    samples=[]
    for label,flags in modes.items():
        stats=[]
        for case in check['CASES']:
            records=[]
            result=audit['check'](groups[label]/case,flags,base,g2.ORDER,models,records)
            stats.append(result)
            if label=='active':
                samples.extend(records)
        results[label]={k:sum(row[k] for row in stats) for k in
                        ('calls','ranks','tasks','binds','callbacks','feedback','parentDraws','events')}
        results[label].update(maxError=max(s['maxError'] for s in stats),
            kinds=dict(sum((Counter(s['kinds']) for s in stats),Counter())),
            scores=dict(sum((Counter(s['scored']) for s in stats),Counter())))
    for name in check['FAULTS']:
        expected='module SHA' if name in ('badModel','badPin') else 'module cleanup' if name=='badRebind' else 'module modes'
        need(bad[name]=='patrol intent: '+expected,'wrong rejection '+name)
    return dict(status='PASS_BCL_ONLY',graph=g2.PARENT,model=g2.SHA,architecture=g2.ABI,
                scenarios=check['CASES'],modes=modes,counts=results,negative=bad,source=pins(),graphPins=g2.PINS,
                mutations=mutations(groups['active'],models),guard=check['GUARD'],samples=len(samples),gameStarts=0,training=False),samples


def verify(path,pin):
    need(hashlib.sha256(path.read_bytes()).hexdigest()==pin,'archive pin')
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        need(len(set(names))==len(names) and all(name.startswith('evidence/') and '..' not in name.split('/')
             and name.endswith(('.json','.jsonl')) for name in names) and
             sum(i.file_size for i in z.infolist())<128*1024*1024,'BCL archive layout')
        root=zipfile.Path(z,'evidence/')
        prior=json.loads((root/'report.json').read_bytes())
        groups={k:root/k for k in check['modes']()}
        expected,samples=summarize(groups,check['modes'](),prior['negative'])
        need(base.enc(expected)==(root/'report.json').read_bytes() and
             b''.join(map(base.enc,samples))==(root/'samples.jsonl').read_bytes(),'report or sample drift')
        print(json.dumps(dict(status=expected['status'],verified=len(names),report=base.sha(base.enc(expected)),
              model=g2.SHA,active=expected['counts']['active']),sort_keys=True))


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2])
