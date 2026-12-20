namespace SightZoom;

/// <summary>
/// Client-only aiming sight zoom ported from Lua/Scripts/BenzeneTechnology/zoom.lua.
/// Runs after Character.ControlLocalPlayer, the local player's per-frame control update:
/// while aiming with a held item that declares a zoom rule (or contains an item declaring one,
/// such as an attached sight), Camera.OffsetAmount is lerped toward the target offset.
/// Fixed rules use a constant per-frame multiplier; variable rules keep a wheel-adjusted
/// multiplier per held-item prefab (matching the Lua zoomStates key) clamped to the rule range.
///
/// Performance:
///   - Hot path: bail on a static bool / aiming flag, two limb-slot lookups, one reference
///     comparison and two uint comparisons, then a single multiply-add on Camera.OffsetAmount.
///     Rule resolution and the multiplier dictionary are never touched while the cache is valid.
///   - The cache is invalidated by SightZoomRules.Version (content load / reload / round start)
///     and by an inventory version bumped in lightweight prefixes on Inventory.PutItem,
///     RemoveItem, ForceToSlot, ForceRemoveFromSlot and the client network ApplyReceivedState
///     for item-owned inventories (attaching/detaching a sight takes effect on the next frame).
///   - Rule resolution itself is allocation-free (array scan of OwnInventory via GetItemAt).
/// </summary>
internal static class SightZoomPatch
{
    private const string LogPrefix = "[SightZoom] ";

    // Bounds the recursive own-inventory scan (gun -> magazine -> ammo).
    private const int MaxInventoryDepth = 8;

    // Per held-item prefab multiplier (mirrors Lua zoomStates, only written on cache refresh).
    private static readonly Dictionary<uint, float> CurrentMultipliers = new();

    // Active resolution cache for the currently held item.
    private static Item? _cachedItem;
    private static SightZoomRule _cachedRule;
    private static float _cachedMultiplier;
    private static bool _cachedHasRule;
    private static uint _cachedInventoryVersion;
    private static uint _cachedRulesVersion;

    // Monotonic counter bumped whenever an item-owned inventory changes contents.
    private static uint _inventoryVersion;
    private static bool _cacheInvalidationReady;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? controlLocalPlayer = AccessTools.DeclaredMethod(
            typeof(Character),
            nameof(Character.ControlLocalPlayer),
            [typeof(float), typeof(Camera), typeof(bool)]);
        if (controlLocalPlayer is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ControlLocalPlayer not found; sight zoom is disabled.");
            return;
        }

        harmony.Patch(controlLocalPlayer, postfix: new HarmonyMethod(typeof(SightZoomPatch), nameof(OnControlLocalPlayerPostfix)));

