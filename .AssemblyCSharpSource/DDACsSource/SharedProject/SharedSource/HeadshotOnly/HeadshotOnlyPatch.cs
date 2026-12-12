namespace HeadshotOnly;

/// <summary>
/// Restricts the fatal headshot afflictions to human heads.
/// Ported from Lua/Scripts/PeachTechnology/HeadShotOnly.lua (now disabled).
///
/// Hooks the private <c>CharacterHealth.AddLimbAffliction(Limb, Affliction, bool, bool)</c> overload,
/// the only entry point for adding a limbspecific affliction to one limb. The 5-argument overload
/// used when ApplyAffliction passes limb = null (apply to all limbs) is deliberately left alone,
/// exactly like the Lua original.
///
/// Hot path: this runs for every affliction applied in combat, so in steady state it does no
/// allocation, compares two cached uint identifiers instead of strings, checks the cheap conditions
/// first (uint → LimbType → Character.IsHuman) and never logs. Without the cache it falls back to
/// <see cref="HeadshotOnlyRule.IsDeadlyHeadshot"/>, so missing prefabs or a content reload cannot
/// disable the restriction silently.
/// </summary>
internal static class HeadshotOnlyPatch
{
    private const string LogPrefix = "[HeadshotOnly] ";

    /// <summary>UintIdentifiers of the two fatal headshot prefabs, written by <see cref="Warm"/>.</summary>
    private static uint _deadlyId;
    private static uint _irresistibleId;

    /// <summary>Set once both ids are known; the prefix then stops touching strings.</summary>
    private static bool _resolved;

    /// <summary>Set after the cache message was printed, so it is announced only once.</summary>
    private static bool _announced;

    internal static void Install(Harmony harmony)
    {
        // Two overloads share this name, so pick by parameter types; DeclaredMethod includes NonPublic.
        var target = AccessTools.DeclaredMethod(typeof(CharacterHealth), "AddLimbAffliction",
            [typeof(Limb), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (target == null)
        {
            DebugConsole.ThrowError(LogPrefix +
                "CharacterHealth.AddLimbAffliction(Limb, Affliction, bool, bool) not found - " +
                "fatal headshot restriction is disabled.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(HeadshotOnlyPatch), nameof(OnlyHumanHead)));
        // Install runs from Plugin.Init, when content is usually not loaded yet; best effort only.
        Warm();
        DebugConsole.NewMessage(LogPrefix + "fatal headshots only apply to human heads.");
    }

    /// <summary>
    /// Resolves the uint identifiers of both prefabs. Called from <see cref="Install"/> and from
    /// Plugin.OnContentLoaded, so a content reload refreshes the cache; on failure the cache stays
    /// unresolved and the prefix falls back to the string rule.
    /// </summary>
    internal static void Warm()
    {
        _resolved = false;

        if (!AfflictionPrefab.Prefabs.TryGet(HeadshotOnlyRule.Deadly, out AfflictionPrefab? deadly)) { return; }
        if (!AfflictionPrefab.Prefabs.TryGet(HeadshotOnlyRule.DeadlyIrresistible, out AfflictionPrefab? irresistible)) { return; }

        // 0 is the default value (a real hash hitting 0 is ~2e-10); treat it as unavailable.
        if (deadly.UintIdentifier == 0 || irresistible.UintIdentifier == 0) { return; }

        _deadlyId = deadly.UintIdentifier;
        _irresistibleId = irresistible.UintIdentifier;
        _resolved = true;

        if (!_announced)
        {
            _announced = true;
            DebugConsole.NewMessage($"{LogPrefix}rule cache ready: {HeadshotOnlyRule.Deadly}=0x{_deadlyId:X8}, " +
                $"{HeadshotOnlyRule.DeadlyIrresistible}=0x{_irresistibleId:X8}; hot path uses integer compares.");
        }
    }

    /// <summary>False skips the original method (= Lua's PreventExecution).</summary>
    private static bool OnlyHumanHead(CharacterHealth __instance, Limb? limb, Affliction? newAffliction)
    {
        AfflictionPrefab? prefab = newAffliction?.Prefab;
        if (prefab is null) { return true; }

        if (_resolved)
        {
            // Fast path: two uint compares, no strings, no allocation.
            uint id = prefab.UintIdentifier;
            if (id != _deadlyId && id != _irresistibleId) { return true; }
        }
        else if (!HeadshotOnlyRule.IsDeadlyHeadshot(prefab.Identifier.Value))
        {
            return true;
        }
        else
        {
            // Known headshot but no cache yet: content was not ready earlier, build it now.
            Warm();
        }

        // Only for confirmed fatal headshots, run the more expensive checks.
        if (limb is null || limb.type != LimbType.Head) { return false; }
        return __instance.Character?.IsHuman == true;
    }
}
