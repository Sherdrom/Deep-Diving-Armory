#nullable enable
// BCL experiments only. Deliberately excluded from the private game projection.
namespace DDA.Research.Intent;

internal enum RouteIntent { Legacy, Keep, Renew }

internal sealed partial class IntentMemory
{
    // Score and goal come from the outstanding Enter, never a caller-mutable Prediction.
    internal RouteIntent Choose(Turn turn, bool canKeep, bool canRank, bool interrupted, bool experiment = false)
    {
        if (!experiment || !canKeep || !canRank || interrupted || closed ||
            turn.Game != Game || turn.Seat is not ("h0" or "h1")) return RouteIntent.Legacy;
        var p = Get(turn.Game,turn.Seat);
        if (p.Dead || p.Pending is not { } request || request.Turn != turn ||
            request.Renew is not double score || p.Selected == null || p.Goal == null || p.Goal == turn.Origin)
            return RouteIntent.Legacy;
        return score >= 0 ? RouteIntent.Renew : RouteIntent.Keep;
    }
}
