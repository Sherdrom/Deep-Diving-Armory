"""Inspect the optional research profile and compare disabled and shadow behavior with the parent."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(HERE),str(ROOT)]
from intent_contract import check as original
import point_project
import point_model


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def describe(mode="off"):
    """The original registry is immutable. Report the resolved execution surface of the private host."""
    table=original.read_table()
    original.validate(table)
    require(mode in ("off","shadow","active"),"unknown point mode")
    entry=table["heads"]["spatial_move"]
    require(entry["role"]=="execution" and entry["status"]=="reserved-off","occupied slot")
    head=dict(entry,mode=mode,executes=mode=="active")
    if mode!="off":
        model=point_project.model_bytes()
        weights=point_model.load(model,point_project.POINT_SHA)
        require(all(weights[i*24+8:i*24+24]==[0]*16 for i in range(8)),"unreviewed memory conditioning")
        head.update(status="isolated-development",module=point_model.META["schema"],
                    frequency="once per new nonempty ranked room", mask="directed path and interior placement",
                    fallback="native representative",label="synthetic geometry only",
                    model=point_project.POINT_SHA,parameters=len(weights),features=point_model.FEATURES,
                    memory="immutable enter.h[16]",limit=point_model.LIMIT,
                    activation="dda.patrol.spatial_move/1",hidden=point_model.WIDTH,scoreWidth=1,
                    checkpoint="spatial-checkpoint/1",optimizer="sgd/0.4",randomDraws=0)
    return dict(schema="spatial-profile/1",base=original.TABLE_SHA,head=head,
                route=table["route"]["model"],step=table["route"]["step"],
                roles=["reconsider","route"]+(["spatial_move"] if head["executes"] else []))


def compatibility(archive):
    """Run identical cases through the parent projection and two opt-in combinations."""
    fixture=runpy.run_path(str(HERE/'check.py'))
    parent=fixture['parent']
    helper=runpy.run_path(str(ROOT/'intent_commitment/check.py'))
    once=fixture['once']
    cases=parent['cases']()+[('compat'+s,s,'learned','resume') for s in
            ('duo','expire','interrupt','late','arrive','forced','isolated','empty','noroom','death','zero')]
    with TemporaryDirectory(prefix='point-compat-',dir='/private/tmp') as folder:
        base=Path(folder)
        require(sha256(archive.read_bytes()).hexdigest()==point_project.parent.policy.PARENT,'archive')
        with ZipFile(archive) as z:
            first=base/'first.zip'
            first.write_bytes(z.read('evidence/patrol-intent-ict7ef5ca8448f8.zip'))
        models,low=helper['models'](first)
        models['spatial']=json.loads(point_project.model_bytes())
        compare={}
        for mode in ('parent','off','shadow'):
            path=base/mode
            path.mkdir()
            loader=runpy.run_path(str(ROOT/'intent_gate/check.py'))
            fn=parent['configure'](loader,path)
            prior=fn.__globals__['inputs']
            def inputs():
                src=prior()
                def world():
                    fields=src['fixture_sources']()
                    body=once(fields['WorldTypes'],'(int X,int Width) Rect => (ID*200-100,200);',
                              '(int X,int Width,int Height) Rect => (ID*200-100,200,210);')
                    body=once(body,'public bool IsDisabled => false;',
                              'public int ID=>hull.ID; public bool Removed=>false; public bool IsDisabled=>false;')
                    return dict(fields,WorldTypes=body)
                return dict(src,fixture_sources=world)
            fn.__globals__.update(inputs=inputs,project=parent['project'] if mode=='parent' else point_project.project)
            body=parent['fixture']()
            body=once(body,'            points[0].linkedTo.Add(points[i]);',
                      '            { points[0].linkedTo.Add(points[i]); points[i].linkedTo.Add(points[0]); }')
            if mode=='shadow':
                body=once(body,'        Bind(head,mode,pin);','''        Bind(head,mode,pin);
        var data=File.ReadAllBytes("spatial");
        AppDomain.CurrentDomain.SetData(PatrolBridge.PointKey,Tuple.Create(data,Hash(data),"shadow",
            (Action<string>)(text=>File.AppendAllText(Path.Combine(Root,"point.jsonl"),text+"\\n"))));''')
            (path/'Fixture.cs').write_text(body)
            out=fn(path,loader['original'](),cases,models,low,helper['encode'],True)
            compare[mode]={}
            for game,_,_,_ in cases:
                for f in (out/game).iterdir():
                    if f.name!='point.jsonl':
                        compare[mode][(game,f.name)]=sha256(f.read_bytes()).hexdigest()
            if mode=='shadow':
                count=sum(len(fixture['read'](f)) for f in out.glob('*/point.jsonl'))
                require(count>0,'no shadow choices')
            else:
                require(not any(out.glob('*/point.jsonl')),'disabled stream')
        require(compare['parent']==compare['off']==compare['shadow'],'parent drift')
        return dict(cases=len(cases),sameFiles=len(compare['parent']),shadowRows=count)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--compare',type=Path)
    options=parser.parse_args()
    profiles={m:describe(m) for m in ('off','shadow','active')}
    report=dict(profiles=profiles)
    if options.compare:
        report['comparison']=compatibility(options.compare)
    print(json.dumps(report,sort_keys=True,ensure_ascii=False))
