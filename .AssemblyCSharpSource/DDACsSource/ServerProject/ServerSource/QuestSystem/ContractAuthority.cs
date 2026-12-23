using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

public static partial class ContractRuntime
{
    private static readonly Identifier KeycardId = KeycardIdentifier.ToIdentifier();

    private static readonly Identifier WeaponHolderId = "deep_balance_contract_weaponholder".ToIdentifier();

    private static readonly Identifier RelayComponentId = "deep_relaycomponent".ToIdentifier();
    private static readonly Identifier LightTag = "light".ToIdentifier();
    private const string DrawACircleContractId = "draw_a_circle";
    private const string MapNightContractId = "map_night";
    private const string EternalHuntPrefix = "deep_contract_eternal_hunt_";

    private static ScriptedEvent? trackedExtraEvent;
    private static int trackedExtraLastSpawnIndex = -1;
    private static readonly HashSet<Identifier> trackedExtraTargetTags = new();
    private static readonly List<Character> trackedExtraEnemies = new();
    private static readonly HashSet<Character> trackedExtraEnemySet = new();
    private static readonly List<(Item Item, bool Invulnerable, Rectangle Window)> savedDrawACircleDoors = new();
    private static readonly List<(LightComponent Light, bool IsOn)> savedMapNightLights = new();

    static partial void ClearAuthorityState()
    {
        trackedExtraEvent = null;
        trackedExtraLastSpawnIndex = -1;
        trackedExtraTargetTags.Clear();
        trackedExtraEnemies.Clear();
        trackedExtraEnemySet.Clear();
        savedDrawACircleDoors.Clear();
        savedMapNightLights.Clear();
    }

    private static void TryRemoveLegacyContractCards()
    {
        if (cleanedLegacyCards || Entity.Spawner is not { } spawner) { return; }
        cleanedLegacyCards = true;
        foreach (var item in Item.ItemList)
        {
            if (item.Removed || item.IdFreed || item.IsInRemoveQueue) { continue; }
            var id = item.Prefab.Identifier;
            if (id == WeaponHolderId) { continue; }
            string value = id.Value;
            if (value.StartsWith("deep_balance_contract_", StringComparison.OrdinalIgnoreCase) ||
                value.StartsWith("deep_map_debuff_", StringComparison.OrdinalIgnoreCase))
            {
                spawner.AddEntityToRemoveQueue(item);
            }
        }
    }

    private static bool IsUsableKeycard(Item item)
    {
        if (item.Removed || item.IdFreed || item.IsInRemoveQueue || item.Condition <= 0f) { return false; }
        if (item.Prefab.Identifier != KeycardId) { return false; }
        var owner = item.GetRootInventoryOwner();
        return owner is Character c
            ? c.IsOnPlayerTeam && !c.IsDead && !c.Removed && !c.DisabledByEvent
            : owner != null && owner.Submarine != null && owner.Submarine == Submarine.MainSub;
    }

    private static bool RefreshKeycardState()
    {
        bool found = false;
        foreach (var item in Item.ItemList)
        {
            if (IsUsableKeycard(item))
            {
                found = true;
                break;
            }
        }
        if (found == State.HasKeycard) { return false; }
        State.HasKeycard = found;
        return true;
    }

    private static Item? FindKeycardForClaim(Character actor)
    {
        Item? fallback = null;
        foreach (var item in Item.ItemList)
        {
            if (!IsUsableKeycard(item)) { continue; }
            if (item.GetRootInventoryOwner() == actor) { return item; }
            fallback ??= item;
        }
        return fallback;
    }

    private static bool CanManageExtraEnemies(Client? sender)
    {
#if SERVER
        if (sender == null) { return false; }
        return (GameMain.Server?.OwnerConnection != null && sender.Connection == GameMain.Server.OwnerConnection) ||
            sender.HasPermission(ClientPermissions.ManageSettings) ||
            sender.HasPermission(ClientPermissions.All);
#else
        return GameMain.IsSingleplayer;
#endif
    }

    private static void SnapshotDrawACircleDoors()
    {
        savedDrawACircleDoors.Clear();
        foreach (var item in Item.ItemList)
        {
            if (item == null || item.Removed || item.IdFreed || item.Submarine == null) { continue; }
            if (item.Submarine.Info?.Type != SubmarineType.Outpost) { continue; }
            if (!IsDrawACircleDoorId(item.Prefab.Identifier)) { continue; }
            Rectangle window = item.GetComponent<Door>()?.Window ?? Rectangle.Empty;
            savedDrawACircleDoors.Add((item, item.InvulnerableToDamage, window));
        }
    }

