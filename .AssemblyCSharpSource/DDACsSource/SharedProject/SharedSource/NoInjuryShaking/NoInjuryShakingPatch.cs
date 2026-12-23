using DeepDivingArmory.Quests;

namespace NoInjuryShaking;

/// <summary>
/// Makes aim sway and movement penalties follow the <c>deep_noarmshaking</c> / <c>deep_nolegdeceleration</c>
/// affliction attributes (see <see cref="NoInjuryShakingRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/NoInjuryShaking.lua.
///
/// Two prefixes on the engine methods that produce the penalties:
///   A. AnimController.GetAimWobble returns 0, so the held item does not sway (client aim and server bot aim);
///   B. Character.CalculateMovementPenalty returns 0, which covers GetTemporarySpeedReduction, the swimming
///      hand penalty, GetRightHandPenalty/GetLeftHandPenalty and GetLegPenalty (the Lua patched the same method).
/// Both are per-frame hot paths, so the per-character answer is cached for 0.5 s like the Lua did: a buff added
/// or lost takes effect within half a second, which is imperceptible for painkillers and costs one table read
/// per call in the steady state.
/// </summary>
internal static class NoInjuryShakingPatch
{
    private const string LogPrefix = "[NoInjuryShaking] ";

    /// <summary>Refresh interval of the per-character immunity flags (the Lua used the same 0.5 s).</summary>
    private const double CacheTtl = 0.5;

    private sealed class CharacterState
    {
        internal double Expires;
        internal bool StableAim;
        internal bool NoMovementPenalty;
    }

    private static readonly ConditionalWeakTable<Character, CharacterState> States = new();

    internal static void Install(Harmony harmony)
    {
        MethodInfo? aimWobble = AccessTools.DeclaredMethod(typeof(AnimController), "GetAimWobble",
            [typeof(Limb), typeof(Limb), typeof(Item)]);
        if (aimWobble is null)
        {
            DebugConsole.ThrowError(LogPrefix + "AnimController.GetAimWobble not found; aim sway immunity is disabled.");
        }
        else
        {
            harmony.Patch(aimWobble, prefix: new HarmonyMethod(typeof(NoInjuryShakingPatch), nameof(SuppressAimWobble)));
        }

        MethodInfo? movementPenalty = AccessTools.DeclaredMethod(typeof(Character), "CalculateMovementPenalty",
            [typeof(Limb), typeof(float), typeof(float)]);
        if (movementPenalty is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.CalculateMovementPenalty not found; movement penalty immunity is disabled.");
        }
        else
        {
            harmony.Patch(movementPenalty, prefix: new HarmonyMethod(typeof(NoInjuryShakingPatch), nameof(SuppressMovementPenalty)));
        }

        if (aimWobble is null && movementPenalty is null) { return; }
        DebugConsole.NewMessage(LogPrefix + "injury penalties follow the deep_noarmshaking/deep_nolegdeceleration affliction attributes.");
    }

    internal static void Clear() => States.Clear();

    private static bool SuppressAimWobble(AnimController __instance, ref float __result)
    {
        Character character = __instance.Character;
        if ((ContractEnemyEffects.IsHarshTrainingActive && ContractEnemyEffects.IsDeepEnemy(character)) ||
            GetState(character).StableAim)
        {
            __result = 0f;
            return false;
        }
        return true;
    }

    private static bool SuppressMovementPenalty(Character __instance, ref float __result)
    {
        if ((ContractEnemyEffects.IsHarshTrainingActive && ContractEnemyEffects.IsDeepEnemy(__instance)) ||
            GetState(__instance).NoMovementPenalty)
        {
            __result = 0f;
            return false;
        }
        return true;
    }

    private static CharacterState GetState(Character character)
    {
        CharacterState state = States.GetOrCreateValue(character);
        double now = Timing.TotalTime;
        if (now >= state.Expires) { Refresh(character, state, now); }
        return state;
    }

    private static void Refresh(Character character, CharacterState state, double now)
    {
        InjuryImmunity immunity = InjuryImmunity.None;
        if (NoInjuryShakingRules.HasAny && character.CharacterHealth is { } health)
        {
            foreach (Affliction affliction in health.GetAllAfflictions())
            {
                if (affliction.Prefab is not { } prefab) { continue; }
                // The Lua summed GetAfflictionStrengthByIdentifier, so a zero-strength leftover does not count.
                if (affliction.Strength <= 0f) { continue; }
                if (NoInjuryShakingRules.TryGet(prefab.UintIdentifier, out InjuryImmunity flags)) { immunity |= flags; }
            }
        }

        bool stableAim = (immunity & InjuryImmunity.ArmShaking) != 0;
        if (!stableAim && character.Info is { } info)
        {
            stableAim = info.GetSavedStatValue(StatTypes.None, NoInjuryShakingRules.StableShootingMarker) > 0f;
        }

        state.StableAim = stableAim;
        state.NoMovementPenalty = (immunity & InjuryImmunity.LegDeceleration) != 0;
        state.Expires = now + CacheTtl;
    }
}
