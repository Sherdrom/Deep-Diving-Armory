namespace DDA.EnemyAI;

// The two threshold units share only the reporter's proximity and the radio acknowledgement.
internal sealed record HandoffPolicy(int HB, int HSelf, int HReporter, int EB, int ESelf, int EAck)
{
    internal bool Accept(bool near, bool reporterNear) => HB + (near ? HSelf : 0) + (reporterNear ? HReporter : 0) > 0;
    internal bool Inspect(bool near, bool acknowledged) => EB + (near ? ESelf : 0) + (acknowledged ? EAck : 0) > 0;
    internal static HandoffPolicy? Parse(string setting)
    {
        if (!setting.StartsWith("relay:", StringComparison.Ordinal)) return null;
        var parts = setting[6..].Split(',');
        if (parts.Length != 6) return null;
        var w = new int[6];
        for (int i = 0; i < w.Length; i++)
            if (!int.TryParse(parts[i], out w[i]) || w[i] is < -2 or > 2) return null;
        return new(w[0], w[1], w[2], w[3], w[4], w[5]);
    }
}

internal sealed class GuardHandoff(Character actor, bool hunter, HandoffPolicy policy)
{
    private Hull? subject;
    private Vector2 waypoint;
    private double until;
    private bool inspect;
    private Character? reporter;
    private GuardHandoff? sourceDuty;
    private int serial, sourceSerial;
    private int offers, receipts, confirmations, inspected, returned;
    private int nearBit = -1, otherBit = -1, decision = -1;
    private static double Now => GameMain.GameSession.RoundDuration;
    internal bool Available => subject == null || Now >= until;
    internal bool CanOffer => !hunter && Available;
    internal bool Inspecting => !Available && inspect;
    internal Vector2 Destination => waypoint;
    private bool Near(Hull room) => actor.CurrentHull is { } at &&
        Vector2.DistanceSquared(at.WorldPosition, room.WorldPosition) <= 600 * 600;

    private void Start(Hull room, bool check)
    {
        subject = room;
        until = Now + 12;
        inspect = check;
        decision = check ? 1 : 0;
        if (check) waypoint = CheckPoint(room)?.WorldPosition ?? room.WorldPosition;
    }

    internal static WayPoint? CheckPoint(Hull room)
    {
        WayPoint? best = null;
        bool bestFlat = false;
        float closest = float.MaxValue;
        foreach (var point in HunterPatrol.FloorCandidates(room))
        {
            if (point.Removed || point.IsDisabled || point.CurrentHull != room || point.SpawnType != SpawnType.Path) continue;
            bool flat = point.Ladders == null && point.Stairs == null && point.ConnectedGap == null;
            float distance = Vector2.DistanceSquared(point.WorldPosition, room.WorldPosition);
            if (bestFlat && !flat || flat == bestFlat && distance >= closest) continue;
            best = point;
            bestFlat = flat;
            closest = distance;
        }
        return best;
    }

    internal void Offer(GuardPlace area)
    {
        if (!CanOffer || actor.CurrentHull is not { } here || area.Sub != here.Submarine) return;
        Hull? room = Hull.FindHull(area.World, here);
        if (room == null || room.Submarine != here.Submarine) return;
        bool near = Near(room);
        offers++;
        bool ack = GuardSystem.OfferHandoff(actor, this, room, near, ++serial);
        if (ack) confirmations++;
        nearBit = near ? 1 : 0;
        otherBit = ack ? 1 : 0;
        Start(room, policy.Inspect(near, ack));
    }

    internal bool Receive(Character from, GuardHandoff origin, Hull room, bool reporterNear, int number)
    {
        if (!hunter || !Available || actor.CurrentHull?.Submarine != room.Submarine) return false;
        bool near = Near(room);
        nearBit = near ? 1 : 0;
        otherBit = reporterNear ? 1 : 0;
        receipts++;
        bool accept = policy.Accept(near, reporterNear);
        decision = accept ? 1 : 0;
        if (!accept) return false;
        reporter = from;
        sourceDuty = origin;
        sourceSerial = number;
        Start(room, true);
        return true;
    }

    internal void Checked(int number)
    {
        if (hunter || Available || number != serial) return;
        returned++;
        inspect = false;
    }

    internal GuardAction? Decide(Hull current, Hull home)
    {
        if (Available)
        {
            reporter = null;
            sourceDuty = null;
            return null;
        }
        if (subject?.Submarine != current.Submarine) return null;
        if (inspect && current == subject)
        {
            inspected++;
            inspect = false;
            if (hunter)
            {
                if (reporter != null && sourceDuty != null) GuardSystem.FinishHandoff(actor, reporter, sourceDuty, sourceSerial);
                reporter = null;
                sourceDuty = null;
                subject = null;
                return null;
            }
        }
        if (inspect) return GuardAction.Patrol;
        return current == home ? GuardAction.Hold : GuardAction.Return;
    }

    internal string Describe() => $" offers={offers} receipts={receipts} ack={confirmations} checked={inspected} done={returned} hn={nearBit} other={otherBit} assign={decision}";
}
