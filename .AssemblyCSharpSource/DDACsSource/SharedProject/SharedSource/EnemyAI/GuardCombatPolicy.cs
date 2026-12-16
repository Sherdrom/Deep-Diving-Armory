namespace DDA.EnemyAI;

// Pure CQB combat micro-tactics rules shared between the game runtime and unit tests.
internal static class GuardCombatPolicy
{
    internal const float GrenadeMinSafeDist = 260f;
    internal const float GrenadeAbortFireDist = 200f;
    internal const float GrenadeMaxThrowDist = 950f;
    internal const float GrenadeAllyClearDist = 240f;
    internal const float GrenadeObstacleClearDist = 220f;
    internal const float LowHealthRatio = 0.45f;
    internal const float HeavyBleedThreshold = 25f;

    internal static float AdjustGrenadePriority(float basePriority, float dist, bool isSmoke,
        bool allyNearTarget, bool closeObstacle, bool differentRoom, bool clustered)
    {
        if (basePriority <= 0f) return 0f;
        if (closeObstacle) return 0f;
        if (isSmoke) return dist is >= 120f and <= GrenadeMaxThrowDist ? basePriority : 0f;
        if (dist < GrenadeMinSafeDist || allyNearTarget) return 0f;
        if (dist > GrenadeMaxThrowDist) return basePriority * 0.25f;
        return differentRoom || clustered ? MathF.Max(basePriority, 950f) : basePriority;
    }

    internal static bool AllowLethalGrenadeFire(float dist) => dist >= GrenadeAbortFireDist;

    internal static float AdjustFirearmPriority(float basePriority, bool hasLoadedRound, bool hasOtherLoadedFirearm) =>
        !hasLoadedRound && hasOtherLoadedFirearm ? basePriority * 0.15f : basePriority;

    internal static bool ShouldCrouchForDoubleStack(float guardX, float guardY, float enemyX, float allyX, float allyY)
    {
        float engageDir = MathF.Sign(enemyX - guardX);
        if (engageDir == 0f || MathF.Abs(allyY - guardY) >= 60f) return false;
        float behind = (guardX - allyX) * engageDir;
        return behind is >= 40f and <= 240f;
    }

    internal static (bool Evade, bool CrouchFallback) ShouldEvadeSensoryHazard(bool blinded, bool inSmoke, float thermalRange)
    {
        if (blinded) return (true, true);
        if (inSmoke && thermalRange <= 0f) return (true, false);
        return (false, false);
    }

    internal static int ComputeHitTurnDir(float guardX, float attackerX, int currentFacing)
    {
        float dx = attackerX - guardX;
        if (MathF.Abs(dx) < 8f) return currentFacing >= 0 ? -1 : 1;
        return dx >= 0f ? 1 : -1;
    }
}

internal struct GuardCombatCover
{
    private double coverUntil;
    private double reloadCoverStart;
    private double nextReloadCoverAt;
    private double nextLowHpCoverAt;
    private bool inReloadCover;

    internal bool Active { get; private set; }

    internal void Clear()
    {
        Active = false;
        inReloadCover = false;
        coverUntil = double.NegativeInfinity;
    }

    internal bool Update(double now, bool reloadingDry, float healthRatio, bool heavyBleed, bool hasCoverRoute)
    {
        if (!hasCoverRoute)
        {
            Clear();
            return false;
        }
        if (reloadingDry)
        {
            if (!inReloadCover && now >= nextReloadCoverAt)
            {
                inReloadCover = true;
                reloadCoverStart = now;
                Active = true;
                coverUntil = now + 0.5;
                return true;
            }
            if (inReloadCover)
            {
                if (now - reloadCoverStart < 3.0)
                {
                    Active = true;
                    coverUntil = Math.Max(coverUntil, now + 0.4);
                    return true;
                }
                inReloadCover = false;
                nextReloadCoverAt = now + 4.0;
                Active = false;
                return false;
            }
        }
        else if (inReloadCover)
        {
            inReloadCover = false;
            Active = false;
        }

        if (!Active && (healthRatio < GuardCombatPolicy.LowHealthRatio || heavyBleed) && now >= nextLowHpCoverAt)
        {
            Active = true;
            coverUntil = now + 2.0;
            nextLowHpCoverAt = now + 9.0;
            return true;
        }

        if (Active && now >= coverUntil) Active = false;
        return Active;
    }
}