    private static void SnapshotMapNightLights()
    {
        savedMapNightLights.Clear();
        foreach (var item in Item.ItemList)
        {
            if (item == null || item.Removed || item.IdFreed || item.Submarine == null) { continue; }
            if (item.Submarine.Info?.Type != SubmarineType.Outpost) { continue; }
            if (!item.HasTag(LightTag)) { continue; }
            if (item.GetComponent<LightComponent>() is { } light)
            {
                savedMapNightLights.Add((light, light.IsOn));
            }
        }
    }

    private static void RestoreContractEnvironment()
    {
        for (int i = 0; i < savedDrawACircleDoors.Count; i++)
        {
            var (item, invulnerable, window) = savedDrawACircleDoors[i];
            if (item == null || item.Removed || item.IdFreed) { continue; }
            item.InvulnerableToDamage = invulnerable;
            if (item.GetComponent<Door>() is { } door)
            {
                door.Window = window;
                if (door.LinkedGap != null)
                {
                    door.LinkedGap.PassAmbientLight = window != Rectangle.Empty;
                }
            }
        }
        savedDrawACircleDoors.Clear();

        for (int i = 0; i < savedMapNightLights.Count; i++)
        {
            var (light, isOn) = savedMapNightLights[i];
            if (light?.Item == null || light.Item.Removed || light.Item.IdFreed) { continue; }
            light.IsOn = isOn;
#if SERVER
            light.Item.CreateServerEvent(light);
#endif
        }
        savedMapNightLights.Clear();
    }

    private static void StopActiveContractEvents()
    {
        if (GameMain.GameSession?.EventManager is not { } manager) { return; }
        var toStop = new HashSet<Identifier>();
        foreach (string eventId in State.ActiveEvents.Values)
        {
            if (!string.IsNullOrEmpty(eventId))
            {
                toStop.Add(eventId.ToIdentifier());
            }
        }
        var active = manager.ActiveEvents.ToArray();
        foreach (Event ev in active)
        {
            if (ev == null || ev.IsFinished || ev.Prefab == null) { continue; }
            Identifier id = ev.Prefab.Identifier;
            if (toStop.Contains(id) || id.Value.StartsWith(EternalHuntPrefix, StringComparison.OrdinalIgnoreCase))
            {
                ev.Finish();
            }
        }
    }

    private static void ClearActiveContractEffects()
    {
        if (State.EffectsCleared) { return; }
        State.EffectsCleared = true;
        State.BlitzkriegDeadline = -1f;
        blitzkriegOvertimeAnnounced = false;
        blitzkriegRestartRequested = false;
        TalentsTeam1.TalentsTeam1Patch.ClearLastStandIfPending();
        StopActiveContractEvents();
        RestoreContractEnvironment();
        ContractRestrictions.RebuildActive();
        ContractCrewEffects.RebuildActive();
        ContractEnemyEffects.RebuildActive();
    }

    private static bool TryUnlockExtraReinforcements(GameSession session)
    {
        if (State.ExtraState != ExtraReinforceState.Locked) { return false; }
        bool unlocked = State.HasKeycard || State.Claimed;
        if (!unlocked && session.EventManager is { } manager &&
            Rules.TryFindExtraReinforcement(State.Missions, out var reinforce) &&
            reinforce != null && !string.IsNullOrEmpty(reinforce.EndEvent))
        {
            Identifier endId = reinforce.EndEvent.ToIdentifier();
            if (manager.FinishedEvents.Any(e => e?.Prefab?.Identifier == endId))
            {
                unlocked = true;
            }
        }
        if (!unlocked) { return false; }
        State.ExtraState = ExtraReinforceState.Available;
        return true;
    }

