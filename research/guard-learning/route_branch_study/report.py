"""Rebuild this pilot from the two independent ZIPs and the spent update. No optimizer."""
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from decisions import DESIGN, LIB, P, D, encode, key, need, read, same
import execution
import window

FIT = 'route-branch-fit-fit7031edaa183b.zip'
CHECK = 'route-branch-check-chk526a6b8c1baf.zip'
GRANT = '8091ae51ba234b6bd845507640fd392d3c6f0830be20aaf90e84369bc8098d72'
RAW_PINS = '5544ea91b800835c65cb8694fb52688937813c85e127b56998dad07f6f90a591'
CHECK_REPORT = 'cfad176fb4310ce3623424c2d34634e9c0fba965b650892f587e48e97e23c0b3'


def summarize(rows):
    tickets = [t for r in rows for t in r['decisions'] if t['k']>1]
    changes = {}
    for contrast in ('R-parent','C-parent','R-C'):
        delta = [t['metrics']['differences'][contrast] for t in tickets]
        changes[contrast] = dict(greedy=sum(d['greedy'] for d in delta),
                                 sampled=sum(d['draw'] for d in delta),
                                 meanTV=math.fsum(d['tv'] for d in delta)/len(delta) if delta else None)
    tied = {name:sum(t['metrics'][name] for t in tickets)
            for name in ('ties','separatedFeatures','separatedScores')}
    need(0<=tied['separatedScores']<=tied['separatedFeatures']<=tied['ties'],'tied pair accounting')
    errors = {name:max((t['metrics']['errors'][name] for t in tickets),default=None)
              for name in ('scores','probabilities')}
    actual = [t for r in rows for t in r['decisions']
              if t['k']>1 and t['metrics']['differences'][r['role']+'-parent']['draw']]
    return dict(**{k:sum(r[k] for r in rows) for k in
                   ('multi','candidates','new','issued','received','closures','cached')},
                onPolicyVsParent=len(actual),issuedChanges=sum(t['issued'] is not None for t in actual),
                comparisons=changes,**tied,maxErrors=errors)


def reviewed(root):
    rec,branches,original = execution.load(LIB/FIT,root/'snapshot',GRANT)
    same(read(root/'execution.json',key(rec)),rec,'native handoff')
    anchors = read(root/'check-pins.json',RAW_PINS)
    _,_,record = window.review(LIB/CHECK,'check',anchors,rec,branches)
    same(read(root/'check-audit.json',CHECK_REPORT),record,'raw check')
    a = read(root/'snapshot'/'audit.json',rec['fit']['audit'])
    b = record['rounds']
    need(len(set(r['game'] for r in a['rounds']+b))==8,'reused episode')
    cases = []
    for mode, data in [('fit',a['rounds']),('check',b)]:
        for r in data:
            row = {k:v for k,v in r.items() if k not in ('decisions','side','joined','reconstructed','graph')}
            row.update(mode=mode)
            cases.append(row)
    roles = {k:summarize([r for r in b if r['role']==k]) for k in ['R','C']}
    return dict(schema='route-branch-pilot-result/1',parent=P,design=DESIGN,updateReceipt=original,
                nativeReceipt=key(rec),fit=rec['fit'],check=dict(anchors,audit=CHECK_REPORT),
                windows=cases,roles=roles,pooledInputs=summarize(b),
                researchUpdatesPerArm=1,formalUpdates=0,readbackUpdates=0,holdout=False,
                deployed=False,winRateInference=False)


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('report.py UNPACKED_EVIDENCE')
    sys.stdout.buffer.write(encode(reviewed(Path(sys.argv[1]).resolve())))
