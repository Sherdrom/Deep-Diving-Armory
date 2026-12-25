using DeepDivingArmory;
using DeepDivingArmory.Quests;

namespace TalentsTeam1;

[NetworkSerialize]
internal readonly record struct Team1SoundPacket(string SoundTag) : INetSerializableStruct;

/// <summary>
/// Direct replacements for Team1 talent XML blocks in Talents/talents_all.xml.
/// Ragdolled Team1 creatures take 90% less shrapnel residue and explosion damage (the old "lie down"
/// talent granted these through deep_lie_down/deep_lie_down_stun; the stun resistance is not ported).
/// When the "no_dealth" (Last Stand) contract is active and locked, the death of any Team1 non-pet
/// crew member (excluding disconnects, pets and friendly NPCs) notifies everyone which ally died
/// and restarts the round after 10 seconds, without any ScriptedEvent polling loop or marker affliction.
/// Surrender Without a Fight is implemented directly for knocked-down Team1 victims attacked by a
/// deep enemy while the <c>surrender_without_fight</c> contract is active. It removes all bleeding
/// directly and hands out handcuffs whenever the victim is downed and not currently wearing them,
/// without granting or checking any CharacterTalent or marker affliction.
/// </summary>
internal static class TalentsTeam1Patch
{
    private const string LogPrefix = "[TalentsTeam1] ";
    private const string LastStandContractId = "no_dealth";
    private const string LastStandTriggeredKey = "dda.contract.no_dealth.triggered";
    private const float LastStandRestartDelay = 10f;
    private const string LastStandRestartDelayText = "10";
    private const string AllPlayersKilledSound = "deep_allplayerkilled";
    private const string LastOnePlayerSound = "deep_lastone_player";
    private const float SoundResetCheckInterval = 1.0f;

    private static readonly Identifier CombatZoneId = "deep_outpost_fight".ToIdentifier();

    private static readonly Identifier ShrapnelResidueId = "Shrapnel_residue".ToIdentifier();
    private static readonly Identifier ExplosionDamageId = "explosiondamage".ToIdentifier();
    private static readonly Identifier SurrenderHandcuffsId = "deep_surrender_without_fight_handcuffs".ToIdentifier();
    private static readonly Identifier BleedingId = AfflictionPrefab.BleedingType;
    private const float RagdollResistance = 0.9f;
    private const float SurrenderInterval = 0.2f;
    private const float SurrenderAttackWindow = 0.5f;
    private const double HandcuffsPendingTimeout = 1.0;
    private const int MaxPooledEntries = 8;

    private sealed class SurrenderEntry
    {
        internal Character? Character;
        internal float CheckElapsed;
        internal float AttackRemaining;
        internal double HandcuffsPendingUntil;
        internal int Generation;
        internal int Token;

        internal void Reset()
        {
            Character = null;
            CheckElapsed = 0f;
            AttackRemaining = 0f;
            HandcuffsPendingUntil = 0d;
            Generation = 0;
            Token++;
        }
    }

    private static readonly List<SurrenderEntry> activeSurrenderEntries = new();
    private static readonly Stack<SurrenderEntry> entryPool = new();
    private static readonly List<Item> heldItemsToDrop = new();
    private static readonly List<InvSlotType> handcuffsSlots = [CharacterInventory.HandSlots];
    private static int activeGeneration;
    private static bool lastStandTriggered;
    private static float lastStandRestartTimer;
    private static bool pendingCombatDeathCheck;
    private static bool lastOneSoundPlayed;
    private static bool allKilledSoundPlayed;
    private static float soundResetCheckTimer;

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
            DebugConsole.ThrowError(LogPrefix + "Character.Kill not found; Last Stand round restart is disabled.");
        }
        else
        {
            harmony.Patch(killTarget,
                prefix: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(CapturePreKillState)),
                finalizer: new HarmonyMethod(typeof(TalentsTeam1Patch), nameof(OnCharacterKilled)));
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

        DebugConsole.NewMessage(LogPrefix + "direct ragdoll resistance, surrender and Last Stand round restart are active.");
#if CLIENT
        Plugin.Network.RegisterHandler<NetworkHeader, Team1SoundPacket>(NetworkHeader.Team1Sound, OnSoundPacket);