    private static bool UpdateExtraReinforcements(GameSession session)
    {
        if (State.ExtraState != ExtraReinforceState.Summoned) { return false; }

        if (trackedExtraEvent == null) { return false; }

        foreach (Identifier tag in trackedExtraTargetTags)
        {
            if (!trackedExtraEvent.Targets.TryGetValue(tag, out var list)) { continue; }
            foreach (var entity in list)
            {
                if (entity is Character c && !c.IsOnPlayerTeam && trackedExtraEnemySet.Add(c))
                {
                    trackedExtraEnemies.Add(c);
                }
            }
        }

        int spawned = trackedExtraEnemies.Count;
        int alive = 0;
        for (int i = 0; i < trackedExtraEnemies.Count; i++)
        {
            Character c = trackedExtraEnemies[i];
            if (c != null && !c.Removed && !c.IsDead)
            {
                alive++;
            }
        }

        // Wait until every SpawnAction has actually run (or the event finished after spawning at least one enemy).
        // Never treat a queued/missing event or 0-spawn event as "all extra enemies killed".
        bool spawnActionsDone = trackedExtraLastSpawnIndex >= 0 &&
            (trackedExtraEvent.CurrentActionIndex > trackedExtraLastSpawnIndex ||
             (trackedExtraEvent.IsFinished && spawned > 0));

        bool changed = spawned != State.ExtraSpawned || alive != State.ExtraAlive;
        State.ExtraSpawned = spawned;
        State.ExtraAlive = alive;
        if (spawned > State.ExtraTotal)
        {
            State.ExtraTotal = spawned;
            changed = true;
        }

        if (spawnActionsDone && alive == 0 && spawned > 0)
        {
            State.ExtraState = ExtraReinforceState.Cleared;
            ClearActiveContractEffects();
            trackedExtraEvent = null;
            trackedExtraLastSpawnIndex = -1;
            trackedExtraTargetTags.Clear();
            BroadcastRoundAlert("dda.contract.ui.extra_notice_cleared", showScreenAlert: false);
            return true;
        }

        return changed;
    }

    private static bool TriggerExtraReinforcementEvent(string eventId)
    {
        if (string.IsNullOrEmpty(eventId) || GameMain.GameSession?.EventManager is not { } manager) { return false; }
        EventPrefab? prefab = EventPrefab.FindEventPrefab(eventId.ToIdentifier(), Identifier.Empty, Plugin.Package);
        if (prefab == null) { return false; }

        Event? created = prefab.CreateInstance(manager.RandomSeed);
        if (created is not ScriptedEvent started) { return false; }

        int lastSpawnIndex = -1;
        var spawnTags = new HashSet<Identifier>();
        for (int i = 0; i < started.Actions.Count; i++)
        {
            if (started.Actions[i] is SpawnAction spawnAction)
            {
                lastSpawnIndex = i;
                if (!spawnAction.TargetTag.IsEmpty)
                {
                    spawnTags.Add(spawnAction.TargetTag);
                }
            }
        }
        if (lastSpawnIndex < 0)
        {
            DebugConsole.AddWarning($"[DDA] Extra reinforcement event '{eventId}' contains no SpawnAction.");
            return false;
        }

        // Vanilla EventManager.TryTriggerEvent enqueues onto QueuedEvents (not ActiveEvents).
        // Enqueue the exact instance we created so tracking never misses it before the next update tick.
        manager.QueuedEvents.Enqueue(started);

        trackedExtraEvent = started;
        trackedExtraLastSpawnIndex = lastSpawnIndex;
        trackedExtraTargetTags.Clear();
        foreach (Identifier tag in spawnTags) { trackedExtraTargetTags.Add(tag); }
        trackedExtraEnemies.Clear();
        trackedExtraEnemySet.Clear();
        return true;
    }

    private static bool CanSelectContracts(Client? sender)
    {
        if (!HostAdminOnlySetting) { return true; }
#if SERVER
        if (sender == null) { return false; }
        return (GameMain.Server?.OwnerConnection != null && sender.Connection == GameMain.Server.OwnerConnection) ||
            sender.HasPermission(ClientPermissions.ManageSettings) ||
            sender.HasPermission(ClientPermissions.All);
#else
        return GameMain.IsSingleplayer;
#endif
    }

    private static bool TriggerContractEvent(string eventId)
    {
        if (string.IsNullOrEmpty(eventId) || GameMain.GameSession?.EventManager is not { } manager) { return false; }
        return manager.TryTriggerEvent(eventId.ToIdentifier(), Identifier.Empty, Plugin.Package);
    }

    private static void OpenContractRelays(Submarine? outpost)
    {
        foreach (var item in Item.ItemList)
        {
            if (item.Removed || item.IdFreed || item.IsInRemoveQueue) { continue; }
            if (item.Prefab.Identifier != RelayComponentId) { continue; }
            if (outpost != null && item.Submarine != outpost) { continue; }
            if (item.GetComponent<RelayComponent>() is { IsOn: false } relay)
            {
                relay.SetState(true, isNetworkMessage: false);
            }
        }
    }

