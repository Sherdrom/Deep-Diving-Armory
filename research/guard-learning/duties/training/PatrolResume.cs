namespace DDA.EnemyAI;

// One explicit assignment per seat. The interrupted receipt stays closed forever.
internal sealed class PatrolResume(string episode, string seat, bool enabled)
{
    internal const int Window = 60, Budget = 360;
    internal int Goal { get; private set; }
    internal int Until { get; private set; }
    internal bool Pending => state=="listening";
    private int interrupted;
    private string state="unassigned";

    internal void Assign(int target)
    {
        if (state!="unassigned" || target<=0) throw new InvalidOperationException();
        Goal=target;
        state="initial";
    }

    internal void Suspend(int frame, bool listen)
    {
        if (state!="initial") return;
        interrupted=frame;
        state=listen ? "listening" : "other_switch";
    }

    internal void Cancel(string reason)
    {
        if (Pending || state=="initial") state=reason;
    }

    // Called only at an actual scoring decision, after all native priority checks.
    internal string Release(int frame, ActionResult? prior, int origin, int suggestion,
                            int[] candidates, bool ownPatrol, bool valid)
    {
        if (!Pending) return state;
        state="spent";
        if (!ownPatrol) return "priority";
        if (prior is not {Seq:1, Outcome:"interrupted", Reason:"policy_change", Issued:int issued}
            || prior.Episode!=episode || prior.Actor!=seat || prior.Target!=Goal
            || prior.End!=interrupted || prior.LastRoom==Goal || prior.Legal?.Contains(Goal)!=true)
            return "receipt";
        if (frame<=interrupted || frame-interrupted>Window || frame-issued>=Budget) return "expired";
        if (!valid || origin<=0 || origin==Goal || !candidates.Contains(Goal)
            || !candidates.Contains(suggestion)) return "invalid";
        if (suggestion==Goal) return "natural";
        if (!enabled) return "control";
        Until=issued+Budget;
        return "resume";
    }
}
