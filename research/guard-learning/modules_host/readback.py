"""Portable verifier additions. The projection appends the pinned legacy readers."""
import base64
from contextlib import ExitStack
import json
import math
from pathlib import Path
import sys
from collections import Counter
import evalspec as spec
import intent_spec as gate
from gate_model import ZERO, forward, load
from gate_history import History, Observation, Outcome

need, same, key = spec.need, spec.exact, spec.key
HERE = Path(__file__).resolve().parent
# math_reader has a relative repository fallback. Resolve all imports from the signed
# flat directory, including reference, before executing its module-level import.
def load_readers():
    saved=sys.path[:]
    try:
        sys.path.insert(0,str(HERE))
        import reference, stream, math_reader
        sys.path.insert(0,str(HERE))
        import modules_reader
        for mod in (reference,stream,math_reader,modules_reader):
            need(Path(mod.__file__).resolve()==HERE/(mod.__name__+'.py'),'reader identity')
        return modules_reader
    finally:
        sys.path[:]=saved


def raw_model(root,name,sha):
    b=(root/name).read_bytes()
    need(spec.sha(b)==sha,'model bytes '+name)
    return b


def binding(root,manifest,e):
    gate.check_roots(spec.load(root/'build.json'),spec.load(root/'source/coverage.json',gate.ROOTS))
    image=spec.load(root/'image.json',gate.IMAGE)
    fit=spec.load(root/'fit.json',gate.FIT)
    meta=spec.load(root/'module-build.json',gate.BUILD)
    pins=manifest['api']['trial']['sources']['control']
    trust=(root/'projected/Trust.cs').read_text()
    study=e['study']
    need(study['plan']==pins['validation_graph/PLAN.md']==gate.GAME_PLAN and
         study['stability']==pins['spatial_move/PLAN.md'] and study['point']==pins['spatial_move/model.json'] and
         study['integration']==pins['intent_control/INTEGRATION.md'] and study['release']==pins['intent_control/RELEASE.md']
         and study['protocol']==fit['plan']==gate.PROTOCOL and study['roots']==gate.ROOTS and
         image['original']==manifest['api']['dda'] and image['path']==gate.DDA and
         image['dda']==gate.LIVE==spec.load(root/'engine.json')[gate.DDA] and
         meta['parent']==gate.GRAPH and meta['image']==gate.IMAGE and
         fit['model']==study['controller']==gate.POLICY and
         manifest['managed']['GateHost.cs']==pins['modules_host/GateHost.cs'] and
         manifest['managed']['Resident.cs']==gate.BINDING and trust.count('GraphMode="active"')==1 and
         manifest['readers']['gate_model.py']==pins['intent/model.py'] and
         manifest['readers']['verify_gate.py']==pins['intent_control/verify_gate.py'],'host source / PE')
    for parent, section in [('intent_graph','graphSources'),('intent_modules','source')]:
        for f,v in meta[section].items():
            need(pins[parent+'/'+f]==v,'inconsistent model source '+f)
    for f,v in gate.READERS.items():
        need(manifest['readers'][Path(f).name]==pins[f]==v,'independent verifier '+f)
    for label,name,digest in [('Intent','intent',gate.POLICY),('Point','point',study['point']),
                              ('Graph','graph',gate.GRAPH),('Module','modules',gate.MODULES)]:
        data=raw_model(root,name+'.json',digest)
        need(trust.count(label+'Digest="'+digest+'"')==1 and
             trust.count(label+'Weights="'+base64.b64encode(data).decode()+'"')==1,'unbound '+label)
    load((root/'intent.json').read_bytes(),gate.POLICY)
    load_readers()


def graph_branch(row, previous, renewed):
    # The resume model is observed. The active G1 plan has sole control at a cache hit.
    cache=row['branch']=='cache'
    if cache:
        need(previous and row['oldGoal']==previous['actual']>0 and row['reason'] in
             ('graph_keep','graph_replace'),'cache provenance')
    else:
        need(row['branch'] in ('no_room','no_goal','expired','arrived') and
             row['reason']==row['branch'],'legacy branch')
        if row['branch'] in ('expired','arrived'):
            need(previous and row['oldGoal']==previous['actual']>0,'prior target')
            if row['branch']=='arrived':
                need(row['origin']==row['oldGoal'],'arrival')
        else:
            need(row['oldGoal'] is None,'unexpected prior target')
    apply=cache and row['reason']=='graph_replace'
    protected=bool(previous and previous['ticket']['binding'] in renewed)
    need(row['eligible'] is cache and row['suggested'] is apply and row['applied'] is apply and
         row['protectedRank'] is protected and row['veto'] is False and row['restored'] is False and
         row['pauseAt'] is None and row['ranked'] is (apply if cache else row['branch']!='no_room'),
         'graph decision provenance')