    private static bool TryStoreInContainer(Item containerItem, Character actor, Item reward)
    {
        if (containerItem.Removed || containerItem.OwnInventory is not { } inv) { return false; }
        if (containerItem.GetComponent<ItemContainer>() is not { DrawInventory: true, AllowDragAndDrop: true }) { return false; }
        foreach (var comp in containerItem.Components)
        {
            if (comp.GetType().Name.EndsWith("RangedWeapon", StringComparison.OrdinalIgnoreCase)) { return false; }
        }
        return inv.TryPutItem(reward, user: actor, allowedSlots: reward.AllowedSlots, createNetworkEvent: true);
    }

    private static void TryStoreRewardItem(Character actor, Item reward)
    {
        if (reward == null || reward.Removed || reward.ParentInventory != null) { return; }
        if (actor == null || actor.Removed || actor.IsDead || actor.Inventory is not { } inventory) { return; }

        var seen = new HashSet<Item>();

        // 1. Prefer worn backpacks (Bag slot) first.
        for (int i = 0; i < inventory.Capacity; i++)
        {
            if (!inventory.SlotTypes[i].HasFlag(InvSlotType.Bag)) { continue; }
            if (inventory.GetItemAt(i) is { } bag && seen.Add(bag) && TryStoreInContainer(bag, actor, reward))
            {
                return;
            }
        }

        // 2. Then other equipped storage containers (e.g. chest rig/uniform pockets, toolbelts).
        for (int i = 0; i < inventory.Capacity; i++)
        {
            if (inventory.SlotTypes[i] == InvSlotType.Any) { continue; }
            if (inventory.GetItemAt(i) is { } worn && seen.Add(worn) && TryStoreInContainer(worn, actor, reward))
            {
                return;
            }
        }

        // 3. Then portable storage containers carried in Any slots.
        for (int i = 0; i < inventory.Capacity; i++)
        {
            if (inventory.SlotTypes[i] != InvSlotType.Any) { continue; }
            if (inventory.GetItemAt(i) is { } carried && seen.Add(carried) && TryStoreInContainer(carried, actor, reward))
            {
                return;
            }
        }

        // 4. Fallback to remaining allowed character slots (e.g. free hands) before leaving on the floor.
        inventory.TryPutItem(reward, user: actor, allowedSlots: reward.AllowedSlots, createNetworkEvent: true);
    }

