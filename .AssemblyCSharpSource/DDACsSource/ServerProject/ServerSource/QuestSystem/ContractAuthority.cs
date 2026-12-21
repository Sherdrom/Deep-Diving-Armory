using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

public static partial class ContractRuntime
{
    private static readonly Identifier KeycardId = KeycardIdentifier.ToIdentifier();

    private static readonly Identifier WeaponHolderId = "deep_balance_contract_weaponholder".ToIdentifier();

    private static readonly Identifier RelayComponentId = "deep_relaycomponent".ToIdentifier();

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
            ? c.IsOnPlayerTeam && !c.IsDead && !c.Removed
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

        var terminal = Entity.FindEntityByID(req.TerminalId) as Item;
        if (!InTerminalReach(actor, terminal))
        {
            reasonKey = "denied_distance";
            return false;
        }

        var action = (ContractAction)req.Action;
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
            State.Confirmed.Clear();
            State.ActiveEvents.Clear();
            foreach (var (def, eventId) in accepted)
            {
                State.Confirmed.Add(def.Id);
                if (eventId.Length > 0)
                {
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
