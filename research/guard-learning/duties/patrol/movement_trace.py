"""Private patrol observation and opt-in scheduling. No writes to steering or physics."""
from collections import defaultdict
from pathlib import Path
import shutil

from harness.action_replay import playback
from harness.action_rollout import assemble, read_rows
from patrol import failure_timeline as n8


def instrument(code, patch):
    n8.instrument(code, patch)
    shutil.copyfile(Path(__file__).parents[1]/'training/MovementBridge.cs.in', code/'MovementBridge.cs')
    patch('PatrolBridge', 'foreach (var c in seats.Keys) Observe(c);',
          'foreach (var c in seats.Keys) { Observe(c); FinalMotion(c); }')
    patch('PatrolBridge', 'EndTrace(); seats.Clear();', 'FlushMotion(); EndTrace(); seats.Clear();')
    patch('PatrolBridge', 'ex.Decide(frame,ex.Count+1,from,to,legal,previous);',
          '''Mark(c,"decide",new {seq=ex.Count+1,target=to,previousSeq=previous?.Seq});
        ex.Decide(frame,ex.Count+1,from,to,legal,previous);''')
    patch('PatrolBridge', 'Write("actions",result);',
          '''movement.Add([frame,result.Actor,ex.Active,"close",result.Seq]);
            Write("actions",result);''')
    patch('GuardSystem', '''float deltaTime) =>
            Get(___character)?.Tick(__instance, deltaTime) ?? true;''', '''float deltaTime)
        {
            PatrolBridge.Mark(___character,"objective",__instance.CurrentObjective?.GetType().Name);
            bool allow=Get(___character)?.Tick(__instance, deltaTime) ?? true;
            PatrolBridge.Mark(___character,"allow",allow);
            return allow;
        }
        private static void Postfix(Character ___character,bool __runOriginal) =>
            PatrolBridge.Mark(___character,"original",__runOriginal);''')
    patch('GuardController','if (urgent || !ownPatrol) PatrolBridge.Successor',
          '''PatrolBridge.Mark(guard,"task",new {name=next.ToString(),ownPatrol,urgent,goal=patrolGoal});
        if (urgent || !ownPatrol) PatrolBridge.Successor''')
    for condition, branch in [('Window(Visible,now,deltaTime)', 'window'),
                              ('TryHeat(now,deltaTime)', 'heat'),
                              ('Route(destination,now,deltaTime)', 'route')]:
        patch('GuardController', condition+')'+('\n                ' if branch=='window' else ' ')+'return false;',
              condition+') { PatrolBridge.Mark(guard,"early","'+branch+'"); return false; }')
    patch('GuardController','void NativeSeek()\n            {',
          '''bool patrolRequest=false;
            void NativeSeek()
            {
                PatrolBridge.Mark(guard,"seek",patrolRequest);''')
    patch('GuardController','PatrolBridge.Seek(guard,patrolGoal,NativeSeek);',
          '{ patrolRequest=true; PatrolBridge.Seek(guard,patrolGoal,NativeSeek); }')
    patch('GuardController','else { ai.SteeringManager.SteeringSeek(sim); }',
          'else { ai.SteeringManager.SteeringSeek(sim); } PatrolBridge.Mark(guard,"seekEnd");')
    patch('GuardObstacleFire','ai.SteeringManager.Reset();',
          'ai.SteeringManager.Reset(); PatrolBridge.Mark(actor,"auxReset");')


def scheduled(code, patch):
    """Optional live seam. Only the neutral patrol continuation changes call site."""
    instrument(code, patch)
    patch('ChoiceBridge', 'if (arm!="N") throw', 'arm=ArmMovement(arm); if (arm!="N") throw')
    patch('HunterPatrol', 'private double deadline, nextBroadcast;',
          'private double deadline, nextBroadcast; internal double MovementDeadline => deadline;')
    patch('HunterPatrol', 'if (here != room && destination >= 0) deadline = now + 6;',
          '''if (here != room && destination >= 0)
            { deadline = now + 6; PatrolBridge.Mark(actor,"roomDeadline",deadline); }''')
    patch('HunterPatrol', 'deadline = now+6;',
          'deadline = now+6; PatrolBridge.Mark(actor,"rankDeadline",deadline);')
    patch('GuardController', '{ PatrolBridge.Mark(guard,"early","route"); return false; }',
          '''{
                PatrolBridge.Mark(guard,"early","route");
                if (ownPatrol) PatrolBridge.TryMove(guard,patrolGoal,true,false,
                    ()=>Duty!.Route!.MovementDeadline,static ()=>throw new InvalidOperationException());
                return false;
            }''')
    # Keep Cancel and AutoFaceMovement on the granted path even when the request is skipped.
    # The fixture's seek counter and destination describe actual requests, not opportunities.
    patch('GuardController', '''seeks++;
            seekPlace = GuardPlace.At(targetSub,destination);
            Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(destination, guard.Submarine, targetSub);
            bool patrolRequest=false;
            void NativeSeek()
            {''', '''bool patrolRequest=false;
            void NativeSeek()
            {
                seeks++;
                seekPlace = GuardPlace.At(targetSub,destination);
                Vector2 sim = Submarine.GetRelativeSimPositionFromWorldPosition(destination, guard.Submarine, targetSub);''')
    patch('GuardController', '{ patrolRequest=true; PatrolBridge.Seek(guard,patrolGoal,NativeSeek); }',
          '''{
                patrolRequest=true;
                PatrolBridge.Mark(guard,"prepared",seeks);
                if (!PatrolBridge.TryMove(guard,patrolGoal,false,true,()=>Duty!.Route!.MovementDeadline,NativeSeek))
                    PatrolBridge.Seek(guard,patrolGoal,NativeSeek);
            }''')


