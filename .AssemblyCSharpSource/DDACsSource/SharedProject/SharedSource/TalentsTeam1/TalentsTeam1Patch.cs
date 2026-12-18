using System.Runtime.CompilerServices;
using Barotrauma.Abilities;

namespace TalentsTeam1;

/// <summary>
/// Direct replacements for Team1 talent XML blocks in Talents/talents_all.xml.
/// Ragdolled Team1 creatures take 90% less shrapnel residue and explosion damage (the old "lie down"
/// talent granted these through deep_lie_down/deep_lie_down_stun; the stun resistance is not ported).
/// A dead creature carrying the Last Stand contract mark removes its living same-team friendly crew
/// (the old OnDieToCharacter block deep_contract_no_dealth_detect with removecharacter/dropitem:
/// only living crew are targeted, self is excluded by GetFriendlyCrew, and dropitem has no Character target).
/// Surrender Without a Fight is implemented directly for knocked-down Team1 victims attacked by a
/// creature carrying deep_contract_surrender_without_fight_detect. It removes all bleeding directly
/// and hands out handcuffs whenever the victim is downed and not currently wearing them, without
/// granting or checking any CharacterTalent.
/// </summary>
internal static class TalentsTeam1Patch
{
    private const string LogPrefix = "[TalentsTeam1] ";

    private static readonly Identifier ShrapnelResidueId = "Shrapnel_residue".ToIdentifier();
    private static readonly Identifier ExplosionDamageId = "explosiondamage".ToIdentifier();
    private static readonly Identifier LastStandMarkId = "deep_contract_no_dealth_detect".ToIdentifier();
    private static readonly Identifier SurrenderAttackSourceId = "deep_contract_surrender_without_fight_detect".ToIdentifier();
    private static readonly Identifier SurrenderEnemyResistanceId = "deep_enemy_affliction_resistance".ToIdentifier();
    private static readonly Identifier SurrenderHandcuffsId = "deep_surrender_without_fight_handcuffs".ToIdentifier();
    private static readonly Identifier BleedingId = AfflictionPrefab.BleedingType;
    private const float RagdollResistance = 0.9f;
    private const float SurrenderInterval = 0.2f;
    private const float SurrenderAttackWindow = 0.5f;
    private const float SurrenderResistanceLimit = 0.5f;

    private sealed class SurrenderState
    {
        internal float CheckElapsed;
        internal float AttackRemaining;
    }

    private static readonly ConditionalWeakTable<Character, SurrenderState> surrenderStates = new();
    private static readonly List<InvSlotType> handcuffsSlots = [CharacterInventory.HandSlots];

    internal static void Install(Harmony harmony)
    {
        MethodInfo? resistanceTarget = AccessTools.DeclaredMethod(typeof(CharacterHealth), "GetResistance",
            [typeof(AfflictionPrefab), typeof(LimbType)]);
        if (resistanceTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.GetResistance not found; ragdoll resistance is disabled.");
        }
        else
        {
            harmony.Patch(resistanceTarget, postfix: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(GrantRagdollResistance)));
        }