#endif
    }

    internal static void Update(float deltaTime)
    {
        if (deltaTime <= 0f || !IsAuthoritySide() || GameMain.GameSession is not { IsRunning: true }) { return; }

        if (pendingCombatDeathCheck)
        {
            pendingCombatDeathCheck = false;
            soundResetCheckTimer = 0f;
            EvaluateCombatZoneDeathSounds(allowPlay: true);
        }
        else if (lastOneSoundPlayed || allKilledSoundPlayed)
        {
            soundResetCheckTimer += deltaTime;
            if (soundResetCheckTimer >= SoundResetCheckInterval)
            {
                soundResetCheckTimer = 0f;
                EvaluateCombatZoneDeathSounds(allowPlay: false);
            }
        }

        if (lastStandTriggered)
        {
            lastStandRestartTimer -= deltaTime;
            if (lastStandRestartTimer <= 0f)
            {
                lastStandTriggered = false;
                lastStandRestartTimer = 0f;
                ContractRuntime.RestartCurrentRound();
                return;
            }
        }

        if (activeSurrenderEntries.Count == 0) { return; }

        for (int i = activeSurrenderEntries.Count - 1; i >= 0; i--)
        {
            SurrenderEntry entry = activeSurrenderEntries[i];
            Character? character = entry.Character;
            if (character is null || character.Removed || character.IsDead || character.TeamID != CharacterTeamType.Team1)
            {
                RemoveEntryAt(i);
                continue;
            }

            float buffDuration = character.GetStatValue(StatTypes.BuffDurationMultiplier);
            float decayScale = buffDuration > -0.99f ? 1f / (1f + buffDuration) : 1f;
            entry.AttackRemaining -= deltaTime * decayScale;
            if (entry.AttackRemaining <= 0f)
            {
                RemoveEntryAt(i);
                continue;
            }

            entry.CheckElapsed += deltaTime;
            if (entry.CheckElapsed < SurrenderInterval) { continue; }
            entry.CheckElapsed = 0f;
            TrySurrender(entry, character);
        }
    }

    internal static void ClearLastStandIfPending()
    {
        lastStandTriggered = false;
        lastStandRestartTimer = 0f;
        pendingCombatDeathCheck = false;
        lastOneSoundPlayed = false;
        allKilledSoundPlayed = false;
        soundResetCheckTimer = 0f;
    }

    internal static void ClearRound()
    {
        activeGeneration++;
        lastStandTriggered = false;
        lastStandRestartTimer = 0f;
        pendingCombatDeathCheck = false;
        lastOneSoundPlayed = false;
        allKilledSoundPlayed = false;
        soundResetCheckTimer = 0f;
        for (int i = 0; i < activeSurrenderEntries.Count; i++)
        {
            ReleaseEntry(activeSurrenderEntries[i]);
        }
        activeSurrenderEntries.Clear();
    }

    internal static void Dispose()
    {
        ClearRound();
        entryPool.Clear();
        heldItemsToDrop.Clear();
    }

    private static void GrantRagdollResistance(CharacterHealth __instance, AfflictionPrefab? afflictionPrefab, ref float __result)
    {
        if (__result >= RagdollResistance) { return; }
        if (afflictionPrefab is null) { return; }

        Character? character = __instance.Character;
        if (character is null || !character.IsRagdolled || character.TeamID != CharacterTeamType.Team1 || character.IsDead || character.Removed) { return; }

        var afflictionId = afflictionPrefab.Identifier;
        if (afflictionId != ShrapnelResidueId && afflictionId != ExplosionDamageId) { return; }

        __result = RagdollResistance;
    }

    private static void CapturePreKillState(Character __instance, out bool __state)
    {
        __state = __instance is { IsDead: false, Removed: false };
    }

    private static void OnCharacterKilled(Character __instance, CauseOfDeathType causeOfDeath, bool __state)
    {
        if (!__state || __instance is null || !__instance.IsDead || __instance.Removed) { return; }
        if (causeOfDeath == CauseOfDeathType.Disconnected) { return; }
        if (!IsAuthoritySide()) { return; }

        if (ShouldCheckCombatZoneDeath(__instance))
        {
            pendingCombatDeathCheck = true;
        }

        if (lastStandTriggered) { return; }
        if (!ContractRuntime.IsContractActive(LastStandContractId)) { return; }
        if (!IsLastStandAlly(__instance)) { return; }

        lastStandTriggered = true;
        lastStandRestartTimer = LastStandRestartDelay;
        BroadcastLastStandTriggered(__instance);
    }

    private static bool ShouldCheckCombatZoneDeath(Character deadCharacter)
    {
        if (deadCharacter.TeamID != CharacterTeamType.Team1 || deadCharacter.IsPet) { return false; }
#if SERVER
        if (GameMain.Server is not { } server) { return false; }
        foreach (Client c in server.ConnectedClients)
        {
            if (c.InGame && c.Character == deadCharacter) { return true; }
        }
        return false;
#else
        return !GameMain.IsMultiplayer && deadCharacter.Info is not null;
#endif
    }

    private static void EvaluateCombatZoneDeathSounds(bool allowPlay)
    {
        if (!IsInCombatZone()) { return; }
        CountPlayers(out int totalPlayers, out int alivePlayers);
        if (totalPlayers <= 0) { return; }

        if (alivePlayers >= 2)
        {
            lastOneSoundPlayed = false;
            allKilledSoundPlayed = false;
            return;
        }
        if (alivePlayers == 1)
        {
            allKilledSoundPlayed = false;
            // 单人游戏不播放 deep_lastone_player；多人模式至少 2 名玩家参与且刚跌至 1 人存活时播放。
            if (allowPlay && GameMain.IsMultiplayer && totalPlayers >= 2 && !lastOneSoundPlayed)
            {
                lastOneSoundPlayed = true;
                BroadcastSound(LastOnePlayerSound);
            }
            return;
        }

        // alivePlayers == 0
        if (allowPlay && !allKilledSoundPlayed)
        {
            allKilledSoundPlayed = true;
            BroadcastSound(AllPlayersKilledSound);
        }
    }

    private static void CountPlayers(out int totalPlayers, out int alivePlayers)
    {
        totalPlayers = 0;
        alivePlayers = 0;
#if SERVER
        if (GameMain.Server is not { } server) { return; }
        foreach (Client c in server.ConnectedClients)
        {
            if (!c.InGame) { continue; }
            if (c.Character is { Removed: false } ch)
            {
                if (ch.TeamID != CharacterTeamType.Team1) { continue; }
                totalPlayers++;
                if (!ch.IsDead) { alivePlayers++; }
            }
            else if (!c.Spectating || (c.CharacterInfo is not null && c.CharacterInfo.TeamID != CharacterTeamType.Team2))
            {
                // 阵亡玩家尸体被清除后仍计入总人数，避免最后一人死亡时误判为无人参与。
                totalPlayers++;
            }
        }
#else
        if (GameMain.IsMultiplayer) { return; }
        foreach (Character ch in GameSession.GetSessionCrewCharacters(CharacterType.Player))
        {
            if (ch is null || ch.TeamID != CharacterTeamType.Team1 || ch.IsPet) { continue; }
            totalPlayers++;
            if (!ch.Removed && !ch.IsDead) { alivePlayers++; }
        }
#endif
    }

    private static bool IsInCombatZone()
    {
        if (Level.Loaded is not { } level || level.Type != LevelData.LevelType.Outpost)
        {
            return false;
        }

        if (GameMain.GameSession?.Campaign is { } campaign)
        {
            return campaign.Map?.CurrentLocation?.Type?.Identifier == CombatZoneId ||
                   level.StartLocation?.Type?.Identifier == CombatZoneId;
        }

        if (level.StartLocation?.Type?.Identifier == CombatZoneId)
        {
            return true;
        }

        if (GameMain.GameSession?.Missions is { } missions)
        {
            foreach (Mission mission in missions)
            {
                if (mission?.Prefab?.Tags.Contains(CombatZoneId) == true)
                {
                    return true;
                }
            }
        }

        return false;
    }

    private static void BroadcastSound(string soundTag)
    {
        if (string.IsNullOrEmpty(soundTag)) { return; }
#if SERVER
        Plugin.Network.Broadcast(NetworkHeader.Team1Sound, new Team1SoundPacket(soundTag));
#else
        SoundPlayer.GetSound(soundTag)?.Play();
#endif
    }

