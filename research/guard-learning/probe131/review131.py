"""After a separately approved attempt, read only the retained prefix and compare all completed receipts."""
from pathlib import Path
import sys
d=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(d/'source'))
from evidence import *
from journal import guard
import spec122


def verify(root,external_file,expected):
    sys.addaudithook(guard)
    q=sealed(d)
    spent=read(root/'spent.json')
    need(spent['request']==key(q) and pin(external_file)==spent['approval']==expected,'consumption')
    spec122.REVIEWED=authority(q,read(external_file),expected)
    p=root/'output'
    complete=(p/'terminal.json').is_file()
    end=read(p/('terminal.json' if complete else 'abort.json'))
    need(not end['authorized'] and not end['updates'],'training')
    guard_state=macos_pressure.PressureGuard()
    results=[]
    cmp=[]
    history=[]
    seen=set()
    finished=spent['at']
    for k in LABELS:
        case=p/k
        if not case.is_dir():break
        i=len(history)
        need(pin(case/'freeze.json')==q['tuples'][i][4] and read(case/'claim.json')==
             dict(request=key(q),freeze=q['tuples'][i][4],index=i,prior=list(history)),'sequence')
        spec122.check(case,False,prelaunch=True)
        if not (case/'result.json').exists():
            need(not complete and end['status']=='STOP','missing receipt')
            results.append(dict(name=k,status='incomplete',prefix=read(case/'stopped-prefix.json')
                if (case/'stopped-prefix.json').exists() else None,first=read(case/'first.json')
                if (case/'first.json').exists() else None,finish=read(case/'finish.json') if (case/'finish.json').exists() else None))
            break
        v=outcome(case,read(d/'build.json'),False,guard_state)
        need(pin(case/'result.json')==key(v) and v['pid'] not in seen and read(case/'observed.json')['began']>=finished,'integrity')
        seen.add(v['pid'])
        finished=read(case/'finish.json')['at']
        history.append(key(v))
        results.append(dict(name=k,status=v['status'],wall=v['wall'],stages=v['stages'],paths=v['paths']))
        if v['status']!='PASS':break
        cmp.append(v)
    need({s.name for s in p.iterdir() if s.is_dir()}=={x['name'] for x in results} and
         end['status']==('PASS' if complete and len(cmp)==3 else 'STOP') and
         end['compare']==(len(cmp)==3) and history==end['receipts' if complete else 'completed'],'stop boundary')
    comparison=None
    if len(cmp)==3:
        def group(items):
            return dict(seconds=sum(x['wall'] for x in items),
                        frames=sum(r['frames'] for x in items for r in x['stages']))
        comparison=dict(cold=group(cmp[:2]),warm=group(cmp[2:]),engineRandomnessLocked=False)
    return dict(status=end['status'],attempts=results,comparison=comparison,trainable=False,updates=0)


if __name__=='__main__':
    need(len(sys.argv)==4,'output root, external approval file and independent SHA-256 required')
    sys.stdout.buffer.write(encode(verify(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])))
