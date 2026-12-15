"""Read-only reconciliation of signed paired archives against an external panel index.

Call on one run to check physical evidence without emitting a provisional score.
On a whole panel all three published lists are required, with no cross-use of games.
"""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'eval_review'))
import review
from trusted import sc,spec,need,equal,unpack,key,encode,sha,resources,bundle,source,ARCHIVES,SOURCE_ZIP


def sealed(path,pin=None):
    need(path.is_file() and not path.is_symlink(),'missing or linked '+path.name)
    raw=path.read_bytes()
    need(pin is None or sha(raw)==pin,'digest '+path.name)
    obj=unpack(raw)
    need(encode(obj)==raw,'encoding '+path.name)
    return obj


def load(folder,pin):
    files=sealed(folder/'index.json',pin)
    need(all(Path(n).name==n and n.endswith('.json') for n in files),'panel file')
    docs={n:sealed(folder/n,d) for n,d in files.items()}
    plan=docs['design.json']
    jobs=plan['jobs']
    need(plan['main']=='L/follow' and plan['repeats']==2 and plan['maxGames']==72
         and plan['training'] is False and plan['finalHoldout'] is False,'wrong design')
    need(len(jobs)==len({j['run'] for j in jobs})==18,'run set')
    counts=Counter((j['contrast'],j['group'],j['repeat']) for j in jobs)
    need(counts==Counter((c,g,r) for c in ('L/follow','L/N','L/L') for g in (1,2,3) for r in (1,2)),
         'coverage')
    for j in jobs:
        e=docs[j['run']+'.json']
        s=docs['score-'+j['series']+'.json']
        sc.recheck(s)
        need(j['childSlot']==('a' if j['repeat']==1 else 'b') and e['run']==j['run'] and
             s['comparison']==j['contrast'] and s['series']==j['series'] and
             s['seeds'][2*j['group']-2:2*j['group']]==e['seeds'],'job binding')
        if j['contrast']=='L/L':
            equal(s['lineage'],key(docs['lineage.json']),'series lineage')
    return docs


def entry(job,path):
    tag=job['run']
    item=sealed(path/(tag+'.json'))
    sc.fields(item,'repeat series childSlot archive sha256 receipt request approval')
    for k in ('series','repeat','childSlot'):
        equal(item[k],job[k],'wrong '+k)
    archive=path/(tag+'.zip')
    need(Path(item['archive']).name==archive.name and archive.resolve()==archive and
         archive.is_file(),'archive path')
    for k in ('sha256','receipt','request','approval'):
        sc.check_hash(item[k])
    # Permit moving a verified directory. Never open an arbitrary path in a submitted record.
    return dict(item,archive=str(archive))


def joint(docs,items):
    jobs=docs['design.json']['jobs']
    need(len(items)==len(jobs),'missing runs')
    groups=defaultdict(list)
    for j,item in zip(jobs,items):
        need(Path(item['archive']).name==j['run']+'.zip','run order')
        groups[j['series']].append(item)
    for name in ('archive','sha256','receipt','request','approval'):
        need(len({x[name] for x in items})==len(items),'reused '+name)
    need(len(groups)==3,'contrast count')
    for name,seq in groups.items():
        review.plan_groups(docs['score-'+name+'.json'],seq)
    return groups


def one(job,docs,item,witness):
    """Verify the first pilot using both complete lanes and the original six-group plan."""
    e=docs[job['run']+'.json']
    score_plan=docs['score-'+job['series']+'.json']
    with Path(item['archive']).open('rb') as stream:
        files=bundle(stream,item['sha256'])
    v,payload,engine,r,members=source(files,item)
    equal(payload,e,'wrong input design')
    games=[]
    for label,member in zip(spec.LANES,members):
        games.extend(review.lane(files,item,(v,e,engine,r),label,member,witness))
    need(len(games)==4 and Counter((g['seed'],g['arm']) for g in games)==
         Counter((seed,a) for seed in e['seeds'] for a in 'AB'),'pilot coverage')
    pool=sc.catalogue()
    for g in games:
        sc.check_game(score_plan,g,pool)
    return dict(run=e['run'],status='TECHNICAL_MATCH',games=len(games),receipt=item['receipt'],
                evaluation=key(e),score=None)


def report_archives(items):
    # Validate using absolute local files, then omit the reviewer's temporary folder.
    # The hash still covers the file name, payload, receipt, role, order and approvals.
    return [dict(x,archive=Path(x['archive']).name) for x in items]


def complete(docs,path,witness):
    items=[entry(j,path) for j in docs['design.json']['jobs']]
    groups=joint(docs,items)
    seen=set()
    details={}
    for name,seq in groups.items():
        for row in seq:
            run=Path(row['archive']).stem
            with Path(row['archive']).open('rb') as stream:
                files=bundle(stream,row['sha256'])
            equal(unpack(files['run/pending/eval.json']),docs[run+'.json'],'wrong frozen evaluation')
        plan=docs['score-'+name+'.json']
        projected,report=review.review(plan,seq,witness)
        score=report['score']
        need(score['completeGames']==24 and not score['missing'],'incomplete contrast')
        for g in projected['games']:
            for k,x in [('game',g['game']),('raw',g['raw']),('decision',g['receipt']['sha'])]:
                need((k,x) not in seen,'reused '+k)
                seen.add((k,x))
        listing=report_archives(seq)
        details[name]=dict(archives=listing,manifest=key(listing),plan=key(plan),
                           report=report,projected=projected)
    return dict(status='COMPLETE',main=docs['design.json']['main'],games=len(seen)//3,
                contrasts=details,training=False,finalHoldout=False,promotion=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('index')
    parser.add_argument('archives',type=Path)
    parser.add_argument('--run')
    args=parser.parse_args()
    docs=load(args.folder,args.index)
    witness=ARCHIVES/SOURCE_ZIP
    if args.run:
        job,=[j for j in docs['design.json']['jobs'] if j['run']==args.run]
        result=one(job,docs,entry(job,args.archives),resources(witness))
    else:
        result=complete(docs,args.archives,witness)
    sys.stdout.buffer.write(encode(dict(result,index=args.index)))


if __name__=='__main__':
    main()
