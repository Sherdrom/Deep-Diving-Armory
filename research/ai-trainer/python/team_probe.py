"""Post-lock training-map diagnostics. These rows cannot select a candidate."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

from combat_main import read, write, sha256_file
from endgame_audit import require
from endgame_train import counts
from team_plan import HEADS
from team_report import locked
import team_rollout as tr


class FollowProbe(tr.TeamArena):
    """Account for every original follow token without changing any arena inputs."""
    def prepare(self,*args):
        super().prepare(*args)
        self.causes = Counter()
        self.changed_causes = Counter()

    def end_follow(self,reason,mask,changed):
        self.causes[reason] += int(mask.sum())
        self.changed_causes[reason] += int((mask & changed).sum())

    def _store_g2(self,side,acts,k):
        if side != self.learner:
            return super()._store_g2(side,acts,k)
        prev,altered = self.follow.copy(),self.altered.copy()
        super()._store_g2(side,acts,k)
        replaced = (self.follow<0)
        replaced[self.slot_rows] = True
        replaced &= prev>=0
        same = replaced & (prev==self.pending[0])
        self.end_follow('sameRoomRepick',same,altered)
        self.end_follow('otherRoomOrWait',replaced & ~same,altered)

    def _commit(self,side,actions,now,issued,deadline,last_gap):
        if side!=self.learner:
            return super()._commit(side,actions,now,issued,deadline,last_gap)
        tracked = self.follow>=0
        super()._commit(side,actions,now,issued,deadline,last_gap)
        lost = tracked & (self.follow<0)
        for reason,cases in [('inactive',~self.alive[side].ravel() | ~self.live.repeat(5)),
                             ('contact',self.in_contact[side].ravel()),('order',self.until[side].ravel()>now)]:
            self.end_follow(reason,lost & cases,self.altered)
            lost &= ~cases
        self.end_follow('goalReset',lost,self.altered)

    def arrived(self,before):
        tracked = self.follow>=0
        super().arrived(before)
        self.end_follow('arrived',tracked & (self.follow<0),self.altered)
        if not self.live.any():
            self.end_follow('unfinished',self.follow>=0,self.altered)
            for group,total,arr in [(self.causes,'space','reachedPoints'),
                                    (self.changed_causes,'changedSpace','changedReached')]:
                require(sum(group.values())==self.used[total] and group['arrived']==self.used[arr],
                        'unaccounted point choice')
            self.used.update({'follow_'+k:v for k,v in self.causes.items()})
            self.used.update({'altered_'+k:v for k,v in self.changed_causes.items()})


def probe(job):
    with patch.object(tr,'TeamArena',FollowProbe):
        row,_ = tr.play(job)
    return row


def analyze(out,rows):
    cfg,_,_ = locked(out)
    step = read(out/'selection.json')['selected']
    dev = read(out/f'dev-{step:02d}.json')
    old = read(out/'dev-00.json')
    labels = ['combined',*HEADS]
    result = {}
    for name in labels:
        subset = [r for r in rows if r['mode']==name]
        base = [r for r in old if r['layout'] in cfg['ablateLayouts'] and
                (name!='command' or not r['side'])]
        require(len(subset)==len(base),'ablation samples')
        n = 0
        for r,b in zip(subset,base):
            require(all(r[k]==b[k] for k in ['layout','side','seed','opening']),'ablation opening')
            n += sum(x['outcome']!=y['outcome'] for x,y in zip(r['games'],b['games'],strict=True))
            if name=='combined':
                original = next(v for v in dev if v['seed']==r['seed'] and v['side']==r['side'])
                require(r['games']==original['games'] and r['stats']==original['stats']
                        and all(r['used'][k]==v for k,v in original['used'].items()),'probe drift')
        totals = sum((Counter(r['used']) for r in subset),Counter())
        result[name] = dict(baseline=counts(base),candidate=counts(subset),differentOutcomes=n,used=totals,
                            baseUsed=sum((Counter(r['used'])for r in base),Counter()))
    return result


def run(out):
    cfg,_,candidate = locked(out)
    base = tr.initial()
    jobs = []
    for name in ('combined',*HEADS):
        model = candidate if name=='combined' else {**base,name:candidate[name]}
        jobs += [(m,seed,s,model,0,name,-1) for m,seed,s in cfg['development']
                 if m in cfg['ablateLayouts'] and (name!='command' or not s)]
    path = out/'probe.jsonl'
    with path.open('x') as stream, ProcessPoolExecutor(6) as pool:
        import json
        rows = []
        for row in pool.map(probe,jobs):
            print(json.dumps(row,allow_nan=False),file=stream,flush=True)
            rows.append(row)
    write(out/'probe.json',analyze(out,rows))


if __name__=='__main__':
    run(Path(sys.argv[1]))
