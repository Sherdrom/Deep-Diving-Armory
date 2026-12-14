"""Pin read-only judges and a comparison table. Never copy either into the simulation tree."""
from stage import ARCHIVE, REF, RECEIPT, root, put, need, sha, ZipFile, hashlib, json, Path

def extract(t):
    dest=t/'evidence'
    need(sha(ARCHIVE)==REF,'reference')
    folders=('harness/action_rollout harness/action_replay harness/experience harness/route_events harness/decision_link '
             'harness/runtime_link harness/n8_intake harness/room_proxy patrol/route_capture patrol/route_study '
             'patrol/link_study patrol/route_review tests/__init__ tests/test_decision_link patrol/link_review').split()
    with ZipFile(ARCHIVE) as z:
        need(hashlib.sha256(z.read('receipt.json')).hexdigest()==RECEIPT,'receipt')
        for name in folders:
            k='research/guard-learning/duties/'+name+'.py'
            target=dest/'pinned'/k
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_bytes(z.read(k))
        stats=[]
        for f in sorted(n for n in z.namelist() if n.endswith('/dispatch.json')):
            p=f.rsplit('/',1)[0]+'/'
            def lines(name):return list(map(json.loads,z.read(p+name+'.jsonl').splitlines()))
            def read(name):return json.loads(z.read(p+name+'.json'))
            job=read('dispatch')['job']
            audit=read('audit')
            polls=lines('polls')
            ids=read('registration')['hunters']+[read('registration')['entrant']]
            stats.append(dict(seed=job['seed'],job=job,roles=read('roles'),initial=lines('starts')[0]['initial'],
                counts=audit['counts'],at90=audit['at90'],samples=len(polls),seconds=polls[-1]['seconds'],
                path=sum(a['openPath'] for a in lines('actions')),
                rooms=[sorted(set(row['states'][str(i)]['hull'] for row in polls)) for i in ids],
                last=[polls[-1]['states'][str(i)] for i in ids]))
        need([s['counts']['valid'] for s in stats]==[6,20],'107 contract')
        put(dest/'reference.json',stats)

if __name__=='__main__': extract(root())
