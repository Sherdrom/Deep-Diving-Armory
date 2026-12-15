"""Offline-only paired opportunity audit. Input paths and all pins come from the reviewer."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for name,pin in {
        'review':'5f8b575ba765fcd515ead3686cd7d9593a0df005fa11602f59319e4d02006a4e',
        'streams':'0bc77235fdb8f7136be17bb0aae917c997c05a236db0e57d961a9caeff97dd1a',
        'trusted':'17307625ea91446dd39b860395595917fd432245740955a9831a3af95c63b8d1'}.items():
    path = ROOT/'eval_review'/(name+'.py')
    if path.resolve()!=path or name in sys.modules or sha256(path.read_bytes()).hexdigest()!=pin:
        raise ValueError('reader drift: '+name)
sys.path[:0] = [str(ROOT/'eval_review'),str(HERE)]
import review as rv
import trusted as t
from trusted import sc, spec, head, equal, key, need, encode, unpack
import metrics

panel = t.local('opportunity_panel','eval_campaign/reconcile.py',
                '30417a68526ea6ebf4717645355672a835eacdc266d935ec17f1532582b8eca1')
SOURCE = 'reviewed-native-projection'


def check_plan(docs,design):
    d,chain = docs['design.json'],docs['lineage.json']
    need(key(d)==design,'not the frozen design')
    tag0=d['tag']
    first,last = chain[0],chain[-1]
    equal({k:first[k] for k in ('file','pin')},d['parent'],'historical parent')
    need(last['step']-first['step']==d['updates']>0 and last['file']==d['terminal']['file'],
         'wrong endpoints')
    for x,y in zip(chain,chain[1:]):
        gap = y['step']-x['step']
        need(gap in (0,1,2) and (gap or x['model']==y['model']),'lineage gap')
    def arm(ref):
        return dict(role='L',published={k:ref[k] for k in ('file','pin','state','model','step','receipt')})
    def identity(ref):
        return ref['model']+':'+ref['state']
    seeds = list(sc.catalogue())
    for tag,c in [(tag0+'n','L/N'),(tag0+'l','L/L'),(tag0+'f','L/follow')]:
        extra = [identity(first),key(chain)] if c=='L/L' else []
        expected = sc.prereg(tag,c,seeds,2,t.BUILD,t.PROFILE,identity(last),*extra)
        equal(docs['score-'+tag+'.json'],expected,'unplanned measure')
    for j in d['jobs']:
        e = docs[j['run']+'.json']
        group = d['groups'][j['group']-1]
        equal(e['registry'],group['registry'],'opening set')
        equal(e['seeds'],group['seeds'],'opening sequence')
        other = arm(first) if j['contrast']=='L/L' else dict(
            role='N' if j['contrast']=='L/N' else 'F',published=None)
        slots = dict(a=arm(last),b=other) if j['childSlot']=='a' else dict(a=other,b=arm(last))
        equal(e['lanes'],slots,'publication / orientation')
    return {first['step']:first['model'],last['step']:last['model']}


def report_grid(result,index,tag):
    need(result['index']==index and result['status']=='COMPLETE' and result['games']==72
         and result['main']=='L/follow' and set(result['contrasts'])=={tag+k for k in 'nlf'}
         and all(result[k] is False for k in ('training','promotion','finalHoldout')),
         'incomplete or wrong campaign')


def bound_report(detail,plan,items):
    """Relocation is allowed. A path in a submitted report is never opened."""
    old = detail['archives']
    need(detail['manifest']==key(old) and len(items)==len(old)==6,'archive list')
    def basename(x):
        return dict(x,archive=Path(x['archive']).name)
    equal(list(map(basename,old)),list(map(basename,items)),'archive list mismatch')
    r,p = detail['report'],detail['projected']
    need(detail['plan']==r['plan']==p['plan']==key(plan) and r['schema']=='eval-review/1'
         and r['projection']==key(p) and r['code']==t.CODE and r['buildInputs']==t.SOURCE
         and p['schema']=='n8-paired-evidence/1' and p['source']==SOURCE and len(p['games'])==24,
         'projection binding')
    required = dict(source=SOURCE,contrast=plan['comparison'],status='COMPLETE',
                    completeGames=24,plannedGames=24,missing=[],completePairs=12,
                    plannedGroups=6,completeGroups=6,training=False,promotion=False)
    equal({k:r['score'][k] for k in required},required,'incomplete contrast')
    return r,p


def publication(packet,pins,models):
    step = packet['step']
    model = unpack(packet['weights'])
    head.validate(model)
    need(step in pins and model['step']==step and key(model)==packet['model']==pins[step],
         'behavior version')
    name = 'parent' if step==min(pins) else 'terminal'
    equal(models.setdefault(name,model),model,'weight mismatch')


def index_row(slot,i,g,row):
    return dict(slot=slot,ordinal=i,arm=g['arm'],game=g['game'],seed=g['seed'],
                record=g['receipt']['sha'],raw=g['raw'],offset=row['offset'],
                endpoint=row['verdict']['line'],follow=row['follow'],
                deaths=[d['key'] for d in row['deaths']],
                counts={k:row['stats'][k] for k in ('new','draws','resumed','freshIssued','valid')})


def read_run(docs,item,witness,pins,models):
    run = Path(item['archive']).stem
    with Path(item['archive']).open('rb') as src:
        files = t.bundle(src,item['sha256'])
    v,e,engine,r,members = t.source(files,item)
    equal(e,docs[run+'.json'],'unplanned archive')
    records,indices = [],[]
    for label,member in zip(spec.LANES,members):
        games = rv.lane(files,item,(v,e,engine,r),label,member,witness)
        base = 'run/output/'+label+'/'
        events = rv.lines(files[base+'capture/events.jsonl'])
        runtime = rv.lines(files[base+'capture/runtime.jsonl'])
        for i,g in enumerate(games):
            row = r['records'][label][i]
            indices.append(index_row(label,i,g,row))
            packet = None
            if row['arm']=='L':
                packet = unpack(files[base+f'packet{i}.json'])
                publication(packet,pins,models)
            start = row['offset']['events']
            end = next(n+1 for n in range(start,len(events)) if events[n]['kind']=='round_end')
            a = row['offset']['runtime']
            b = next(n+1 for n in range(a,len(runtime)) if runtime[n]['channel']=='positions')
            data = metrics.extract(g,events[start:end],runtime[a:b],row,packet,endpoints=tuple(sorted(pins)))
            data.update(slot=label,run=run,ordinal=i,endpointLine=start+row['verdict']['line'])
            records.append((g,data))
    audit = dict(set=r['collection'],run=run,games=indices,**{k:v for k,v in item.items() if k!='archive'})
    return records,audit


def verify_contrast(docs,items,detail,plan,witness,pins,models,seen):
    report,p = bound_report(detail,plan,items)
    checked,indices = [],[]
    for item in items:
        records,index = read_run(docs,item,witness,pins,models)
        checked.extend(records)
        indices.append(index)
    equal(indices,report['packages'],'receipt index')
    checked.sort(key=lambda pair:(pair[0]['repeat'],plan['seeds'].index(pair[0]['seed']),pair[0]['arm']))
    equal([g for g,_ in checked],p['games'],'actual projection')
    pool = sc.catalogue()
    rows = {}
    for g,_ in checked:
        k = (g['seed'],g['repeat'],g['arm'])
        need(k not in rows and not g['game'].startswith('fixture-'),'duplicate arm or fixture')
        rows[k] = sc.check_game(plan,g,pool)
        for name,val in [('episode',g['game']),('raw',g['raw']),('receipt',g['receipt']['sha'])]:
            need((name,val) not in seen,'reused '+name)
            seen.add((name,val))
    need(set(rows)=={(s,r,a) for s in plan['seeds'] for r in (1,2) for a in 'AB'},'incomplete grid')
    equal([rows[k] for k in sorted(rows)],report['score']['games'],'terminal or counts')
    return [data for _,data in checked]


def analyze(folder,index,archives,report,digest,build,design):
    sc.check_hash(design)
    sc.check_hash(index)
    sc.check_hash(digest)
    docs = panel.load(folder,index)
    pins = check_plan(docs,design)
    result = panel.sealed(report,digest)
    report_grid(result,index,docs['design.json']['tag'])
    items = [panel.entry(j,archives) for j in docs['design.json']['jobs']]
    grouped = panel.joint(docs,items)
    witness = t.resources(build)
    models,seen,sets = {},set(),{}
    for series,items in grouped.items():
        plan = docs['score-'+series+'.json']
        sets[series] = verify_contrast(docs,items,result['contrasts'][series],plan,witness,pins,models,seen)
    need(len(seen)==216 and set(models)=={'parent','terminal'},'missing cohorts')
    contrasts = {}
    for series,games in sets.items():
        for g in games:
            if g['role']=='L':
                metrics.finish_l(g,models)
        arms = {a:metrics.summarize([g for g in games if g['arm']==a]) for a in 'AB'}
        contrasts[series] = dict(comparison=docs['score-'+series+'.json']['comparison'],arms=arms,games=games)
    return dict(schema='paired-opportunity/1',index=index,review=digest,design=design,
                games=72,parentStep=min(pins),terminalStep=max(pins),
                parentModel=pins[min(pins)],terminalModel=pins[max(pins)],contrasts=contrasts,
                scope='observed-opportunities-only',training=False,promotion=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,help='reviewed campaign freeze directory')
    p.add_argument('index',help='reviewed SHA256 of index.json')
    p.add_argument('archives',type=Path,help='directory of the 18 ZIP + manifest pairs')
    p.add_argument('report',type=Path,help='complete eval_campaign/reconcile.py JSON')
    p.add_argument('report_sha',help='externally confirmed SHA256 of the report')
    p.add_argument('--design-pin',required=True,help='independent pre-run commitment to design.json')
    p.add_argument('--build-witness',type=Path,default=t.ARCHIVES/t.SOURCE_ZIP)
    a = p.parse_args()
    out = analyze(a.folder,a.index,a.archives.resolve(),a.report,a.report_sha,a.build_witness,a.design_pin)
    sys.stdout.buffer.write(encode(out))


if __name__=='__main__':
    try:
        main()
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,StopIteration,OSError,
            BadZipFile,OverflowError,ZeroDivisionError) as exc:
        sys.exit('REJECT '+type(exc).__name__+' '+str(exc)[:140])
