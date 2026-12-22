"""Optional training-map parity check. Never reads a challenge or plays a main map."""
import json

from endgame_audit import require
from league_arena import play, policies
from league_plan import PROBE
from league_score import check
from team_rollout import play as previous


def probe(side):
    models = policies()
    layout = 'deep_raate_fight#0'
    job = dict(layout=layout, seed=PROBE, side=side)
    original,_ = previous((layout,PROBE,side,models['base'],0,'base',0))
    current = play((job,models['base'],models['g78']))
    check(current,job,models['base'],models['g78'])
    require(original['opening']==current['opening'] and original['games']==current['games']
            and original['stats']==current['teams'][side]['stats'], 'baseline drift')
    return dict(current, equivalent=True)


if __name__=='__main__':
    for s in (0,1):
        print(json.dumps(probe(s)),flush=True)
