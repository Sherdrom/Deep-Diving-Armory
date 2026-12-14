"""Independent, read-only accounting. No primary module import, test run or binary required."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pins import BASE,LIB,PRIOR,PREVIOUS,OLD,WORK,STOP,check,sha,encode
import json
import zipfile

P=BASE.parent
PIN='8e2dd7a119c908079131e84a731906965653d3bac7ec8274ce740c547e15abf3'
def pin(f):return sha((P/f).read_bytes())
def same(a,b,msg):check(encode(a)==encode(b),msg)
def unique(pairs):
    d=dict(pairs)
    check(len(d)==len(pairs),'duplicate key')
    return d
def decode(raw):return json.loads(raw,object_pairs_hook=unique)
def read(f):return decode((P/f).read_bytes())


def frozen():
    seal=read('freeze.json')
    check(sha(PRIOR.read_bytes())==seal['old']==OLD and sha(PREVIOUS.read_bytes())==seal['predecessor']==
          'df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106','old ZIPs')
    with zipfile.ZipFile(PRIOR) as z:
        get=lambda s:z.read('evidence/'+s)
        check(sha(get('workspace.json'))==seal['workspace']==WORK and sha(get('receipt.json'))==seal['receipt']==STOP,
              'old rejection')
        ws=decode(get('workspace.json'))
        check(len(ws)==9 and all(sha(get(x['member']))==x['sha256'] for x in ws.values()),'old sources')
        old=get(ws['audit.py']['member']).decode()
        check(old.count("w['round']==1")==1 and sha(old.replace("w['round']==1","w['round']==expected_epoch[name]").encode())==seal['reader'],'exact delta')
        check(sha(get('fields.jsonl'))==read('primary.json')['ledger'],'same catalog')
    for f,h in seal['pre'].items():
        check(pin(f)==h,'precheck '+f)
    for f,h in seal['source'].items():
        check(pin('source/'+f)==h,'source '+f)
    plan=read('contract.json')
    check(pin('contract.json')==PIN and seal['policy']==dict(compile=1,processes=2,groups=48,precheck=10,
          negative=10,main=28,formal=1,review=1,native=0),'contract and budget')
    build=read('build.json')
    pe=build['declarations']
    check(pe['image']==build['image']==seal['compiled']==plan['identities'][0]['source'] and
          pe['module']==plan['identities'][0]['mvid']==plan['identities'][1]['mvid'],'declarations')
    check(build['sources']['Pilot.cs']==pin('source/Pilot.cs'),'same pilot')
    for f in ('Cases.cs','Reads.cs','Fair.cs','Metadata.cs'):
        check(build['sources'][f]==ws[f]['sha256'],'BCL input '+f)
    return plan,pe


def stream(label,plan,pe):
    start=read(label+'.start')
    lock=read(label+'.lock')
    expected=plan['pilot' if label=='pilot' else 'order']
    check(start==dict(label=label,at=start['at'],image=pe['image'],contract=PIN,
          seal=None if label=='pilot' else pin('freeze.json')),'start')
    check(start['at']<lock['end'] and lock['end']-start['at']<30*10**9 and lock==dict(start,
          exit=0,end=lock['end'],sha=pin(label+'.jsonl')),'closed output')
    rows=[decode(x) for x in (P/(label+'.jsonl')).read_bytes().splitlines()]
    check([r['name'] for r in rows]==expected and len(rows)==len(set(expected)),'emission order')
    d={x['name']:x['value'] for x in rows}
    same(d['images'],dict(planned=1,bound=2,unbound=[],instances=plan['identities']),'loaded instances')
    check(d['post-cut'] is False,'disconnect')
    return d


def inspect(name,t,plan,pe,mini):
    spec=plan['events'][name]
    epoch=0 if name in ('fifo','sliced','cut-link','dormant') else 2 if name=='later-round' else 1
    check(spec['epoch']==epoch,'epoch contract')
    same([t['before'],t['after']],[[True],[name!='cut-link']],name+' lifetime')
    g,=t['searches']
    s=g['stats']
    roots=g['roots']
    same(roots,[v['root'] for v in spec['rows']],name+' declarations')
    check(s['group']=='dispatch' and s['roots']==len(roots) and 0<=s['seconds']<3 and
          0<=s['nodes']<=150000 and 0<=s['reads']<=1000000 and 0<=s['maxDepth']<=56 and
          s['errors']==0 and all(t['limits'][k]==v for k,v in
          dict(Nodes=150000,Reads=1000000,Levels=56,seconds=3).items()),name+' budget')
    if name=='fifo':
        check(not t['proofs'] and s['nodes']==150000 and s['cursor']==1 and s['reads']==149998 and
              s['accepted']==[0,1] and not s['rejected'] and s['cutoff']=='nodes','old fanout')
        return [],[]
    lanes=s['byRoot']
    hz=t['limits']['frequency']
    check(len(lanes)==len(roots) and hz>0 and t['limits']['slice']==32,'accounting')
    for k in ('cursor','nodes','reads','weak','excluded','errors','replayBudget','depthLimit','skippedArrays'):
        check(s[k]==sum(c[k] for c in lanes) and all(type(c[k]) is int and c[k]>=0 for c in lanes),name+'/'+k)
    check(s['reads']+s['replayBudget']<=1000000 and s['maxDepth']==max(v['maxDepth'] for v in lanes)
          and sum(c['workTicks'] for c in lanes)/hz<=s['seconds']+0.000001,'timing or reads')
    check(s['accepted']==[i for i,v in enumerate(lanes) if v['read']] and
          s['rejected']==[i for i,v in enumerate(lanes) if not v['read']],'read partition')
    costs=[]
    for i,(c,r,b) in enumerate(zip(lanes,roots,spec['rows'])):
        identity=pe['fields'][r['owner']].get(r['field'])
        check((identity and identity['token'])==b['token'] and (identity is None or identity['static']),'PE declaration')
        w=c['witness']
        same(w,b['witness'],name+'/expected witness')
        if w is not None:
            inst=r['instance']
            check(inst in (0,1) and w['instance']==inst and w['round']==epoch and w['module']==pe['module']
                and w['token']==identity['token'] and w['owner']==r['owner'] and w['field']==r['field']
                and plan['identities'][inst]['context']==inst,'witness origin')
        stop='complete' if mini and name=='sliced' else b['stop']
        check(c['read'] is b['read'] and c['reason']==b['reason'] and c['stop']==stop and
              c['root']==i and c['pending']==c['nodes']-c['cursor']>=0 and c['next']>=0 and
              c['workTicks']>=0 and c['slices']>=0 and c['maxDepth']<=56,'per-root debit')
        check((not c['read'] and c['nodes']==c['reads']==0) or
              (c['read'] and c['reads']>=1 and (w is not None or r['basis']=='no-cctor')),'access')
        if c['stop']=='complete':
            check(not c['pending'] and not c['depthLimit'] and not c['skippedArrays'],'truncated')
        costs.append(dict(case=name,root=r,account=c,frequency=hz))
    proofs=[]
    check(len(t['proofs'])==len(spec['proofs']),name+' number of paths')
    for a,b in zip(t['proofs'],spec['proofs']):
        root=a['root']
        lane=lanes[roots.index(root)]
        edges=a['edges']
        check(lane['stop']=='complete' and a['target']==0 and len(edges)==len(b['edges']) and
              lane['replayBudget']==len(edges)>0 and lane['discarded']==0 and root==b['root'],'path budget')
        check(edges[0]['owner']==root['owner'] and edges[0]['field']==root['field'] and
              edges[0]['index']==-1 and not edges[-1]['boxed'],'static first edge required on failures too')
        expected=[]
        for j,(e,desired) in enumerate(zip(edges,b['edges'])):
            same(e,desired,name+' edge '+str(j))
            if j>0 and e['field'] is None:
                check(e['index']==0 and e['owner']=='[]' and edges[j-1]['type'].endswith('[]'),'array')
            elif j>0:
                check(e['index']==-1 and e['owner']==edges[j-1]['type'],'chain')
            expected.append('value-step' if e['boxed'] else 'same-reference')
        fails=name in ('replaced-edge','cut-link')
        check(a['confirmed'] is (not fails) and a['reason']==('changed-reference' if fails else 'same-object')
             and a['replay']==([] if fails else expected),'replay outcome')
        proofs.append(dict(case=name,**a))
    check(sum(len(x['edges']) for x in proofs)==s['replayBudget'],'exact charge')
    return costs,proofs


def verify():
    plan,pe=frozen()
    mini=stream('pilot',plan,pe)
    for name,t in mini.items():
        if name in plan['events']:
            inspect(name,t,plan,pe,True)
    attacks=read('negative.json')
    labels=[]
    for attack in attacks:
        name=attack['case']
        try:
            inspect(name,attack['event'],plan,pe,True)
        except (ValueError,KeyError,IndexError):
            labels.append((name,attack['where']))
        else:
            raise ValueError('false admission')
    check(labels==[('cut-link','witness'),('exact','witness'),('exact','witness'),('base-read','witness'),
        ('different-instance','witness'),('sliced','path-root'),('cut-link','first-edge'),('replaced-edge','first-edge'),
        ('sliced','path'),('replaced-edge','replay')],'negative cases')
    d=stream('main',plan,pe)
    with zipfile.ZipFile(PREVIOUS) as old:
        metadata=decode(old.read('evidence/pending/build.json'))['metadata']
    for label,f in [('engine-meta','DedicatedServer.dll'),('physics-meta','Farseer.NetStandard.dll')]:
        x=d[label]
        check(all(metadata[f][k]==x[k] for k in ('sha','mvid','name')),'static metadata')
    check(d['post-queue'] is False and d['cctor-count']==0 and d['end']==dict(initializers=0,gameLoaded=False),'dormant')
    costs=[]; paths=[]; checked={}
    for name,t in d.items():
        if name not in plan['events']:
            continue
        c,q=inspect(name,t,plan,pe,False)
        if name=='fifo':
            continue
        costs.extend(c)
        paths.extend(q)
        s=t['searches'][0]['stats']
        check(t['before']==[True],'retention gate')
        checked[name]=dict(confirmed=[v['root']['field'] for v in q if v['confirmed']],
                           stop=s['cutoff'],block='retained')
    primary=read('primary.json')
    same(primary['checked'],checked,'admission')
    check(primary['lock']==pin('main.lock'),'closed log binding')
    for k,items in [('costs',costs),('paths',paths)]:
        check((P/(k+'.jsonl')).read_bytes()==b''.join(map(encode,items)),k+' export')
    def lanes(k):return d[k]['searches'][0]['stats']['byRoot']
    large,small=lanes('sliced')
    check((large['nodes'],large['pending'],large['next'],large['slices'])==(149997,149997,149996,4688)
          and small['nodes']==small['cursor']==small['reads']==3 and small['slices']==1,'equal node cap')
    check(lanes('read-cap')[0]['reads']==1000000 and lanes('read-cap')[0]['discarded']==1
          and lanes('depth')[0]['maxDepth']==56 and lanes('depth')[0]['depthLimit']==1,'hard boundaries')
    check([lanes(k)[0]['weak'] for k in ['weak','weak-table','dependent']]==[2,1,1],'non-strong')
    check(len(paths)==9 and sum(p['confirmed'] for p in paths)==7 and len(checked)==20,'totals')
    return dict(status='PASS-SYNTHETIC',old='STOP',image=pe['image'],cases=len(d),mini=len(mini),
        mutations=len(attacks),confirmed=7,changed=2,lanes=len(costs),blocked=len(checked),
        digests={f:pin(f) for f in ('freeze.json','primary.json','main.lock','paths.jsonl','costs.jsonl')},
        native=0,updates=0,realRoot=None)


if __name__=='__main__':
    def deny(event,args):
        if event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen','socket.connect','socket.bind'):
            raise PermissionError(event)
        if event=='open' and isinstance(args[2],int) and args[2]&3:
            raise PermissionError('write')
    sys.addaudithook(deny)
    sys.stdout.buffer.write(encode(verify()))