#if CLIENT
    private static void OnSoundPacket(Team1SoundPacket packet)
    {
        if (string.IsNullOrEmpty(packet.SoundTag)) { return; }
        SoundPlayer.GetSound(packet.SoundTag)?.Play();
    }
#endif

    private static bool IsLastStandAlly(Character character)
        => character.Info is not null && !character.IsPet && character.TeamID == CharacterTeamType.Team1 &&
           !ContractCrewEffects.IsContractExempt(character);

    private static void BroadcastLastStandTriggered(Character deadCharacter)
    {
        string rawName = !string.IsNullOrWhiteSpace(deadCharacter.Info?.Name)
            ? deadCharacter.Info.Name
            : deadCharacter.Name;
        ContractRuntime.BroadcastRoundAlert(
            LastStandTriggeredKey,
            ("[name]", rawName),
            ("[seconds]", LastStandRestartDelayText));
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
        if (!ContractEnemyEffects.IsSurrenderActive || !ContractEnemyEffects.IsDeepEnemy(attacker)) { return; }

        for (int i = 0; i < activeSurrenderEntries.Count; i++)
        {
            SurrenderEntry existing = activeSurrenderEntries[i];
            if (existing.Character == __instance)
            {
                existing.AttackRemaining = SurrenderAttackWindow;
                return;
            }
        }

        SurrenderEntry entry = entryPool.Count > 0 ? entryPool.Pop() : new SurrenderEntry();
        entry.Character = __instance;
        entry.CheckElapsed = 0f;
        entry.AttackRemaining = SurrenderAttackWindow;
        entry.HandcuffsPendingUntil = 0d;
        entry.Generation = activeGeneration;
        activeSurrenderEntries.Add(entry);
    }

    private static void RemoveEntryAt(int index)
    {
        int lastIndex = activeSurrenderEntries.Count - 1;
        SurrenderEntry removed = activeSurrenderEntries[index];
        if (index != lastIndex)
        {
            activeSurrenderEntries[index] = activeSurrenderEntries[lastIndex];
        }
        activeSurrenderEntries.RemoveAt(lastIndex);
        ReleaseEntry(removed);
    }

    private static void ReleaseEntry(SurrenderEntry entry)
    {
        entry.Reset();
        if (entryPool.Count < MaxPooledEntries)
        {
            entryPool.Push(entry);
        }
    }

    private static void TrySurrender(SurrenderEntry entry, Character character)
    {
        if (character.CharacterHealth is not { } health || health.Vitality > 0f) { return; }
        if (!character.IsRagdolled && character.Stun <= 0f && !character.IsIncapacitated) { return; }
        if (ContractEnemyEffects.IsDeepEnemy(character)) { return; }

        ClearBleeding(health);
        IssueSurrenderHandcuffs(entry, character);
    }

    private static void ClearBleeding(CharacterHealth health)
    {
        health.RemoveAfflictions(static affliction =>
            affliction.Prefab.Identifier == BleedingId || affliction.Prefab.AfflictionType == BleedingId);
    }

    private static void IssueSurrenderHandcuffs(SurrenderEntry entry, Character character)
    {
        if (character.Inventory is not { } inventory || Entity.Spawner is not { } spawner) { return; }
        if (IsWearingSurrenderHandcuffs(character)) { return; }

        double now = Timing.TotalTime;
        if (now < entry.HandcuffsPendingUntil) { return; }
        if (!ItemPrefab.Prefabs.TryGet(SurrenderHandcuffsId, out ItemPrefab? prefab) || prefab is null) { return; }

        // CharacterInventory.TryPutItemWithAutoEquipCheck cannot swap out occupied HandSlots
        // (FindLimbSlot(RightHand | LeftHand) returns -1), and deep_surrender_without_fight_handcuffs
        // only fits in RightHand+LeftHand. Drop held items first so both spawn and equip succeed.
        DropHeldItems(character, inventory);
        // EntitySpawner skips onSpawned when spawnIfInventoryFull is false and the inventory looks full.
        if (!inventory.CanProbablyBePut(prefab)) { return; }

        int generation = entry.Generation;
        int token = entry.Token;
        entry.HandcuffsPendingUntil = now + HandcuffsPendingTimeout;
        spawner.AddItemToSpawnQueue(prefab, inventory, spawnIfInventoryFull: false, onSpawned: handcuffs =>
        {
            if (entry.Generation == generation && entry.Token == token && entry.Character == character)
            {
                entry.HandcuffsPendingUntil = 0d;
            }
            if (character.Removed || inventory.Owner != character) { return; }
            if (inventory.IsInLimbSlot(handcuffs, CharacterInventory.HandSlots)) { return; }
            DropHeldItems(character, inventory);
            inventory.TryPutItemWithAutoEquipCheck(handcuffs, character, handcuffsSlots);
        });
    }

    private static void DropHeldItems(Character character, CharacterInventory inventory)
    {
        heldItemsToDrop.Clear();
        try
        {
            CollectHeldItems(inventory, InvSlotType.RightHand);
            CollectHeldItems(inventory, InvSlotType.LeftHand);

            for (int i = 0; i < heldItemsToDrop.Count; i++)
            {
                Item item = heldItemsToDrop[i];
                if (item.ParentInventory == inventory)
                {
                    item.Drop(character, createNetworkEvent: true);
                }
            }
        }
        finally
        {
            heldItemsToDrop.Clear();
        }
    }

    private static void CollectHeldItems(CharacterInventory inventory, InvSlotType slot)
    {
        foreach (Item item in inventory.GetItemsInLimbSlot(slot))
        {
            if (item.Prefab.Identifier == SurrenderHandcuffsId || item.IsStuckInHandSlot) { continue; }
            if (!heldItemsToDrop.Contains(item))
            {
                heldItemsToDrop.Add(item);
            }
        }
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
