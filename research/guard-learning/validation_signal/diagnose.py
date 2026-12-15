"""Verify a pinned run of closed resident waves and describe the realized signal. Stdout only."""
import argparse
from collections import defaultdict
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
from measures import aggregate, batch_summary, decompose, endpoint_drift, game, need

# Reuse the independent archive/clock/gradient verifier, never production code.
READER=HERE.parent/'validation_series'/'summary.py'
READER_PIN='2b2b6f26416cbe86b5a42a6a23e40b2a68f082b6eab3fb9c70972b4d51c0efe5'


def reader():
    need(sha256(READER.read_bytes()).hexdigest()==READER_PIN, 'archive reader drift')
    spec=importlib.util.spec_from_file_location('resident_readback',READER)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module


v=reader()
HEAD=('state','step','cursor','model')


class TimedArchive(v.Archive):
    """Tap only the verified runtime stream in the existing reader. One wave at a time."""
    def __init__(self,z):
        super().__init__(z)
        self.traces=defaultdict(list)

    def rows(self,path,stack,digest=None):
        for row in super().rows(path,stack,digest):
            if path.endswith('/runtime'):
                ch=row['channel']
                if ch in ('enter','ranks','before','execution','callback','callback_return','actions','switches'):
                    self.traces[row['episode']].append((row['ordinal'],row['frame'],ch,row['data']))
            yield row


def local(root, name):
    need(isinstance(name,str) and name not in ('','.','..') and Path(name).name==name and
         '\\' not in name and not (root/name).is_symlink(),'archive basename')
    return root/name


def pinned(path, pin):
    raw=path.read_bytes()
    need(v.sha(raw)==pin,'marker digest '+path.name)
    doc=v.decode(raw)
    v.subset(doc,'marker',status='PASS',schema='resident-finished/1')
    return doc


def link(path,pin,doc):
    return dict(doc['head'],file=path.name,pin=pin,receipt=doc['receipt'])


def chain(last, tail_hash, plan, waves, first_batch, parent_sha=None):
    """Start at the externally specified last finished marker. Never list the live directory."""
    need(waves>0 and first_batch>0 and v.HASH.fullmatch(plan),'segment range')
    markers=[]
    pos=local(last.parent,last.name)
    expected=tail_hash
    for i in range(waves-1,-1,-1):
        m=pinned(pos,expected)
        a=m['authorization']
        v.subset(a,'schedule',plan=plan,firstBatch=first_batch+2*i)
        cap=m['lastBatch']-a['firstBatch']+1
        need(cap==2 or (cap==1 and i==waves-1),'partial internal wave')
        if markers:
            v.same(markers[-1][1]['previous'],link(pos,expected,m),'previous finished binding')
        markers.append((expected,m))
        expected=m['previous']['pin']
        if i or parent_sha:
            pos=local(last.parent,m['previous']['file'])
    if parent_sha:
        need(expected==parent_sha,'wrong parent SHA')
        base=pinned(pos,parent_sha)
        v.same(m['previous'],link(pos,parent_sha,base),'first previous marker')
        need(base['lastBatch']<first_batch,'parent interval overlap')
    return list(reversed(markers))


