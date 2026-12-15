"""Exercise actual projected room selection, steering and feedback without starting the engine."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import runpy
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
G = HERE.parent
sys.path.insert(0, str(HERE))
import point_project as spatial
import point_model as model
from point_audit import audit_points

parent = runpy.run_path(str(G/'intent_resume/check.py'))
once = spatial.parent.policy.adapter()['once']
CASES = "off shadow arrive left timeout death invalid removed detach duo yield cache single empty cap disconnected".split()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def types(files):
    result = dict(files)
    code = result['WorldTypes']
    for old, new in [
            ("public Vector2 WorldPosition => Vector2.Zero;", "public Vector2 Shift; public Vector2 WorldPosition => Shift;"),
            ("new(ID*200,0);", "Submarine.Shift+new Vector2(ID*80,0);"),
            ("(int X,int Width) Rect => (ID*200-100,200);", "(int X,int Width,int Height) Rect => (ID*80-400,800,420);"),
            ("public bool IsDisabled => false;", """public int ID { get; set; }=hull.ID;
    public Vector2 Offset;
    public bool IsDisabled { get; set; }
    public bool Removed { get; set; }"""),
            ("public object? Ladders => null;", "public object? Ladders { get; set; }"),
            ("public object? ConnectedGap => null;", "public object? ConnectedGap { get; set; }"),
            ("=> hull.WorldPosition;", "=> hull.WorldPosition+Offset;"),
            ("public Vector2 WorldPosition => CurrentHull.WorldPosition;", "public Vector2 Offset; public Vector2 WorldPosition => CurrentHull.WorldPosition+Offset;")]:
        code = once(code, old, new)
    result["WorldTypes"] = code
    return result


def fixture():
    raw = parent['fixture']()
    raw = once(raw, '        var actors = new[]{', '''        var sidePoint=new WayPoint(rooms[1]) { ID=100, Offset=new(-200,0) };
        if (layout.StartsWith("pt_"))
        {
            points[0].linkedTo.Clear();
            points[1].Offset=new(190,0);
            void Add(WayPoint node, bool connected=true)
            {
                if (node!=points[1]) WayPoint.WayPointList.Add(node);
                node.linkedTo.Add(points[0]);
                if(connected) points[0].linkedTo.Add(node);
            }
            Add(points[1], layout is not ("pt_empty" or "pt_single" or "pt_disconnected"));
            Add(sidePoint, layout is not ("pt_empty" or "pt_disconnected"));
            Add(new(rooms[1]) {ID=102, Ladders=new(), Offset=new(-360,0)});
            Add(new(rooms[1]) {ID=103, ConnectedGap=new(), Offset=new(-320,0)});
            Add(new(rooms[1]) {ID=104, Offset=new(440,0)});
            Add(new(rooms[1]) {ID=105, Offset=new(240,0), IsDisabled=true});
            Add(new(rooms[1]) {ID=106, Offset=new(-200,0)},layout is not ("pt_empty" or "pt_disconnected"));
            Add(new(rooms[1]) {ID=107, Offset=new(201,0)},false);
            if(layout=="pt_cap") for(int k=0;k<63;k++) Add(new(rooms[1]) {ID=200+k, Offset=new(-230-k,0)});
        }
        var actors = new[]{''')
    raw = once(raw, '        Bind(head,mode,pin);', '''        Bind(head,mode,pin);
        if(layout.StartsWith("pt_") && layout!="pt_off")
        {
            byte[] data=File.ReadAllBytes("spatial");
            void Report(string s) => File.AppendAllText(Path.Combine(Root,"point.jsonl"),s+"\\n");
            AppDomain.CurrentDomain.SetData(PatrolBridge.PointKey,Tuple.Create(data,Hash(data),
                layout=="pt_shadow" ? "shadow" : "active",(Action<string>)Report));
        }''')
    return once(raw, 'if (layout.StartsWith("pause_"))',
                (HERE/'Trials.cs').read_text()+'\nelse if (layout.StartsWith("pause_"))')


def numeric():
    state, raw = model.warm()
    check(raw == spatial.model_bytes(), "model bytes")
    w = model.load(raw, spatial.POINT_SHA)
    batch = model.synthetic()
    check(model.gradient(w, batch)[0] < model.gradient(model.initial()["weights"], batch)[0], "warmup")
    mixed = [(xs, [math.sin(i+3*k) for i in range(16)], y) for k, (xs, _, y) in enumerate(batch[:4])]
    loss, grad = model.gradient(w, mixed)
    err = 0.
    for j in range(len(w)):
        def obj(s):
            wp = list(w)
            wp[j] += s
            return model.gradient(wp, mixed)[0]
        err = max(err, abs(grad[j]-(obj(1e-5)-obj(-1e-5))/2e-5))
    check(err < 1e-8, "finite difference")
    s, _ = model.update(state, mixed)
    check(s == model.update(json.loads(model.canonical(state)), mixed)[0] and s["parent"] ==
          model.sha(model.canonical(state)) and w == state["weights"] and s["weights"] != w, "resume")
    h, x = [0.]*16, [0.]*8
    check(model.select(w, [], h)==([], None) and model.select(w,[x]*64,h)[1]==0, "tie/empty")
    for f in [lambda: model.select(w,[x]*65,h), lambda: model.select(w,[x],h[:-1]),
              lambda: model.select(w,[[float("nan")]*8],h), lambda: model.select(w,[x[:-1]],h),
              lambda: model.load(raw,"0"*64),lambda: model.gradient(w,[([x],h,0)]),
              lambda: model.gradient(w,[([x,x],h,2)]),lambda: model.features(9,0,12,3,5,6,2,0)]:
        try:
            f()
        except ValueError:
            continue
        raise ValueError("missing refusal")
    return dict(parameters=len(w), derivative_error=err, synthetic_loss=model.gradient(w,batch)[0],
                initial_loss=model.gradient(model.initial()["weights"],batch)[0], model=spatial.POINT_SHA)


def read(p):
    return [json.loads(line) for line in p.read_bytes().splitlines()]


def exercise(folder, archive):
    helper = runpy.run_path(str(G/'intent_commitment/check.py'))
    if model.sha(archive.read_bytes()) == spatial.parent.policy.PARENT:
        with ZipFile(archive) as z:
            archive = folder/'control.zip'
            archive.write_bytes(z.read('evidence/patrol-intent-ict7ef5ca8448f8.zip'))
    models, low = helper['models'](archive)
    loader = runpy.run_path(str(G/'intent_gate/check.py'))
    fn = parent['configure'](loader,folder)
    original = fn.__globals__['inputs']
    def inputs():
        src = original()
        return dict(src, fixture_sources=lambda:types(src['fixture_sources']()))
    fn.__globals__.update(inputs=inputs,project=spatial.project)
    (folder/'Fixture.cs').write_text(fixture())
    models["spatial"] = json.loads(spatial.model_bytes())
    cases = [(item, 'pt_'+item, 'learned','resume') for item in CASES]
    out = fn(folder,loader['original'](),cases,models,low,helper['encode'],True)
    events = {name:read(out/name/'point.jsonl') for name in CASES[1:]}
    check(not (out/'off'/'point.jsonl').exists(), "old path")
    for name, rows in events.items():
        check(len([e for e in rows if e["kind"]=="choice"])==(2 if name=="duo" else 1),name)
        for r in rows:
            if r["kind"]=="choice":
                d=r["data"]
                expected = {"cap":65,"empty":0,"disconnected":0,"single":1}.get(name,2)
                check(len(d["ids"])==expected and d["overflow"]==(expected>64), "domain "+name)
                if expected in (1,2):
                    check(d['selected']==100 and d['applied']==(name!='shadow'),"selection "+name)
                else:
                    check(d['selected'] is None and not d['applied'], "fallback "+name)
    reasons = dict(arrive='reached',left='left',timeout='timeout',death='inactive',invalid='invalid',
                   removed='invalid',detach='invalid',yield_='yield')
    for k,reason in reasons.items():
        rows=events[k.rstrip('_')]
        check(rows[-1]['kind']=='end' and rows[-1]['data']['reason']==reason,"lifetime "+k)
    check([r['kind'] for r in events['arrive']]==['choice','sent','enter','final','arrive','end'],"endgame")
    check(len(events["shadow"])==1 and events['timeout'][-1]['frame']==122,"activation")
    errors=[]
    def audit(name, stream):
        p=out/name
        return audit_points(name,'shadow' if name=='shadow' else 'active',stream,
                            read(p/'intent.jsonl'),read(p/'runtime.jsonl'),[],spatial.model_bytes(),spatial.POINT_SHA)
    for name, rows in events.items():
        errors.append(audit(name,rows)['maxScoreError'])
    bad=[(0,'origin',123),(0,'binding','0'*64),(0,'call',22),(0,'applied',False),
         (0,'selected',20),(0,'scores',[7,8]),(0,'ids',[100]),(0,'overflow',True),
         (1,'px',35000),(2,'room',0),(3,'id',7),(4,'ax',88888),(5,'reason','timeout')]
    for ix, field, value in bad:
        copy=deepcopy(events['arrive'])
        copy[ix]['data'][field]=value
        try:
            audit('arrive',copy)
        except ValueError:
            continue
        raise ValueError('accepted bad '+field)
    return dict(cases=len(CASES),rows=sum(map(len,events.values())),refused=len(bad),
                scoreError=max(errors))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("archive",type=Path)
    parser.add_argument("--out",type=Path,help="keep the synthetic evidence under a new private directory")
    args=parser.parse_args()
    summary=numeric()
    if args.out:
        args.out.mkdir(mode=0o700)
        summary.update(exercise(args.out,args.archive))
    else:
        with tempfile.TemporaryDirectory(dir='/private/tmp') as tmp:
            summary.update(exercise(Path(tmp),args.archive))
    print(json.dumps(summary,sort_keys=True))
