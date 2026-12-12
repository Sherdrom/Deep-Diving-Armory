namespace ResistanceLimit;

/// <summary>
/// Rules for the enemy-job resistance bypass (ported from
/// Lua/Scripts/PeachTechnology/ResistanceLimit.lua).
///
/// While a human with one of <see cref="EnemyJobs"/> is attacking a character, that character's
/// <c>CharacterHealth.GetResistance</c> result is clamped to the cap in <see cref="Caps"/>.
/// Afflictions without a cap keep their vanilla resistance. A cap may be keyed by affliction
/// identifier or by affliction type (e.g. "bleeding"); if both match, the lower cap wins.
/// </summary>
internal static class ResistanceLimitRule
{
    private static readonly string[] EnemyJobs =
    [
        "deep_securityofficer_enemy",
        "deep_medicaldoctor_enemy",
    ];

    private static readonly Dictionary<string, float> Caps = new(StringComparer.OrdinalIgnoreCase)
    {
        ["gunshotwound"] = 0.8f,
        // ["bleeding"] = 0.3f,
        // ["damage"] = 0.2f,
    };

    internal static bool HasCaps => Caps.Count > 0;

    internal static bool IsEnemyJobAttacker(Character? attacker)
    {
        if (attacker is null) { return false; }
        if (!attacker.IsHuman) { return false; }

        foreach (string job in EnemyJobs)
        {
            if (attacker.HasJob(job)) { return true; }
        }

        return false;
    }

    internal static bool TryGetCap(AfflictionPrefab prefab, out float cap)
    {
        bool hasById = Caps.TryGetValue(prefab.Identifier.Value, out float byIdentifier);
        bool hasByType = Caps.TryGetValue(prefab.AfflictionType.Value, out float byType);

        if (hasById && hasByType)
        {
            cap = Math.Min(byIdentifier, byType);
            return true;
        }

        cap = hasById ? byIdentifier : byType;
        return hasById || hasByType;
    }
}