        MethodInfo? putItem = AccessTools.DeclaredMethod(typeof(Inventory), "PutItem",
            [typeof(Item), typeof(int), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        MethodInfo? removeItem = AccessTools.DeclaredMethod(typeof(Inventory), nameof(Inventory.RemoveItem), [typeof(Item)]);
        MethodInfo? forceToSlot = AccessTools.DeclaredMethod(typeof(Inventory), nameof(Inventory.ForceToSlot), [typeof(Item), typeof(int)]);
        MethodInfo? forceRemoveFromSlot = AccessTools.DeclaredMethod(typeof(Inventory), nameof(Inventory.ForceRemoveFromSlot), [typeof(Item), typeof(int)]);
        MethodInfo? trySwapping = AccessTools.DeclaredMethod(typeof(Inventory), "TrySwapping",
            [typeof(int), typeof(Item), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        MethodInfo? applyReceivedState = AccessTools.DeclaredMethod(typeof(Inventory), nameof(Inventory.ApplyReceivedState), Type.EmptyTypes);

        if (putItem is not null && removeItem is not null && forceToSlot is not null &&
            forceRemoveFromSlot is not null && trySwapping is not null && applyReceivedState is not null)
        {
            var invalidate = new HarmonyMethod(typeof(SightZoomPatch), nameof(OnInventoryChangedPrefix));
            harmony.Patch(putItem, prefix: invalidate);
            harmony.Patch(removeItem, prefix: invalidate);
            harmony.Patch(forceToSlot, prefix: invalidate);
            harmony.Patch(forceRemoveFromSlot, prefix: invalidate);
            // TrySwapping moves slots directly and can involve an item inventory on either side.
            harmony.Patch(trySwapping, prefix: new HarmonyMethod(typeof(SightZoomPatch), nameof(OnAnyInventorySwapPrefix)));
            harmony.Patch(applyReceivedState, prefix: invalidate);
            _cacheInvalidationReady = true;
        }
        else
        {
            // Safe fallback: resolve rules per frame if game internals ever change.
            DebugConsole.AddWarning(LogPrefix + "inventory change hooks unavailable; sight zoom resolves rules every frame.");
        }

        DebugConsole.NewMessage(LogPrefix + "sight zoom is driven by deep_zoomoffset/deep_zoommultiplier/deep_zoomminmultiplier/deep_zoommaxmultiplier/deep_zoomstep item XML attributes.");
    }

    internal static void ClearRound()
    {
        CurrentMultipliers.Clear();
        _cachedItem = null;
        _cachedHasRule = false;
        _cachedRule = default;
        _cachedMultiplier = 0f;
        _cachedInventoryVersion = _inventoryVersion;
        _cachedRulesVersion = SightZoomRules.Version;
    }

    internal static void Clear() => ClearRound();

    private static void OnInventoryChangedPrefix(Inventory __instance)
    {
        if (__instance is null || __instance.Owner is not Item) { return; }
        _inventoryVersion++;
    }

    private static void OnAnyInventorySwapPrefix() => _inventoryVersion++;

    private static void OnControlLocalPlayerPostfix(Character __instance, Camera cam)
    {
        if (!SightZoomRules.HasRules) { return; }
        if (__instance is null || cam is null) { return; }

        AnimController? animController = __instance.AnimController;
        if (animController is null || !animController.IsAiming) { return; }

        CharacterInventory? inventory = __instance.Inventory;
        if (inventory is null) { return; }

        // Same fallback order as the Lua script: right hand wins, left hand is used only when the right is empty.
        Item? item = inventory.GetItemInLimbSlot(InvSlotType.RightHand)
                     ?? inventory.GetItemInLimbSlot(InvSlotType.LeftHand);
        if (item is null) { return; }

        if (!_cacheInvalidationReady ||
            !ReferenceEquals(item, _cachedItem) ||
            _cachedInventoryVersion != _inventoryVersion ||
            _cachedRulesVersion != SightZoomRules.Version)
        {
            RefreshCache(item);
        }

        if (!_cachedHasRule) { return; }

        SightZoomRule rule = _cachedRule;
        if (rule.Variable)
        {
            // Single read of the per-frame wheel delta; ScrollWheelSpeed is 0 when input is disabled.
            int wheel = PlayerInput.ScrollWheelSpeed;
            if (wheel != 0)
            {
                float multiplier = _cachedMultiplier;
                if (wheel > 0) { multiplier -= rule.Step; }
                else { multiplier += rule.Step; }

                if (multiplier < rule.MinMultiplier) { multiplier = rule.MinMultiplier; }
                else if (multiplier > rule.MaxMultiplier) { multiplier = rule.MaxMultiplier; }

                _cachedMultiplier = multiplier;
            }
        }

        float currentOffset = cam.OffsetAmount;
        cam.OffsetAmount = currentOffset + (rule.Offset - currentOffset) * _cachedMultiplier;
    }

    private static void RefreshCache(Item item)
    {
        bool sameItem = ReferenceEquals(item, _cachedItem);
        bool hadVariableState = sameItem && _cachedHasRule && _cachedRule.Variable;

        if (!sameItem && _cachedItem is not null && _cachedHasRule && _cachedRule.Variable)
        {
            CurrentMultipliers[_cachedItem.Prefab.UintIdentifier] = _cachedMultiplier;
        }

        _cachedItem = item;
        _cachedInventoryVersion = _inventoryVersion;
        _cachedRulesVersion = SightZoomRules.Version;

        if (!TryResolveRule(item, out SightZoomRule rule))
        {
            _cachedHasRule = false;
            _cachedRule = default;
            _cachedMultiplier = 0f;
            return;
        }

        _cachedHasRule = true;
        _cachedRule = rule;
        if (rule.Variable)
        {
            float multiplier;
            if (hadVariableState)
            {
                multiplier = _cachedMultiplier;
            }
            else if (!CurrentMultipliers.TryGetValue(item.Prefab.UintIdentifier, out multiplier))
            {
                multiplier = rule.MinMultiplier;
            }

            if (multiplier < rule.MinMultiplier) { multiplier = rule.MinMultiplier; }
            else if (multiplier > rule.MaxMultiplier) { multiplier = rule.MaxMultiplier; }
            _cachedMultiplier = multiplier;
        }
        else
        {
            _cachedMultiplier = rule.MaxMultiplier;
        }
    }

    /// <summary>
    /// Finds the zoom rule on the held item or recursively inside its own inventory.
    /// Any variable rule beats any fixed rule (the Lua script checked all multiZoom tags before
    /// zoomLevels); deterministic scan order otherwise.
    /// </summary>
    private static bool TryResolveRule(Item item, out SightZoomRule rule)
    {
        rule = default;
        bool hasFixed = false;
        SightZoomRule fixedRule = default;

        if (SightZoomRules.TryGet(item.Prefab.UintIdentifier, out SightZoomRule heldRule))
        {
            if (heldRule.Variable)
            {
                rule = heldRule;
                return true;
            }
            fixedRule = heldRule;
            hasFixed = true;
        }

        if (ScanInventory(item.OwnInventory, 1, ref hasFixed, ref fixedRule, out SightZoomRule variableRule))
        {
            rule = variableRule;
            return true;
        }
        if (hasFixed)
        {
            rule = fixedRule;
            return true;
        }
        return false;
    }

    private static bool ScanInventory(
        Inventory? inventory,
        int depth,
        ref bool hasFixed,
        ref SightZoomRule fixedRule,
        out SightZoomRule variableRule)
    {
        variableRule = default;
        if (inventory is null || depth > MaxInventoryDepth) { return false; }

        int capacity = inventory.Capacity;
        for (int i = 0; i < capacity; i++)
        {
            Item? contained = inventory.GetItemAt(i);
            if (contained is null || contained.Removed) { continue; }

            if (SightZoomRules.TryGet(contained.Prefab.UintIdentifier, out SightZoomRule candidate))
            {
                if (candidate.Variable)
                {
                    variableRule = candidate;
                    return true;
                }
                if (!hasFixed)
                {
                    fixedRule = candidate;
                    hasFixed = true;
                }
            }

            if (ScanInventory(contained.OwnInventory, depth + 1, ref hasFixed, ref fixedRule, out variableRule))
            {
                return true;
            }
        }
        return false;
    }
}
