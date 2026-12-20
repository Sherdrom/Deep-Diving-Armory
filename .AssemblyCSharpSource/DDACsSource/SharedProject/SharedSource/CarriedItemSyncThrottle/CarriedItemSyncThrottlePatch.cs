using Barotrauma.Items.Components;

namespace CarriedItemSyncThrottle;

/// <summary>
/// Throttles the per-frame rigid-body sync of carried items. Ported from
/// Lua/Scripts/PeachTechnology/CarriedItemSyncThrottle.lua.
///
/// Path A (items directly in a character inventory): Character.Update re-syncs every disabled-body
/// inventory item to the moving character. The prefix only blocks calls made from inside that loop:
/// the Character.Update prefix marks the character being updated, and the same-frame stamp picks the
/// calls whose inventory owner is that character. Firing resets, event-driven repositioning and
/// holdable-follow calls run in other stacks and keep the vanilla behaviour.
///
/// Path B (items inside containers): ItemContainer repositions contained items every frame when the
/// container sits in a character inventory and the character moves. Opaque containers with a disabled
/// body are frozen outright; handheld and world containers (enabled body) stay realtime, and nested
/// containers follow a same-frame pass of their direct parent, so a held gun -> magazine -> round chain
/// keeps exact transforms (firing reads the round body rotation and position).
///
/// Both paths share one 0.25 s window per owner id: every call of the frame that opens the window
/// passes, later frames are skipped until the next window. No per-item state is cached, so taking an
/// item out or dropping it is correct on the very next frame.
/// </summary>
internal static class CarriedItemSyncThrottlePatch
{
    private const string LogPrefix = "[CarriedItemSyncThrottle] ";

    private static readonly Dictionary<ushort, double> WindowOpenTimes = new();
    private static readonly Dictionary<ushort, double> PassStamps = new();
    private static readonly List<ushort> PruneBuffer = new();

    private static double _nextPruneTime;
    private static bool _inCharacterUpdate;
    private static ushort _updatingCharacterId;
    private static double _updateStamp = double.NegativeInfinity;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? setTransform = AccessTools.DeclaredMethod(typeof(Item), "SetTransform",
            [typeof(Vector2), typeof(float), typeof(bool), typeof(bool), typeof(Submarine)]);
        if (setTransform is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Item.SetTransform not found; carried item sync throttle is disabled.");
        }
        else
        {
            harmony.Patch(setTransform,
                prefix: new HarmonyMethod(typeof(CarriedItemSyncThrottlePatch), nameof(ThrottleCarriedItemTransform)));
        }

        MethodInfo? positionsIfNeeded = AccessTools.DeclaredMethod(typeof(ItemContainer), "SetContainedItemPositionsIfNeeded");
        if (positionsIfNeeded is null)
        {
            DebugConsole.ThrowError(LogPrefix +
                "ItemContainer.SetContainedItemPositionsIfNeeded not found; opaque container freeze is disabled.");
        }
        else
        {
            harmony.Patch(positionsIfNeeded,
                prefix: new HarmonyMethod(typeof(CarriedItemSyncThrottlePatch), nameof(FreezeOpaqueCarriedContainer)));
        }

        MethodInfo? positions = AccessTools.DeclaredMethod(typeof(ItemContainer), "SetContainedItemPositions");
        if (positions is null)
        {
            DebugConsole.ThrowError(LogPrefix + "ItemContainer.SetContainedItemPositions not found; contained item throttle is disabled.");
        }
        else
        {
            harmony.Patch(positions,
                prefix: new HarmonyMethod(typeof(CarriedItemSyncThrottlePatch), nameof(ThrottleContainedItemPositions)));
        }

        MethodInfo? characterUpdate = AccessTools.DeclaredMethod(typeof(Character), "Update", [typeof(float), typeof(Camera)]);
        if (characterUpdate is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.Update not found; the carried item loop keeps vanilla cost.");
        }
        else
        {
            harmony.Patch(characterUpdate,
                prefix: new HarmonyMethod(typeof(CarriedItemSyncThrottlePatch), nameof(MarkCharacterUpdate)),
                finalizer: new HarmonyMethod(typeof(CarriedItemSyncThrottlePatch), nameof(UnmarkCharacterUpdate)));
        }

