using System.Diagnostics;
using System.Globalization;

namespace EntitySpawnerBudget;

public static class BudgetGate
{
    public const string EnvironmentVariable = "DDA_ENTITYSPAWNER_BUDGET_MS";
    public const double DefaultBudgetMilliseconds = 0.25;
    public const double MinimumBudgetMilliseconds = 0.25;
    public const double MaximumBudgetMilliseconds = 10.0;

    public static readonly double BudgetMilliseconds = ParseBudgetMilliseconds(Environment.GetEnvironmentVariable(EnvironmentVariable));
    public static bool Enabled => BudgetMilliseconds > 0.0;

    public sealed class ProcessScope
    {
        internal readonly bool Suppressed;
        internal bool Ended;

        internal ProcessScope(bool suppressed) => Suppressed = suppressed;
    }

    [ThreadStatic]
    private static int unnetworkedProcessDepth;

    /// <summary>
    /// True while EntitySpawner.ProcessAll(createNetworkEvents: false) is running on the current thread
    /// (for example during GameSession.EndRound). Prevents SpawnItem callbacks such as Projectile.Shoot
    /// from emitting network updates for entities that never sent a SpawnEntity event.
    /// </summary>
    public static bool SuppressNetworkEvents => unnetworkedProcessDepth > 0;

    public static ProcessScope BeginProcess(bool createNetworkEvents)
    {
        bool suppress = !createNetworkEvents;
        if (suppress) { unnetworkedProcessDepth++; }
        return new ProcessScope(suppress);
    }

    public static void EndProcess(ProcessScope? scope)
    {
        if (scope is null || scope.Ended) { return; }
        if (scope.Suppressed && unnetworkedProcessDepth > 0) { unnetworkedProcessDepth--; }
        scope.Ended = true;
    }

    public static bool ShouldContinue(int queueCount, bool throttled, bool hasProcessed, double elapsedMilliseconds, double budgetMilliseconds)
    {
        if (queueCount <= 0) { return false; }
        if (!throttled || !hasProcessed) { return true; }
        if (budgetMilliseconds <= 0.0) { return true; }
        return elapsedMilliseconds < budgetMilliseconds;
    }

    public static double ParseBudgetMilliseconds(string? raw)
    {
        if (string.IsNullOrEmpty(raw)
            || !double.TryParse(raw, NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out double parsed)
            || !double.IsFinite(parsed))
        {
            return DefaultBudgetMilliseconds;
        }
        // 0 或负数用于显式关闭 DDA human 增援的装备分帧延迟。
        if (parsed <= 0.0) { return 0.0; }
        return Math.Clamp(parsed, MinimumBudgetMilliseconds, MaximumBudgetMilliseconds);
    }
}

public static class SpawnPointFilter
{
    public const string RequiredTag = "deep_enemy_reinforce";

    public static bool Matches(string? spawnPointTag)
        => string.Equals(spawnPointTag, RequiredTag, StringComparison.Ordinal);
}
