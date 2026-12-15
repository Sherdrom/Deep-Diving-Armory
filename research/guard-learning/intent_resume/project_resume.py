"""Opt-in addition to the private single-reassignment host. No live configuration is modified."""
from pathlib import Path
from types import FunctionType
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/'intent_stability'))
import policy

KEY = 'dda.patrol.intent.resume/1'
SCHEMA = 'patrol-intent-resume/1'
sha = policy.sha


def project(original):
    sources = policy.project(original)
    once = policy.adapter()['once']
    def change(name, old, new):
        sources[name] = once(sources[name], old, new)

    change('ActionExecutor', '    private bool closed, pauseUsed;', '''    private bool closed, pauseUsed;
    private int lastOpen = -1;
    internal bool CanSuspend(int at, int current) =>
        Active != 0 && issued.HasValue && issued.Value < at && legal != null &&
        current == origin && lastRoom == origin && current != Target && changes == 0 &&
        lastOpen == at && unreachable == 0;''')
    change('ActionExecutor', 'lastSample = lastHold = -1;', 'lastSample = lastHold = lastOpen = -1;')
    change('ActionExecutor', 'if (pathOpen==true) open++;', 'if (pathOpen==true) { open++; lastOpen=at; }')
    change('ChoiceBridge', '        if (c!=recipient) return;', '''        ListenTick(c,old,hasContact,emergency);
        if (c!=recipient) return;''')
    change('ChoiceBridge','        if (seats.TryGetValue(c,out var ex) && ex.Active!=0)',
           '''        ListenSwitch(c,next,safety);
        if (seats.TryGetValue(c,out var ex) && ex.Active!=0)''')
    change('PatrolBridge', '        ex.Interrupt(frame,ex.Active,reason);',
           '''        if (reason != "policy_change") LiveIntent.Forget(c);
        ex.Interrupt(frame,ex.Active,reason);''')
    change('IntentGate', '    private sealed class IntentRound',
           '\n'.join(('    '+line if line else '') for line in (HERE/'Pause.cs').read_text().splitlines())+
           '\n\n    private sealed partial class IntentRound')
    for a,b in [(policy.SLOT,KEY), (policy.SCHEMA,SCHEMA),
                ('("open" or "guarded")','("single" or "resume")'),
                ('r.Suggested && mode == "guarded" && r.Prior','r.Suggested && r.Prior'),
                ('internal Rank? Last;', 'internal Rank? Last;\n            internal Pause? Pending;'),
                ('internal int? Old;', 'internal int? Old, PauseAt;\n            internal bool Restored;'),
                ('if (!p.Dead && (c.IsDead', '''if (p.Pending is { } x &&
                (c.Removed || c.IsDead || c.IsIncapacitated || c.CurrentHull?.ID != x.Origin ||
                 frame-x.Stop>60 || Ended113(c))) p.Pending = null;
            if (!p.Dead && (c.IsDead'''),
                ('suggested=r.Suggested,', 'pauseAt=r.PauseAt, restored=r.Restored, suggested=r.Suggested,')]:
        change('IntentGate',a,b)
    change('HunterPatrol', '        if (destination >= 0 && (destination != room || survey',
           '''        int keep = PatrolBridge.AfterListen(actor,destination < 0,map!.Rooms,room,
            map.Distance,map.Links,now < deadline);
        if (keep >= 0) destination = keep;
        if (destination >= 0 && (destination != room || survey''')
    return sources


if __name__ == '__main__':
    build = FunctionType(policy.build.__code__, dict(vars(policy), project=project))
    build(*map(Path,sys.argv[1:]))