        if (setTransform is null && positionsIfNeeded is null && positions is null && characterUpdate is null) { return; }
        DebugConsole.NewMessage(LogPrefix +
            "carried item position sync is throttled to one frame per 0.25 s; handheld containers stay realtime.");
    }

    internal static void Clear()
    {
        WindowOpenTimes.Clear();
        PassStamps.Clear();
        PruneBuffer.Clear();
        _nextPruneTime = 0;
        _inCharacterUpdate = false;
        _updatingCharacterId = 0;
        _updateStamp = double.NegativeInfinity;
    }

    // ---- Path A: vanilla Character.Update inventory loop ----

    private static void MarkCharacterUpdate(Character __instance)
    {
        _inCharacterUpdate = true;
        _updatingCharacterId = __instance.ID;
        _updateStamp = Timing.TotalTime;
    }

    private static Exception? UnmarkCharacterUpdate(Exception? __exception)
    {
        _inCharacterUpdate = false;
        return __exception;
    }

    private static bool ThrottleCarriedItemTransform(Item __instance)
    {
        // Most calls come from world items or items with an enabled body: keep the vanilla path.
        Inventory? inventory = __instance.ParentInventory;
        if (inventory is null) { return true; }
        PhysicsBody? body = __instance.body;
        if (body is null || body.Enabled) { return true; }

        Entity? owner = inventory.Owner;
        if (owner is null) { return true; }

        double now = Timing.TotalTime;
        // Only the inventory loop of the character currently being updated is throttled. Projectile resets
        // and event-driven repositioning happen in another stack, and the stale stamp lets them pass.
        if (!_inCharacterUpdate || owner.ID != _updatingCharacterId || _updateStamp != now) { return true; }

        return AllowOrOpenWindow(owner.ID, now);
    }

    // ---- Path B: ItemContainer contained item sync ----

    private static bool FreezeOpaqueCarriedContainer(ItemContainer __instance)
    {
        Item? container = __instance.Item;
        if (container is null) { return true; }

        // Handheld or world containers (enabled body) keep the vanilla threshold check; the sync itself is
        // routed by ThrottleContainedItemPositions.
        PhysicsBody? body = container.body;
        if (body is not null && body.Enabled) { return true; }

        // Visible contents would freeze on screen, so transparent containers keep the window throttle.
        return !__instance.HideItems;
    }

    private static bool ThrottleContainedItemPositions(ItemContainer __instance)
    {
        Item? container = __instance.Item;
        if (container is null) { return true; }

        // Whitelisted containers never move their contents; nested ones are reached through the same entry.
        if (CarriedItemSyncThrottleRules.IsWhitelisted(container)) { return false; }

        double now = Timing.TotalTime;
        PhysicsBody? body = container.body;
        if (body is null || body.Enabled)
        {
            // Realtime sync (handheld/world container): stamp the frame so nested containers follow it.
            // Skip stamping static submarine containers (no physics body and not inside any inventory).
            if (body is not null || container.ParentInventory is not null)
            {
                PassStamps[container.ID] = now;
            }
            return true;
        }

        Inventory? inventory = container.ParentInventory;
        if (inventory is null) { return true; }
        Entity? owner = inventory.Owner;
        if (owner is null) { return true; }

        // Nested containers are only synced from their parent's sync stack: follow the parent's same-frame pass.
        if (PassStamps.TryGetValue(owner.ID, out double parentStamp) && parentStamp == now)
        {
            PassStamps[container.ID] = now;
            return true;
        }

        if (!AllowOrOpenWindow(owner.ID, now)) { return false; }
        PassStamps[container.ID] = now;
        return true;
    }

    // ---- Shared window state ----

    private static bool AllowOrOpenWindow(ushort stateKey, double now)
    {
        PruneIfNeeded(now);

        if (WindowOpenTimes.TryGetValue(stateKey, out double lastOpen))
        {
            if (now == lastOpen) { return true; }
            if (now > lastOpen && now - lastOpen < CarriedItemSyncThrottleRules.SyncInterval) { return false; }
        }

        // No entry, the interval elapsed, or the clock went backwards: open a new window.
        WindowOpenTimes[stateKey] = now;
        return true;
    }

    private static void PruneIfNeeded(double now)
    {
        if (now < _nextPruneTime) { return; }
        _nextPruneTime = now + CarriedItemSyncThrottleRules.StatePruneInterval;
        Prune(WindowOpenTimes, now);
        Prune(PassStamps, now);
    }

    private static void Prune(Dictionary<ushort, double> stamps, double now)
    {
        PruneBuffer.Clear();
        foreach (KeyValuePair<ushort, double> entry in stamps)
        {
            double stamp = entry.Value;
            // A stamp far in the future means the clock restarted; stale ids are dropped by age.
            if (stamp > now + 1.0 || now - stamp > CarriedItemSyncThrottleRules.StateMaxAge)
            {
                PruneBuffer.Add(entry.Key);
            }
        }
        for (int i = 0; i < PruneBuffer.Count; i++) { stamps.Remove(PruneBuffer[i]); }
        PruneBuffer.Clear();
    }
}
