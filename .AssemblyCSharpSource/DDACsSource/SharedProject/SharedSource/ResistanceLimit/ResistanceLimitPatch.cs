namespace ResistanceLimit;

/// <summary>
/// NPCs that define <c>&lt;ResistanceLimit&gt;</c> in the NPC set XML ignore part of their target's
/// resistance (ported from Lua/Scripts/PeachTechnology/ResistanceLimit.lua; the threat list is now
/// configured per NPC instead of hardcoded).
///
/// <c>Character.ApplyAttack</c> is tracked with a per-target nesting depth: the prefix opens the
/// window for attackers whose prefab carries limits, the postfix closes it, and the finalizer closes
/// it when the original throws. While the window is open, the <c>CharacterHealth.GetResistance</c>
/// postfix clamps the result to the configured cap.
///
/// Differs from the Lua original in two ways: both ends of the counter use the same predicate (Lua
/// decremented unconditionally, which could end the window early when attacks interleave), and a
/// Harmony finalizer replaces the 1-second <c>think</c> watchdog, so nothing polls per frame.
/// </summary>
internal static class ResistanceLimitPatch
{
    private const string LogPrefix = "[ResistanceLimit] ";

    private struct ActiveTarget
    {
        internal int Depth;
        internal ResistanceLimits Limits;
    }

    /// <summary>Targets currently under an attack from an NPC with limits (Character.ID → state).</summary>
    private static readonly Dictionary<ushort, ActiveTarget> ActiveTargets = [];

    internal static void Install(Harmony harmony)
    {
        InstallAttackTracker(harmony);
        InstallResistanceCap(harmony);
        ResistanceLimitRules.Warm();
        DebugConsole.NewMessage(LogPrefix + "resistance limits are driven by <ResistanceLimit> in NPC XML.");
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
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; NPC resistance limits have no effect.");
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
    }

    /// <summary>__instance is the target being attacked.</summary>
    private static void OnAttackBegin(Character __instance, Character? attacker)
    {
        if (!TryGetAttackerLimits(attacker, out ResistanceLimits limits)) { return; }

        if (ActiveTargets.TryGetValue(__instance.ID, out ActiveTarget active))
        {
            // Nested attack: keep the outer limits, only deepen the counter.
            active.Depth++;
            ActiveTargets[__instance.ID] = active;
        }
        else
        {
            ActiveTargets[__instance.ID] = new ActiveTarget { Depth = 1, Limits = limits };
        }
    }

    private static void OnAttackEnd(Character __instance, Character? attacker)
    {
        if (!TryGetAttackerLimits(attacker, out _)) { return; }

        Release(__instance.ID);
    }

    /// <summary>Keeps the counter balanced when the original throws (postfix is skipped then).</summary>
    private static Exception? OnAttackFaulted(Character __instance, Character? attacker, Exception? __exception)
    {
        if (__exception is not null && TryGetAttackerLimits(attacker, out _))
        {
            Release(__instance.ID);
        }

        return __exception;
    }

    private static bool TryGetAttackerLimits(Character? attacker, out ResistanceLimits limits)
    {
        limits = null!;

        HumanPrefab? npcPrefab = attacker?.HumanPrefab;
        if (npcPrefab is null) { return false; }

        string identifier = npcPrefab.Identifier.Value;
        if (string.IsNullOrEmpty(identifier)) { return false; }

        return ResistanceLimitRules.TryGet(identifier, out limits);
    }

    private static void Release(ushort characterId)
    {
        if (!ActiveTargets.TryGetValue(characterId, out ActiveTarget active)) { return; }

        if (active.Depth <= 1)
        {
            ActiveTargets.Remove(characterId);
        }
        else
        {
            active.Depth--;
            ActiveTargets[characterId] = active;
        }
    }

    private static void LimitResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        // Resistance 0 means "no resistance"; the Lua original skipped it as well.
        if (afflictionPrefab is null || __result == 0f) { return; }
        if (ActiveTargets.Count == 0) { return; }

        Character? character = __instance.Character;
        if (character is null) { return; }
        if (!ActiveTargets.TryGetValue(character.ID, out ActiveTarget target)) { return; }
        if (!target.Limits.Caps.TryGetValue(afflictionPrefab.UintIdentifier, out float cap)) { return; }
        if (__result <= cap) { return; }

        __result = cap;
    }
}