def dispatch_evidence(events):
    """Post-frame audit only. Never use an input or a downstream write to grant a slot."""
    permits = [(i, seq, data) for i, (seq, k, data) in enumerate(events) if k == 'permit']
    receipts = [(i, seq, data) for i, (seq, k, data) in enumerate(events) if k == 'dispatch']
    seeks = [(i, seq) for i, (seq, k, patrol) in enumerate(events) if k == 'seek' and patrol]
    if not permits and not receipts and not seeks:
        return None
    if len(permits) != 1 or len(receipts) != 1:
        raise ValueError("Unpaired patrol gate")
    (start, seq, permit), = permits
    (end, current, result), = receipts
    pause = permit.get('pause', False)
    sent = permit['reference'] and not pause
    if (not seq or seq != current or start >= end or permit['reference'] == permit['occupied']
            or pause != (result.get('step') == 'Paused')
            or pause and (not permit['reference'] or not permit.get('opportunity') or
                          any(k in ('seek','seekEnd','steer') for _,k,_ in events))
            or permit['before'] != result['after'] or result['calls'] != int(sent)
            or len(seeks) != int(sent) or any(not start < i < end or s != seq for i, s in seeks)):
        raise ValueError("Patrol dispatch differs from the reference")
    if pause:
        return 'paused'
    if not sent:
        return 'withheld'
    frame = arbitration(events)
    if not frame['chain'] or frame['owner'] != 'patrol':
        return 'unobserved'
    return 'nonzero' if any(frame['input']) else 'zero'


def arbitration(events):
    """Reduce one seat's ordered (active_seq, kind, payload) events, never issuing a command.

    'owner' names an observed request source, not the final physics writer. An
    explicit steering reset by a second source can erase a nonzero request.
    """
    per = defaultdict(list)
    for i, (_, kind, payload) in enumerate(events):
        per[kind].append((i, payload))

    def one(name):
        return per[name][0][1] if len(per[name]) == 1 else None

    def ordered(*names):
        return (all(len(per[n]) == 1 for n in names) and
                all(per[a][0][0] < per[b][0][0] for a, b in zip(names, names[1:])))

    task, branch, world = one('task'), one('early'), one('world')
    handoff = one('allow') is True and one('original') is True
    held = one('allow') is False and one('original') is False
    path = ordered('ai', 'objective', 'task', 'allow', 'original', 'apply', 'applied', 'aiEnd', 'world')
    chain = path and not per['skipped'] and not per['lost'] and (held or handoff)
    if chain:
        value = one('ai')
        wrote = limited = False
        for i, w in per['input']:
            if w['before'] != value:
                chain = False
            value = w['after']
            if per['apply'][0][0] < i < per['applied'][0][0]:
                wrote = True
            elif per['applied'][0][0] < i < per['aiEnd'][0][0] and 'HumanAIController' in w['site']:
                limited = True
            else:
                chain = False
        chain = chain and wrote and limited and value == one('aiEnd') == world['input']

    sources = []
    overwritten = False
    for i, call in per['steer']:
        if (ordered('seek', 'seekEnd') and per['seek'][0][0] < i < per['seekEnd'][0][0]):
            source = 'patrol' if one('seek') else 'other'
        elif (branch and ordered('auxReset', 'early') and i < per['auxReset'][0][0]
              and call['op'] == 'Reset' and 'GuardObstacleFire' in call['site']):
            source = branch
        elif handoff and per['allow'][0][0] < i < per['original'][0][0]:
            source = 'native'
        elif ordered('task', 'allow') and per['task'][0][0] < i < per['allow'][0][0]:
            source = 'other' if 'GuardController' in call['site'] else 'unknown'
        else:
            source = 'unknown'
        if (sources and source != sources[-1] and 'unknown' not in (source, sources[-1])
                and call['op'] == 'Reset' and any(call['before']) and not any(call['after'])):
            overwritten = True
        sources.append(source)

    # A direct call-site marker also covers a Reset inlined by the runtime.
    if branch and held and ordered('task','auxReset','early','allow'):
        if branch not in sources:
            sources.append(branch)
    if ordered('task','seek','seekEnd','allow') and held:
        source = 'patrol' if one('seek') else 'other'
        if source not in sources:
            sources.append(source)
    owner = sources[0] if chain and len(set(sources)) == 1 else 'unknown'
    return dict(owner=owner, sources=sources, branch=branch, handoff=handoff, chain=chain,
                overwritten=overwritten, task=task, input=world['input'] if world else None,
                position=world['position'] if world else None)


def trace(directory):
    """Join to actual action receipts, keeping all world frames and both seats."""
    episodes = assemble(read_rows(directory/'episodes.jsonl'), read_rows(directory/'actions.jsonl'))
    streams = list(read_rows(directory/'motion.jsonl'))
    if len(episodes) != len(streams):
        raise ValueError("Missing movement stream")
    for ep, stream in zip(episodes, streams):
        if ep.episode != stream['episode']:
            raise ValueError("Mismatched episode")
        by_seat = {who: defaultdict(list) for who in ep.actors}
        previous = 0
        for frame, who, seq, kind, data in stream['movement']:
            if not 1 <= frame <= ep.end or frame < previous:
                raise ValueError("Invalid world clock")
            by_seat[who][frame].append((seq, kind, data))
            previous = frame
        yield ep, playback(ep), by_seat
