namespace ResistanceLimit;

/// <summary>
/// Enemy-job attackers ignore part of the target's resistance (ported from
/// Lua/Scripts/PeachTechnology/ResistanceLimit.lua).
///
/// <c>Character.ApplyAttack</c> is tracked with a per-target nesting depth: the prefix increments
/// it for enemy-job attackers, the postfix decrements it, and the finalizer decrements on
/// exceptions. While the depth is positive, the <c>CharacterHealth.GetResistance</c> postfix
/// clamps the result to the configured cap.
///
/// Differs from the Lua original in two ways: both ends of the counter use the same predicate
/// (Lua decremented unconditionally, which could end the window early when attacks interleave),
/// and a Harmony finalizer replaces the 1-second <c>think</c> watchdog, so nothing polls per frame.
/// </summary>
internal static class ResistanceLimitPatch
{
    private const string LogPrefix = "[ResistanceLimit] ";

    /// <summary>Targets currently under an enemy-job attack (Character.ID → nesting depth).</summary>
    private static readonly Dictionary<ushort, int> ActiveTargets = [];

    internal static void Install(Harmony harmony)
    {
        InstallAttackTracker(harmony);
        InstallResistanceCap(harmony);
    }

    /// <summary>Called from Plugin.ClearRound so stale ids cannot leak into the next round.</summary>
    internal static void Clear() => ActiveTargets.Clear();

    private static void InstallAttackTracker(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; enemy jobs no longer bypass resistance.");
            return;
        }

        harmony.Patch(target,
            prefix: new HarmonyMethod(typeof(ResistanceLimitPatch), nameof(OnAttackBegin)),
            postfix: new HarmonyMethod(typeof(ResistanceLimitPatch), nameof(OnAttackEnd)),
            finalizer: new HarmonyMethod(typeof(ResistanceLimitPatch), nameof(OnAttackFaulted)));
    }

    private static void InstallResistanceCap(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(CharacterHealth), "GetResistance",
            [typeof(AfflictionPrefab), typeof(LimbType)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; resistance caps have no effect.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(ResistanceLimitPatch), nameof(LimitResistance)));

        DebugConsole.NewMessage(LogPrefix + (ResistanceLimitRule.HasCaps
            ? "enemy-job attacks cap the target's resistance."
            : "no resistance caps configured, rule inactive."));
    }

    /// <summary>__instance is the target being attacked.</summary>
    private static void OnAttackBegin(Character __instance, Character? attacker)
    {
        if (!ResistanceLimitRule.IsEnemyJobAttacker(attacker)) { return; }

        ActiveTargets.TryGetValue(__instance.ID, out int depth);
        ActiveTargets[__instance.ID] = depth + 1;
    }

    private static void OnAttackEnd(Character __instance, Character? attacker)
    {
        if (!ResistanceLimitRule.IsEnemyJobAttacker(attacker)) { return; }

        Release(__instance.ID);
    }

    /// <summary>Keeps the counter balanced when the original throws (postfix is skipped then).</summary>
    private static Exception? OnAttackFaulted(Character __instance, Character? attacker, Exception? __exception)
    {
        if (__exception is not null && ResistanceLimitRule.IsEnemyJobAttacker(attacker))
        {
            Release(__instance.ID);
        }

        return __exception;
    }

    private static void Release(ushort characterId)
    {
        if (!ActiveTargets.TryGetValue(characterId, out int depth)) { return; }

        if (depth <= 1)
        {
            ActiveTargets.Remove(characterId);
        }
        else
        {
            ActiveTargets[characterId] = depth - 1;
        }
    }

    private static void LimitResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        // Resistance 0 means "no resistance"; the Lua original skipped it as well.
        if (afflictionPrefab is null || __result == 0f) { return; }
        if (ActiveTargets.Count == 0) { return; }

        Character? character = __instance.Character;
        if (character is null) { return; }
        if (!ActiveTargets.TryGetValue(character.ID, out int depth) || depth <= 0) { return; }

        if (!ResistanceLimitRule.TryGetCap(afflictionPrefab, out float cap)) { return; }
        if (__result <= cap) { return; }

        __result = cap;
    }
}