    internal static bool Handle(ContractRequest req, Character? actor, out string reasonKey, Client? sender = null)
    {
        reasonKey = "denied";
        if (!Authority || !inRound || GameMain.GameSession is not { IsRunning: true }) { return false; }
        if (actor is not { IsDead: false, Removed: false, IsOnPlayerTeam: true, IsIncapacitated: false }) { return false; }
        if (string.IsNullOrEmpty(Round) || req.Round != Round || req.Revision != Revision) { return false; }

        var action = (ContractAction)req.Action;
        if (action is ContractAction.SummonExtra or ContractAction.AbandonExtra)
        {
            if (!CanManageExtraEnemies(sender))
            {
                reasonKey = "denied_extra_permission";
                return false;
            }
            if (State.ExtraState != ExtraReinforceState.Available)
            {
                reasonKey = "denied_extra_state";
                return false;
            }
            if (action == ContractAction.SummonExtra)
            {
                if (string.IsNullOrEmpty(State.ExtraEventId) || !TriggerExtraReinforcementEvent(State.ExtraEventId))
                {
                    reasonKey = "denied_extra_event";
                    return false;
                }
                State.ExtraState = ExtraReinforceState.Summoned;
                State.ExtraAlive = 0;
                State.ExtraSpawned = 0;
                State.ExtraTotal = Math.Max(State.ExtraTotal, CountExtraSpawnActions(State.ExtraEventId));
                Revision++;
                Publish();
                BroadcastRoundAlert("dda.contract.ui.extra_notice_summoned", showScreenAlert: false);
                reasonKey = "";
                return true;
            }
            else
            {
                State.ExtraState = ExtraReinforceState.Abandoned;
                ClearActiveContractEffects();
                Revision++;
                Publish();
                BroadcastRoundAlert("dda.contract.ui.extra_notice_abandoned", showScreenAlert: false);
                reasonKey = "";
                return true;
            }
        }

        var terminal = Entity.FindEntityByID(req.TerminalId) as Item;
        if (!InTerminalReach(actor, terminal))
        {
            reasonKey = "denied_distance";
            return false;
        }

        if (action == ContractAction.Confirm)
        {
            if (State.Locked)
            {
                reasonKey = "denied_locked";
                return false;
            }
            if (!CanSelectContracts(sender))
            {
                reasonKey = "denied_permission";
                return false;
            }

            var accepted = new List<(ContractDef Def, string EventId)>();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            string rawCsv = req.SelectedCsv ?? string.Empty;
            if (rawCsv.Length > 0)
            {
                foreach (string part in rawCsv.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
                {
                    if (!seen.Add(part)) { continue; }
                    if (!Rules.Contracts.TryGetValue(part, out var def)) { continue; }
                    if (!Rules.TryResolveEvent(def, State.Missions, out string eventId, out _)) { continue; }
                    accepted.Add((def, eventId));
                }
            }

            State.Locked = true;
            State.EffectsCleared = false;
            State.Confirmed.Clear();
            State.ActiveEvents.Clear();
            foreach (var (def, eventId) in accepted)
            {
                State.Confirmed.Add(def.Id);
                if (eventId.Length > 0)
                {
                    if (def.Id.Equals(DrawACircleContractId, StringComparison.OrdinalIgnoreCase))
                    {
                        SnapshotDrawACircleDoors();
                    }
                    else if (def.Id.Equals(MapNightContractId, StringComparison.OrdinalIgnoreCase))
                    {
                        SnapshotMapNightLights();
                    }
                    State.ActiveEvents[def.Id] = eventId;
                    TriggerContractEvent(eventId);
                }
            }
            State.BlitzkriegDeadline = State.Confirmed.Contains(BlitzkriegContractId)
                ? (GameMain.GameSession?.RoundDuration ?? 0f) + BlitzkriegDurationSeconds
                : -1f;
            ContractRestrictions.RebuildActive();
            ContractCrewEffects.RebuildActive();
            ContractEnemyEffects.RebuildActive();
            ContractRestrictions.EnforceOnPlayerTeam();
            OpenContractRelays(terminal?.Submarine);
            RefreshKeycardState();
            Revision++;
            Publish();
            reasonKey = "";
            return true;
        }

        if (action == ContractAction.Claim)
        {
            if (!State.Locked) { return false; }
            if (State.Claimed)
            {
                reasonKey = "denied_claimed";
                return false;
            }
            var spawner = Entity.Spawner;
            if (spawner == null || actor.Inventory == null) { return false; }

            var rewards = Rules.AggregateRewards(State.Confirmed);
            if (rewards.Count == 0)
            {
                reasonKey = "denied_empty";
                return false;
            }

            var resolved = new List<(ItemPrefab Prefab, int Count)>(rewards.Count);
            foreach (var (itemId, count) in rewards)
            {
                if (ItemPrefab.FindByIdentifier(itemId.ToIdentifier()) is not ItemPrefab prefab)
                {
                    DebugConsole.ThrowError($"[DDA] Contract reward item not found: {itemId}");
                    return false;
                }
                resolved.Add((prefab, count));
            }

            var keycard = FindKeycardForClaim(actor);
            if (keycard == null)
            {
                RefreshKeycardState();
                reasonKey = "denied_keycard";
                return false;
            }

            spawner.AddEntityToRemoveQueue(keycard);
            if (!keycard.IsInRemoveQueue)
            {
                reasonKey = "denied_keycard";
                return false;
            }

            foreach (var (prefab, count) in resolved)
            {
                for (int i = 0; i < count; i++)
                {
                    spawner.AddItemToSpawnQueue(
                        prefab,
                        actor.Inventory,
                        onSpawned: item => TryStoreRewardItem(actor, item),
                        spawnIfInventoryFull: true,
                        slot: InvSlotType.Any);
                }
            }

            State.Claimed = true;
            RefreshKeycardState();
            Revision++;
            Publish();
            reasonKey = "";
            return true;
        }

        return false;
    }

    internal static void ApplyHostAdminOnlySetting(bool enabled, Client? sender = null)
    {
#if SERVER
        if (sender != null &&
            !(GameMain.Server?.OwnerConnection != null && sender.Connection == GameMain.Server.OwnerConnection) &&
            !sender.HasPermission(ClientPermissions.ManageSettings) &&
            !sender.HasPermission(ClientPermissions.All))
        {
            return;
        }
#endif
        if (HostAdminOnlySetting == enabled) { return; }
        HostAdminOnlySetting = enabled;
        if (inRound)
        {
            Revision++;
            Publish();
        }
    }
}