def inspect_wave(root,marker,segment,prior,seen,head,probes):
    file=local(root,marker['archive']['file'])
    with file.open('rb') as stream:
        need(v.file_hash(stream)==marker['archive']['sha256'],'ZIP digest '+file.name)
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            archive=TimedArchive(z)
            need(archive.receipt_sha==marker['receipt'],'receipt hash')
            v.subset(archive.receipt,'receipt identity',request=marker['request'],
                     authorization=marker['authorization'])
            parts,auth,child_hash=v.audit_archive(archive,False,head['state'],prior,seen,segment)
            need(len(parts)==1 and child_hash==marker['head']['state'],'unexpected wave head')
            run=archive.obj('hot/result.json')['id']
            cp=archive.obj('pending/fork.json')
            v.same(v.anchor(cp),head,'initial checkpoint')
            first_model=cp['model']
            batches=[]
            remaining=set(archive.traces)
            for i,b in enumerate(parts[0]['batches'],1):
                path=f'hot/{run}/batch-{i:05d}/'
                child=archive.obj(path+'child.json',b['child']['state'])
                episodes=archive.obj(path+'input.json')['episodes']
                signed=[]
                records=[]
                for ep,s in zip(episodes,b['slots']):
                    report,gradient,tickets=game(cp['model'],child['model'],ep,s,archive.traces[ep['game']])
                    remaining.discard(ep['game'])
                    signed.append(gradient)
                    records.append((report,tickets))
                    probes.extend((ep['game'],req['rows'],req['draw']) for req in ep['requests']
                                  if len(req['rows'])>1)
                need(len(records)==2 and sum(len(x[1]) for x in records)==b['multi'],'batch denominator')
                v.same(v.anchor(cp),b['parent'],'batch parent')
                record=dict(number=b['number'],wave=auth['wave'],step=child['step'],start=cp['cursor'],
                            end=child['cursor'],gradient=b['gradient'],retired=b['retired'],
                            sign=''.join('+' if ep['reward']==1 else '-' for ep in episodes),
                            maxSeriesGradientError=b['maxGradientError'],**decompose(cp,child,*signed))
                batches.append((record,records))
                cp=child
            need(not remaining and marker['member']==v.BASE+path+'child.json','wave membership')
            v.same(v.anchor(cp),marker['head'],'final checkpoint')
            return batches,auth,first_model,cp['model']


def audit(last,sha256,plan,waves,first_batch,parent_sha=None):
    markers=chain(last,sha256,plan,waves,first_batch,parent_sha)
    prev=markers[0][1]['previous']
    initial={k:prev[k] for k in HEAD}
    head=initial
    first=markers[0][1]['authorization']
    segment=v.Segment(initial['state'],first_batch,wave=first['wave'],last_batch=markers[-1][1]['lastBatch'],
                      step=initial['step'],cursor=initial['cursor'],plan=plan,grant=first['grant'])
    batches,records,links,probes=[],[],[],[]
    start=None
    seen=set()
    prior=None
    for pin,m in markers:
        try:
            pairs,prior,old,final=inspect_wave(last.parent,m,segment,prior,seen,head,probes)
            if start is None:
                start=old
        except Exception as error:
            raise ValueError(f"{m['archive']['file']}: {type(error).__name__} {error}") from error
        head=m['head']
        links.append(dict(finished=pin,receipt=m['receipt'],archive=m['archive'],lastBatch=m['lastBatch']))
        for b,rs in pairs:
            batches.append(dict(b,games=[r[0] for r in rs]))
            records.extend(rs)
    total=aggregate(records)
    need(len(seen)==total['games']==len(batches)*2 and head['step']-initial['step']==len(batches)
         and len(probes)==total['policy']['multi']
         and total['totals']['draws']+sum(b['retired'] for b in batches)==head['cursor']-initial['cursor'],
         'segment conservation')
    groups={}
    for outcome in (1,-1,None):
        for slot in (0,1,None):
            if slot is None and outcome is None:
                continue
            name={1:'positive',-1:'negative',None:'both'}[outcome]+('-all' if slot is None else '-slot'+str(slot))
            items=[t for t in records if (slot is None or t[0]['slot']==slot)
                   and (outcome is None or t[0]['reward']==outcome)]
            if items:
                groups[name]=aggregate(items)
    by_pair={}
    for sign in ('++','--','mixed'):
        subset=[b for b in batches if (b['sign'] if b['sign'] in ('++','--') else 'mixed')==sign]
        if subset:
            by_pair[sign]=batch_summary(subset)
    net,term=endpoint_drift(start,final,probes)
    return dict(schema='resident-signal/1',status='AUDIT_MATCH',plan=plan,
                readerSha256=READER_PIN,firstBatch=first_batch,previous=prev['pin'],
                initial=initial,final=head,waves=links,total=total,byGame=groups,
                firstVsLast=net,baseVsLast=term,
                steps=batch_summary(batches),byPair=by_pair,batches=batches)


