namespace DeepDivingArmory.Quests;

/// <summary>
/// Direct C# replacements for player-crew affliction contracts (<c>ready_or_not</c> and
/// <c>neither_painful_nor_itching</c>), eliminating their 2s <c>ScriptedEvent</c> polling loops
/// and marker <c>Affliction</c> definitions.
///
/// Hot path guarantees:
/// - Single <c>bool</c> short-circuit when neither contract is active.
/// - Hooks the exact <c>CharacterHealth</c> read sites used by vanilla afflictions
///   (<c>GetStatValue</c>, <c>HasFlag</c>, <c>GetResistance</c>), so client and server stay in sync
///   automatically through <see cref="ContractRuntime"/> state with zero extra network packets.
/// - Skips non-Team1 characters, pets, characters without <c>Info</c>, and characters carrying
///   <c>deep_contract_resistance_reinforce</c>.
/// - Bleed resistance runs at <see cref="Priority.High"/> so <c>ResistanceLimit</c> caps still apply.
/// </summary>
internal static class ContractCrewEffects
{
    private const string LogPrefix = "[ContractCrewEffects] ";
    private const string ReadyOrNotContractId = "ready_or_not";
    private const string NeitherPainfulNorItchingContractId = "neither_painful_nor_itching";

    private const float ReadyOrNotMaxHealthBonus = 0.2f;
    private const float ReadyOrNotMovementSpeedBonus = 0.3f;
    private const float NeitherPainfulMaxHealthBonus = 0.2f;
    private const float NeitherPainfulMedicalApplyingPenalty = -0.9f;
    private const float BleedImmunityResistance = 1f;

    private static readonly Identifier BleedingId = AfflictionPrefab.BleedingType;
    private static readonly Identifier ContractResistanceReinforceId = "deep_contract_resistance_reinforce".ToIdentifier();
    private static readonly Identifier PigcatReinforceEasyId = "deep_pigcat_reinforce_easy".ToIdentifier();
    private static readonly Identifier PigcatContractRoomPirateId = "deep_pigcat_contract_room_pirate".ToIdentifier();

    private static bool _readyOrNotActive;
    private static bool _neitherPainfulActive;
    private static bool _anyActive;
    private static bool _installed;

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        MethodInfo? getStatTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetStatValue), [typeof(StatTypes)]);
        if (getStatTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetStatValue not found; crew contract stat effects disabled.");
        }
        else
        {
            harmony.Patch(getStatTarget, postfix: new HarmonyMethod(typeof(ContractCrewEffects), nameof(PostfixGetStatValue)));
        }

        MethodInfo? hasFlagTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.HasFlag), [typeof(AbilityFlags)]);
        if (hasFlagTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.HasFlag not found; ready_or_not MustWalk flag disabled.");
        }
        else
        {
            harmony.Patch(hasFlagTarget, postfix: new HarmonyMethod(typeof(ContractCrewEffects), nameof(PostfixHasFlag)));
        }

        MethodInfo? getResistanceTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), nameof(CharacterHealth.GetResistance),
            [typeof(AfflictionPrefab), typeof(LimbType)]);
        if (getResistanceTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; neither_painful_nor_itching bleed immunity disabled.");
        }
        else
        {
            var postfix = new HarmonyMethod(typeof(ContractCrewEffects), nameof(PostfixGetResistance))
            {
                priority = Priority.High
            };
            harmony.Patch(getResistanceTarget, postfix: postfix);
        }

        if (getStatTarget is null && hasFlagTarget is null && getResistanceTarget is null) { return; }

        _installed = true;
        RebuildActive();
        DebugConsole.NewMessage(LogPrefix + "direct crew contract effects installed (ready_or_not, neither_painful_nor_itching).");
    }

    internal static void RebuildActive()
    {
        bool readyOrNot = ContractRuntime.IsContractActive(ReadyOrNotContractId);
        bool neitherPainful = ContractRuntime.IsContractActive(NeitherPainfulNorItchingContractId);
        _readyOrNotActive = readyOrNot;
        _neitherPainfulActive = neitherPainful;
        _anyActive = readyOrNot || neitherPainful;
    }

    internal static void ClearRound()
    {
        _readyOrNotActive = false;
        _neitherPainfulActive = false;
        _anyActive = false;
    }

    /// <summary>
    /// Returns true for reinforcement/contract-room senpai NPCs (checked by prefab ID so spawn frame 0
    /// is covered before the 0.9s talent interval applies) and any character carrying
    /// <c>deep_contract_resistance_reinforce</c>.
    /// </summary>
    internal static bool IsContractExempt(Character? character)
    {
        if (character is null) { return false; }
        if (character.HumanPrefab?.Identifier is Identifier npcId &&
            (npcId == PigcatReinforceEasyId || npcId == PigcatContractRoomPirateId))
        {
            return true;
        }
        return character.CharacterHealth is { } health &&
               health.GetAfflictionStrengthByIdentifier(ContractResistanceReinforceId) > 0f;
    }

    private static bool IsAffectedCrew(CharacterHealth health)
    {
        Character? character = health.Character;
        if (character is null || character.Removed || character.TeamID != CharacterTeamType.Team1 || character.Info is null || character.IsPet)
        {
            return false;
        }
        return !IsContractExempt(character);
    }

    private static void PostfixGetStatValue(CharacterHealth __instance, StatTypes statType, ref float __result)
    {
        if (!_anyActive) { return; }

        float delta = 0f;
        switch (statType)
        {
            case StatTypes.MaximumHealthMultiplier:
                if (_readyOrNotActive) { delta += ReadyOrNotMaxHealthBonus; }
                if (_neitherPainfulActive) { delta += NeitherPainfulMaxHealthBonus; }
                break;
            case StatTypes.MovementSpeed:
                if (_readyOrNotActive) { delta = ReadyOrNotMovementSpeedBonus; }
                break;
            case StatTypes.MedicalItemApplyingMultiplier:
                if (_neitherPainfulActive) { delta = NeitherPainfulMedicalApplyingPenalty; }
                break;
            default:
                return;
        }

        if (delta == 0f || !IsAffectedCrew(__instance)) { return; }
        __result += delta;
    }

    private static void PostfixHasFlag(CharacterHealth __instance, AbilityFlags flagType, ref bool __result)
    {
        if (!_readyOrNotActive || __result || flagType != AbilityFlags.MustWalk) { return; }
        if (!IsAffectedCrew(__instance)) { return; }
        __result = true;
    }

    private static void PostfixGetResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (!_neitherPainfulActive || __result >= BleedImmunityResistance || afflictionPrefab is null) { return; }
        if (afflictionPrefab.Identifier != BleedingId && afflictionPrefab.AfflictionType != BleedingId) { return; }
        if (!IsAffectedCrew(__instance)) { return; }
        __result = BleedImmunityResistance;
    }
}
