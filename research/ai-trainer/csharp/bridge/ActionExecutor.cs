namespace DDA.EnemyAI;

internal enum MovementPermit { Unknown, Occupied, Granted }
internal enum MovementStep { Unknown, Rejected, Waiting, Suspended, Sent, ReleasedFirst, Resumed, Paused }

// One owner per (episode, seat). Frame numbers come from the world, never from AI tick counts.
internal sealed record ActionResult(string Episode, string Actor, int Seq, int? PreviousSeq, int Start, int? Issued, int End,
    int Origin, int Target, int[]? Legal, string Outcome, string Reason, int Requests, int Samples,
    int RoomChanges, int OpenPath, int Unreachable, int LastRoom);

internal sealed class ActionExecutor(string episode, string actor)
{
    private readonly Queue<ActionResult> results = new();
    private int frame, lastRequest = -1, lastSample = -1, lastHold = -1, start, origin, lastRoom;
    private int requests, samples, changes, open, unreachable;
    private int? issued, previousSeq;
    private int[]? legal;
    private bool closed, pauseUsed;
    private int lastOpen = -1;
    internal bool CanSuspend(int at, int current) =>
        Active != 0 && issued.HasValue && issued.Value < at && legal != null &&
        current == origin && lastRoom == origin && current != Target && changes == 0 &&
        lastOpen == at && unreachable == 0;
    internal int Count { get; private set; }
    internal int Target { get; private set; }
    internal int Active => Target == 0 ? 0 : Count;
    internal bool Ready => !closed && Active == 0;
    internal ActionResult? Feedback => results.TryPeek(out var r) ? r : null;
    internal ActionResult? Latest { get; private set; }
    // This snapshot survives draining. A choice cannot see the closure it is about to cause.
    internal ActionResult? BeforeDecision => Ready && Latest is { Outcome: not "censored" } ? Latest : null;

    // Acknowledge only after the consumer has persisted the result. Failed writes remain readable.
    internal void Acknowledge(int seq)
    {
        if (Feedback?.Seq != seq) throw new InvalidOperationException("Out-of-order receipt");
        results.Dequeue();
    }

    private void Advance(int at)
    {
        if (at < frame) throw new InvalidOperationException("World frame regressed");
        frame = at;
    }

    // The planner owns decision ids. Re-delivery cannot revive a retired action. A retry needs a new id.
    internal int Decide(int at, int seq, int from, int to, int[]? candidates, ActionResult? previous = null)
    {
        if (closed || seq <= Count) return seq == Active && to == Target ? Active : 0;
        if (seq != Count+1 || from<=0 || to<=0 || from==to ||
            previous!=null && (!ReferenceEquals(previous,BeforeDecision) || previous.Seq!=seq-1) ||
            candidates != null && (!candidates.Contains(to) || candidates.Any(x => x<=0 || x==from)
                                || candidates.Distinct().Count()!=candidates.Length))
            throw new ArgumentException("Invalid patrol decision");
        Advance(at);
        if (Active != 0) Finish("interrupted",Target==to ? "retry" : "reassigned");
        previousSeq = previous?.Seq;
        start = frame;
        origin = lastRoom = from;
        Target = to;
        legal = candidates?.ToArray();
        issued = null;
        requests = samples = changes = open = unreachable = 0;
        lastSample = lastHold = lastOpen = -1;
        return Count = seq;
    }

    private bool CurrentSlot(int at, int seq, int to) =>
        seq != 0 && seq == Active && to == Target && at >= frame && at > lastRequest && at != lastHold;

    // One optional skip per seat/episode, only at the first continuation of an issued request.
    internal bool CanPause(int at, int seq, int to, MovementPermit permit) =>
        permit == MovementPermit.Granted && requests == 1 && !pauseUsed && CurrentSlot(at,seq,to);

    // Call after the existing priority/expiry checks. A hold is not a task outcome.
    // Unknown leaves ownership with the caller. Nothing is queued across frames.
    internal MovementStep Schedule(int at, int seq, int to, MovementPermit permit, System.Action seek,
        bool pauseOnce = false)
    {
        if (!CurrentSlot(at,seq,to)) return MovementStep.Rejected;
        Advance(at);
        if (permit == MovementPermit.Occupied)
        {
            lastHold = at;
            return issued.HasValue ? MovementStep.Suspended : MovementStep.Waiting;
        }
        if (permit != MovementPermit.Granted) return MovementStep.Unknown;
        if (pauseOnce && CanPause(at,seq,to,permit))
        {
            pauseUsed = true;
            lastHold = at;
            return MovementStep.Paused;
        }
        var step = lastHold < 0 ? MovementStep.Sent :
            issued.HasValue ? MovementStep.Resumed : MovementStep.ReleasedFirst;
        return Dispatch(at, seq, to, seek) ? step : MovementStep.Rejected;
    }

    // Call the original steering code once per frame. A thrown call is not an acknowledgement.
    internal bool Dispatch(int at, int seq, int to, System.Action seek)
    {
        if (seq==0 || seq!=Active || to!=Target || at<=lastRequest || at==lastHold) return false;
        Advance(at);
        lastRequest = frame;
        seek();
        if (seq != Active) throw new InvalidOperationException("Action changed during steering");
        lastHold = -1;
        issued ??= frame;
        requests++;
        return true;
    }

    internal void Observe(int at, int seq, int room, bool? pathOpen)
    {
        if (seq==0 || seq!=Active) return;
        Advance(at);
        if (room<=0) return;
        if (lastRoom!=room) { lastRoom=room; changes++; }
        if (issued.HasValue && lastSample!=frame)
        {
            lastSample=frame;
            samples++;
            if (pathOpen==true) { open++; lastOpen=at; }
            if (pathOpen==false) unreachable++;
        }
        if (room==Target)
        {
            if (issued.HasValue) Finish("completed","entered");
            else Finish("interrupted","entered_unissued");
        }
    }

    internal void Interrupt(int at, int seq, string reason)
    {
        if (seq==0 || seq!=Active) return;
        if (string.IsNullOrWhiteSpace(reason)) throw new ArgumentException(nameof(reason));
        Advance(at);
        Finish("interrupted",reason);
    }

    // Only an explicit expiry of this native plan is failure. No clock heuristic or path sample.
    internal void Expire(int at, int seq, int to)
    {
        if (seq==0 || seq!=Active || to!=Target) return;
        Advance(at);
        if (issued.HasValue) Finish("failed","native_deadline");
        else Finish("interrupted","expired_unissued");
    }

    internal void Close(int at, bool lost = false)
    {
        if (closed) return;
        Advance(at);
        closed = true;
        if (Active!=0) Finish("censored", lost ? "record_lost" : "episode_end");
    }

    private void Finish(string outcome, string reason)
    {
        Latest = new(episode,actor,Count,previousSeq,start,issued,frame,origin,Target,legal,
            outcome,reason,requests,samples,changes,open,unreachable,lastRoom);
        results.Enqueue(Latest);
        Target = 0;
    }
}