def fmt(x):
    if x is None:
        return '-'
    return format(x,'.6g') if isinstance(x,float) else str(x)


def table(report):
    def row(*items):
        print('\t'.join(map(fmt,items)))
    row(report['status'],report['firstBatch'],report['waves'][-1]['lastBatch'],
        report['initial']['step'],report['final']['step'],report['initial']['cursor'],report['final']['cursor'])
    for label in ('firstVsLast','baseVsLast'):
        row(label,*[f'{k}={fmt(x)}' for k,x in sorted(report[label].items())])
    row('group','games','positive','frames','multi','issued','valid','received','greedyDiff','drawDiff',
        'oldTop','newTop','oldChosen','newChosen','signedLog','TV','normEntropy','top95','near0',
        'lagMedian','flight','callback','noMultiLast600','noFlightLast600')
    for k,r in [('all',report['total']),*sorted(report['byGame'].items())]:
        c,p=r['totals'],r['policy']
        m=p['means']
        row(k,r['games'],r['positive'],c['frames'],p['multi'],c['freshIssued'],c['valid'],c['freshFeedback'],
            p['greedyChange'],p['drawChange'],m['oldTop'],m['newTop'],m['oldSelected'],m['newSelected'],
            m['signedLogDelta'],m['tv'],m['h'],p['old95'],p['nearZero'],r['lag'].get('median'),
            r['flightShare'],r['callbackShare'],r['last600NoMulti'],r['last600NoFlight'])
    row('batch','step','sign','start','end','retired','slot0L2','slot1L2','cosSlots','cancelSlots',
        'momentumLen','freshLen','stepLen','cosM','cancelM','errorV','errorW')
    for b in report['batches']:
        p,m=b['pair'],b['inertia']
        row(b['number'],b['step'],b['sign'],b['start'],b['end'],b['retired'],p['left'],p['right'],
            p['cosine'],p['cancel'],b['momentumLength'],b['feedbackLength'],b['stepLength'],
            m['cosine'],m['cancel'],b['maxVelocityError'],b['maxWeightError'])
    row('batch','slot','reward','frames','multi','issued','valid','received','enteredFrames','callbackFrames',
        'flightFrames','neither','longestGap','tail','lastMulti','lag','withinCancel','greedyDiff',
        'drawDiff','pChosen','pNext','signedLog','lastRankRow','endRow')
    for b in report['batches']:
        for r in b['games']:
            t,p=r['timing'],r['policy']
            f,m=t['flight'],p['means']
            row(b['number'],r['slot'],r['reward'],r['frames'],p['multi'],r['freshIssued'],r['valid'],
                r['freshFeedback'],t['outerFrames'],t['callbackFrames'],f['covered'],f['uncovered'],
                f['longest'],f['tail'],t['last'],t['lag'],r['withinCancel'],p['greedyChange'],p['drawChange'],
                m['oldSelected'],m['newSelected'],m['signedLogDelta'],t['lastMultiOrdinal'],r['endpointLine'])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--last',type=Path,required=True,help='last signed resident-finished JSON, no globbing')
    for arg in ('sha256','plan'):
        ap.add_argument('--'+arg,required=True)
    for arg in ('waves','first-batch'):
        ap.add_argument('--'+arg,type=int,required=True)
    ap.add_argument('--parent-sha',help='optionally read and check the previous finished marker')
    ap.add_argument('--json',action='store_true',help='full JSON instead of TSV sections')
    opts=vars(ap.parse_args())
    raw=opts.pop('json')
    try:
        report=audit(**opts)
    except (ValueError,KeyError,TypeError,IndexError,OSError,AttributeError,RuntimeError) as error:
        sys.exit('REJECT '+str(error))
    if raw:
        sys.stdout.buffer.write(v.encoded(report))
    else:
        table(report)


if __name__=='__main__':
    main()
