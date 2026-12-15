"""Opt-in projection over the verified resume sources. The installed mod is never patched."""
from pathlib import Path
from types import FunctionType
import hashlib
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/'intent_resume'))
import project_resume as parent

POINT_SHA = "70de7da2d539fdbcc36a3c219bcb51de5e437bcfefec2bceb16e90f756b87a53"


def project(original):
    src = parent.project(original)
    once = parent.policy.adapter()['once']

    def edit(name, before, after):
        src[name] = once(src[name], before, after)

    edit('IntentGate', 'internal Rank? Last;', 'internal Rank? Last;\n            internal Lease? Aim;')
    edit('IntentGate', 'memory = new IntentMemory(model,game);',
         'memory = new IntentMemory(model,game);\n            (spatial,report,steer) = ReadPoint();')
    edit('IntentGate', 'if (!p.Dead && (c.IsDead', 'PointProgress(c);\n            if (!p.Dead && (c.IsDead')
    edit('IntentGate', 'if (ranked) { p.Last', 'if (ranked && goal==null) DropPoint(c,"empty");\n'
         '            if (ranked) { p.Last')
    edit('IntentGate', 'memory.Close();', 'foreach (var p in people) p.Aim=null;\n            memory.Close();')
    src['IntentGate'] += '\n' + (HERE/'PointHead.cs').read_text() + '\n' + (HERE/'PointNavigation.cs').read_text()

    edit('HunterPatrol', 'destination >= 0 ? map!.Goals[destination].WorldPosition : null',
         'destination >= 0 ? PatrolBridge.PositionFor(actor,map!.Rooms[destination],map.Goals[destination]) : null')
    edit('HunterPatrol', 'map!.Goals[destination].WorldPosition - actor.WorldPosition',
         'PatrolBridge.PositionFor(actor,map!.Rooms[destination],map.Goals[destination]) - actor.WorldPosition')
    edit('HunterPatrol', 'destination != room || survey && !AtWaypoint()',
         'destination != room || PatrolBridge.FinishInside(actor,map!.Rooms[destination]) || survey && !AtWaypoint()')
    edit('HunterPatrol', '        deadline = now+6;\n        return destination',
         '        if (destination>=0) PatrolBridge.NewPoint(actor,map.Rooms[destination],map.Goals[destination]);\n'
         '        deadline = now+6;\n        return destination')

    edit('PatrolBridge', '        if (reason != "policy_change") LiveIntent.Forget(c);',
         '        LiveIntent.DropPoint(c,"yield");\n        if (reason != "policy_change") LiveIntent.Forget(c);')
    edit('PatrolBridge', '        Mirror("seek_enter",',
         '        if (ex.Active==0 && LiveIntent.FinalSeek(c,goal,native)) return;\n        Mirror("seek_enter",')
    edit('RuntimeTap', '        LiveIntent.Dispatched(c,id,goal,sent);',
         '        LiveIntent.Dispatched(c,id,goal,sent);\n        if (sent) LiveIntent.PointSent(c,id,goal);')
    return src


def model_bytes():
    # The frozen checkpoint is reconstructible. No labels, optimizer or game logs reach the game.
    data = (HERE/'model.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != POINT_SHA:
        raise ValueError("spatial weights")
    return data


if __name__ == '__main__':
    os.umask(0o077)
    policy = parent.policy
    build = FunctionType(policy.build.__code__, dict(vars(policy), project=project))
    build(*map(Path, sys.argv[1:]))
