namespace AfflictionRestriction;

/// <summary>
/// Applies the XML-defined affliction restrictions at the single choke point where an affliction is
/// added to a character: <c>CharacterHealth.AddLimbAffliction(LimbHealth, Limb, Affliction, bool, bool)</c>.
///
/// That overload serves both limb-specific and whole-body applications (limb is null for the
/// latter), so <c>deep_onlyaffectcharacter</c> and <c>deep_onlyaffectlimbs</c> work for any affliction. The
/// older 4-parameter overload is a fallback for game versions that lack the 5-parameter one.
///
/// Hot path: one dictionary lookup keyed by <c>AfflictionPrefab.UintIdentifier</c>; no strings, no
/// allocation, and no work at all for afflictions without the attributes.
/// </summary>
internal static class AfflictionRestrictionPatch
{
    private const string LogPrefix = "[AfflictionRestriction] ";
    private const string MethodName = "AddLimbAffliction";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = FindMethod(parameterCount: 5);
        if (target is null)
        {
            target = FindMethod(parameterCount: 4);
            if (target is not null)
            {
                DebugConsole.AddWarning(LogPrefix +
                    "5-parameter CharacterHealth.AddLimbAffliction not found; patching the 4-parameter overload instead. " +
                    "Whole-body afflictions cannot be restricted on this game version.");
            }
        }

        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix +
                "CharacterHealth.AddLimbAffliction not found - deep_onlyaffectcharacter/deep_onlyaffectlimbs are disabled.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(AfflictionRestrictionPatch), nameof(AllowApplication)));
        // Install runs before content is loaded, so this only resolves prefabs on a reload; the real
        // build happens in Plugin.OnContentLoaded. Kept for parity with the other ported modules.
        AfflictionRestrictionRules.Warm();
        DebugConsole.NewMessage(LogPrefix + "affliction restrictions are driven by affliction XML attributes.");
    }

    /// <summary>Finds the overload by shape, because the first parameter type (LimbHealth) is private.</summary>
    private static MethodInfo? FindMethod(int parameterCount)
    {
        int limbIndex = parameterCount == 5 ? 1 : 0;
        foreach (MethodInfo method in AccessTools.GetDeclaredMethods(typeof(CharacterHealth)))
        {
            if (method.Name != MethodName) { continue; }
            ParameterInfo[] parameters = method.GetParameters();
            if (parameters.Length != parameterCount) { continue; }
            if (parameters[limbIndex].ParameterType != typeof(Limb)) { continue; }
            if (parameters[limbIndex + 1].ParameterType != typeof(Affliction)) { continue; }
            return method;
        }
        return null;
    }

    /// <summary>False skips the original method, i.e. drops the affliction before it is added.</summary>
    private static bool AllowApplication(CharacterHealth __instance, Limb? limb, Affliction? newAffliction)
    {
        AfflictionPrefab? prefab = newAffliction?.Prefab;
        if (prefab is null) { return true; }
        if (!AfflictionRestrictionRules.TryGet(prefab.UintIdentifier, out AfflictionRestrictionRule rule)) { return true; }
        return rule.Allows(__instance.Character, limb);
    }
}