def actual_point(d, goal, row, index):
    # Called only after _points has verified the old score vector, mask and chosen ID.
    x=index.pop((row['seat'],row['seq']))
    m=x['data']
    same([x['actor'],x['frame'],m['goal'],m['binding'],m['original'],m['ids']],
         [row['actor'],row['frame'],goal,d['binding'],d['original'],d['ids']],'spatial provenance')
    ids=d['ids']
    prior=-1 if d['selected'] is None else ids.index(d['selected'])
    i=m['index']
    need(type(i) is int and type(m['legacy']) is int and m['legacy']==prior and
         (0<=i<len(ids) if prior>=0 else i==-1) and
         d['applied'] is (i>=0 and i==prior) and
         m['point']==(ids[i] if i>=0 else d['original']),'space override')
    if i<0:
        return None,None
    node,=[n for n in d['graph'] if n['id']==ids[i] and n['hull']==goal]
    return ids[i],[node['x']+d['cx'],node['y']+d['cy']]


# In-process only. No cache files or accepted summaries from the run are trusted.
# The repeated immutable prefixes are hashed again. A fresh unpack starts empty.
_verified={}


def review(mode,game,actors,tapes,raw,ev,records,root,seal):
    need(len(actors)==2 and type(records) is list,'reader input')
    result=load_readers().review_game(game=game,mode=mode,actors=actors,
        graph=tapes['graph'],modules=tapes['modules'],joint=tapes['joint'],
        intent=tapes['intent'],point=tapes['spatial'],runtime=raw,events=ev,records=records,
        g1=raw_model(root,'graph.json',gate.GRAPH),g2=raw_model(root,'modules.json',gate.MODULES))
    need(result['game']==game and result['mode']==mode,'reader result')
    model=load(raw_model(root,'intent.json',gate.POLICY),gate.POLICY)
    high=replay(game,'resume',model,tapes['intent'],raw,records,ev)
    points=[x for x in tapes['modules'] if x['module']=='space' and x['kind']=='point']
    idx={(x['seat'],x['data']['rankSeq']):x for x in points}
    need(len(idx)==len(points),'duplicate space point')
    point_pin=seal['spatial']['policy']
    old=audit_points(game,'active',tapes['spatial'],tapes['intent'],raw,ev,
                     raw_model(root,'point.json',point_pin),point_pin,idx)
    need(not idx,'unclaimed space point')
    return dict(high,seal=seal,spatial=old,review=result)


def reconstruct(p,j,ev,raw,records,summary):
    from reconcile import columns
    root=p.parent.parent/'pending'
    request=spec.load(root/'request.json')
    e=spec.load(root/'eval.json',request['evaluation'])
    i,game=j['ordinal'],j['episode']
    mode=e['study']['matrix'][p.name][i]
    kinds=['life_endpoint','reach_seal','before_clear','drained','intent_seal','native_end']
    phase=[r for r in ev if r['kind'] in kinds]
    same([r['kind'] for r in phase],kinds,'seal order')
    need(all(x['game']==game and x['tick']==phase[0]['tick'] for x in phase),'seal clock')
    actors,=[r['data']['ids'][:2] for r in ev if r['kind']=='stage']
    seal=dict(index=i,episode=game,job=key(j),actors=actors,detached=True,parentDraws=0)
    streams={}
    folder=p/'capture'
    for k,role,model in [('intent','resume',gate.POLICY),('spatial','active',e['study']['point']),
                         ('graph','active',gate.GRAPH),('modules',mode,gate.MODULES),('joint','ordered',None)]:
        name=k+str(i)+'.jsonl'
        streams[k],sha=columns(folder/name)
        seal[k]=dict(name=name,mode=role,rows=len(streams[k]),sha=sha,policy=model)
    same(phase[4]['data'],seal,'detached seals')
    # Preserve lexical JSON, including the native rendering of floating-point values.
    with ExitStack() as stack:
        files={k:stack.enter_context((folder/seal[k]['name']).open('rb')) for k in ('graph','modules','joint')}
        for r in streams['joint']:
            source={'intent-graph/1':'graph','intent-modules/1':'modules'}[r['schema']]
            line=files[source].readline()
            need(line and line==files['joint'].readline(),'not the original callback')
        need(all(not f.read(1) for f in files.values()),'joint coverage')
    need(summary['draws']==0 and len(records)==summary['new'] and len(streams['intent'])==summary['choose']
         and all(x['sample'] is x['counter'] is None and x['source']=='graph' for x in records),
         'parent draw or request coverage')
    if Path(sys.argv[0]).resolve()!=HERE/'run.py':
        # A standalone reader always replays the entire game, even if called repeatedly.
        return review(mode,game,actors,streams,raw,ev,records,root,seal)
    need(root/'source'==HERE and Path(request['root'])==root.parent,'not the live package')
    # The native gate file commits exact bytes through this round in both logs. audit122
    # verifies the two prefix hashes separately, including when later rounds have arrived.
    for name,sha in request['files'].items():
        f=root/name
        need(f.resolve()==f and f.is_file() and spec.sha(f.read_bytes())==sha,'changed input '+name)
    fp=key([str(root),key(request),spec.sha((p/f'gate{i}.ready').read_bytes()),
            key(j),seal,mode,actors,key(ev),key(raw),key(records),key(summary)])
    return reuse(game,fp,lambda:review(mode,game,actors,streams,raw,ev,records,root,seal))


def reuse(game,fp,audit):
    if game in _verified:
        digest,result=_verified[game]
        need(digest==fp,'modified replay inputs')
        return json.loads(result)
    need(len(_verified)<4,'too many admissions')
    result=spec.raw(audit())
    _verified[game]=fp,result
    return json.loads(result)