        MethodInfo? killTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Kill),
            [typeof(CauseOfDeathType), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (killTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.Kill not found; Last Stand removal is disabled.");
        }
        else
        {
            harmony.Patch(killTarget, postfix: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(OnCharacterKilled)));
        }

        MethodInfo? attackTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.ApplyAttack),
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2), typeof(bool), typeof(Limb), typeof(float)]);
        if (attackTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; direct surrender attack tracking is disabled.");
        }
        else
        {
            harmony.Patch(attackTarget, prefix: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(ArmSurrenderOnAttack)));
        }

        MethodInfo? updateTarget = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Update), [typeof(float), typeof(Camera)]);
        if (updateTarget is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.Update not found; direct surrender is disabled.");
        }
        else
        {
            harmony.Patch(updateTarget, postfix: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(UpdateSurrender)));
        }

        DebugConsole.NewMessage(LogPrefix + "direct ragdoll resistance, surrender and Last Stand removal are active.");
    }

    private static void GrantRagdollResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (__result >= RagdollResistance) { return; }
        if (afflictionPrefab is null) { return; }
        var afflictionId = afflictionPrefab.Identifier;
        if (afflictionId != ShrapnelResidueId && afflictionId != ExplosionDamageId) { return; }

        Character? character = __instance.Character;
        if (character is null || character.IsDead || character.Removed) { return; }
        if (character.TeamID != CharacterTeamType.Team1) { return; }
        if (!character.IsRagdolled) { return; }

        __result = RagdollResistance;
    }

    private static void OnCharacterKilled(Character __instance, CauseOfDeathType causeOfDeath)
    {
        if (__instance is null || !__instance.IsDead || __instance.Removed) { return; }
        if (causeOfDeath == CauseOfDeathType.Disconnected) { return; }
#if !SERVER
        if (GameMain.IsMultiplayer) { return; }
#endif
        if (__instance.CharacterHealth is not { } health) { return; }
        Affliction? mark = health.GetAffliction(LastStandMarkId);
        if (mark is null || mark.Strength < mark.Prefab.ActivationThreshold) { return; }
        if (Entity.Spawner is not { } spawner) { return; }

        foreach (Character crewmate in Character.GetFriendlyCrew(__instance))
        {
            if (crewmate.Removed) { continue; }
            spawner.AddEntityToRemoveQueue(crewmate);
        }
    }

    private static bool IsAuthoritySide()
    {
#if SERVER
        return true;
#else
        return !GameMain.IsMultiplayer;
#endif
    }

    private static void ArmSurrenderOnAttack(Character __instance, Character? attacker)
    {
        if (attacker is null || __instance is null || !IsAuthoritySide()) { return; }
        if (__instance.Removed || __instance.IsDead || __instance.TeamID != CharacterTeamType.Team1) { return; }
        if (!HasActiveAffliction(attacker.CharacterHealth, SurrenderAttackSourceId)) { return; }
        surrenderStates.GetValue(__instance, static _ => new SurrenderState()).AttackRemaining = SurrenderAttackWindow;
    }

    private static void UpdateSurrender(Character __instance, float deltaTime)
    {
        if (!IsAuthoritySide() || __instance.Removed || __instance.IsDead) { return; }
        if (__instance.TeamID != CharacterTeamType.Team1) { return; }

        if (!surrenderStates.TryGetValue(__instance, out SurrenderState? state) || state.AttackRemaining <= 0f) { return; }

        float buffDuration = __instance.GetStatValue(StatTypes.BuffDurationMultiplier);
        float decayScale = buffDuration > -0.99f ? 1f / (1f + buffDuration) : 1f;
        state.AttackRemaining -= deltaTime * decayScale;
        if (state.AttackRemaining <= 0f)
        {
            surrenderStates.Remove(__instance);
            return;
        }

        state.CheckElapsed += deltaTime;
        if (state.CheckElapsed < SurrenderInterval) { return; }
        state.CheckElapsed = 0f;
        TrySurrender(__instance);
    }

    private static void TrySurrender(Character character)
    {
        if (character.CharacterHealth is not { } health || health.Vitality > 0f) { return; }
        if (!character.IsRagdolled && character.Stun <= 0f && !character.IsIncapacitated) { return; }
        if (health.GetAfflictionStrengthByIdentifier(SurrenderEnemyResistanceId) >= SurrenderResistanceLimit) { return; }

        ClearBleeding(health);
        IssueSurrenderHandcuffs(character);
    }

    private static void ClearBleeding(CharacterHealth health)
    {
        health.RemoveAfflictions(static affliction =>
            affliction.Prefab.Identifier == BleedingId || affliction.Prefab.AfflictionType == BleedingId);
    }

    private static bool HasActiveAffliction(CharacterHealth? health, Identifier identifier)
        => health is not null && health.GetAfflictionStrengthByIdentifier(identifier) > 0f;

    private static void IssueSurrenderHandcuffs(Character character)
    {
        if (character.Inventory is not { } inventory || Entity.Spawner is not { } spawner) { return; }
        if (IsWearingSurrenderHandcuffs(character)) { return; }
        if (!ItemPrefab.Prefabs.TryGet(SurrenderHandcuffsId, out ItemPrefab? prefab) || prefab is null) { return; }

        spawner.AddItemToSpawnQueue(prefab, inventory, spawnIfInventoryFull: false, onSpawned: handcuffs =>
        {
            if (character.Removed || inventory.Owner != character) { return; }
            inventory.TryPutItemWithAutoEquipCheck(handcuffs, character, handcuffsSlots);
        });
    }

    private static bool IsWearingSurrenderHandcuffs(Character character)
    {
        if (character.Inventory is not { } inventory) { return false; }
        foreach (Item item in inventory.AllItems)
        {
            if (item.Prefab.Identifier == SurrenderHandcuffsId && inventory.IsInLimbSlot(item, CharacterInventory.HandSlots))
            {
                return true;
            }
        }
        return false;
    }
}
