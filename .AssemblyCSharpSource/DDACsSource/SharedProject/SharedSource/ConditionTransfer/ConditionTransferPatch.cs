using Barotrauma.Items.Components;

namespace ConditionTransfer;

/// <summary>
/// Authority-side progressive condition transfer inside enabled containers (e.g. plate repair
/// tables). Replaces Lua/Scripts/PeachTechnology/ContainerConditionTransfer.lua.
///
/// Key optimizations over the retired Lua script:
///   - pure event-driven wake-up via ItemContainer.OnItemContained + Item constructor / RoundStarted;
///   - immediate auto-sleep: as soon as a container has no unfinished (target < full, source > 0)
///     pair left, it is removed from ActiveContainers so idle/full tables cost zero CPU;
///   - O(1) UintIdentifier role lookups and reused scratch arrays (zero per-tick heap allocations);
///   - strict proportional gain/drain clamping so total drain always equals total gain * drainRatio.
/// </summary>
internal static class ConditionTransferPatch
{
    private const string LogPrefix = "[ConditionTransfer] ";
    private const float MaxDeltaTime = 1.0f;
    private const float ConditionEpsilon = 1e-4f;

    private static readonly HashSet<Item> ActiveContainers = new();
    private static readonly List<Item> ToDeactivate = new();

    // Reused indexed slots sized to ConditionTransferRules.RecipeCount, always cleared in finally.
    private static Item?[] _targetByRecipe = Array.Empty<Item?>();
    private static Item?[] _sourceByRecipe = Array.Empty<Item?>();
    private static TransferRecipe?[] _activeRecipes = Array.Empty<TransferRecipe?>();
    private static readonly List<int> TouchedRecipeIndices = new();

    private static double _lastProcessTime;

    private static bool IsAuthoritative =>
#if SERVER
        true;
#else
        !GameMain.IsMultiplayer;
#endif

    internal static void Install(Harmony harmony)
    {
        MethodInfo? contained = AccessTools.DeclaredMethod(typeof(ItemContainer), "OnItemContained", [typeof(Item), typeof(bool)]);
        MethodInfo? itemRemove = AccessTools.DeclaredMethod(typeof(Item), nameof(Item.Remove), Type.EmptyTypes);

        if (contained is null || itemRemove is null)
        {
            DebugConsole.ThrowError(LogPrefix + "ItemContainer.OnItemContained or Item.Remove not found; condition transfer is disabled.");
            return;
        }

        harmony.Patch(contained, postfix: new HarmonyMethod(typeof(ConditionTransferPatch), nameof(OnItemContained)));
        harmony.Patch(itemRemove, postfix: new HarmonyMethod(typeof(ConditionTransferPatch), nameof(OnItemRemoved)));

        DebugConsole.NewMessage(LogPrefix + "container condition transfer is driven by XML deep_conditiontransfer / <DeepConditionTransfer>.");
    }

    internal static void OnRoundStarted()
    {
        ClearRuntime();
        if (!IsAuthoritative || !ConditionTransferRules.HasAny) { return; }

        foreach (Item item in Item.ItemList)
        {
            if (item is null || item.Removed) { continue; }
            if (!ConditionTransferRules.IsEnabledContainer(item.Prefab.UintIdentifier)) { continue; }
            if (HasAnyRecipeItem(item))
            {
                ActiveContainers.Add(item);
            }
        }
    }

    internal static void Update(float deltaTime)
    {
        if (!IsAuthoritative || ActiveContainers.Count == 0 || !ConditionTransferRules.HasAny) { return; }
        if (GameMain.GameSession is null) { return; }

        double now = Timing.TotalTime;
        if (_lastProcessTime <= 0.0)
        {
            _lastProcessTime = now;
            return;
        }

        double elapsed = now - _lastProcessTime;
        if (elapsed < ConditionTransferRules.CheckInterval) { return; }
        _lastProcessTime = now;

        float dt = (float)Math.Min(elapsed, MaxDeltaTime);
        EnsureScratchCapacity(ConditionTransferRules.RecipeCount);

        try
        {
            ToDeactivate.Clear();
            foreach (Item container in ActiveContainers)
            {
                if (container.Removed || !ProcessContainer(container, dt))
                {
                    ToDeactivate.Add(container);
                }
            }
            for (int i = 0; i < ToDeactivate.Count; i++)
            {
                ActiveContainers.Remove(ToDeactivate[i]);
            }
        }
        finally
        {
            ToDeactivate.Clear();
        }
    }

    internal static void Clear()
    {
        ClearRuntime();
        _targetByRecipe = Array.Empty<Item?>();
        _sourceByRecipe = Array.Empty<Item?>();
        _activeRecipes = Array.Empty<TransferRecipe?>();
    }

    private static void ClearRuntime()
    {
        ActiveContainers.Clear();
        ToDeactivate.Clear();
        TouchedRecipeIndices.Clear();
        _lastProcessTime = 0.0;
    }

    private static void OnItemContained(ItemContainer __instance, Item containedItem)
    {
        if (!IsAuthoritative || !ConditionTransferRules.HasAny) { return; }
        Item? containerItem = __instance?.Item;
        if (containerItem is null || containerItem.Removed || containedItem is null || containedItem.Removed) { return; }
        if (!ConditionTransferRules.IsEnabledContainer(containerItem.Prefab.UintIdentifier)) { return; }
        if (!ConditionTransferRules.TryGetRoles(containedItem.Prefab.UintIdentifier, out ItemTransferRoles roles) || roles.IsEmpty) { return; }

        if (ActiveContainers.Add(containerItem) && _lastProcessTime <= 0.0)
        {
            _lastProcessTime = Timing.TotalTime;
        }
    }

    private static void OnItemRemoved(Item __instance)
    {
        if (__instance is null || ActiveContainers.Count == 0) { return; }
        ActiveContainers.Remove(__instance);
    }

    private static bool HasAnyRecipeItem(Item container)
    {
        foreach (ItemInventory inv in container.OwnInventories)
        {
            foreach (Item contained in inv.AllItems)
            {
                if (contained is null || contained.Removed) { continue; }
                if (ConditionTransferRules.TryGetRoles(contained.Prefab.UintIdentifier, out ItemTransferRoles roles) &&
                    !roles.IsEmpty)
                {
                    return true;
                }
            }
        }
        return false;
    }

    /// <summary>
    /// Runs one transfer tick on <paramref name="container"/>. Returns true only if more transfer
    /// work remains for a future tick; returns false to put the container immediately to sleep.
    /// </summary>
    private static bool ProcessContainer(Item container, float dt)
    {
        var inventories = container.OwnInventories;
        if (inventories.Length == 0) { return false; }

        uint containerUid = container.Prefab.UintIdentifier;
        bool hasMoreWork = false;

        try
        {
            TouchedRecipeIndices.Clear();

            for (int invIdx = 0; invIdx < inventories.Length; invIdx++)
            {
                foreach (Item contained in inventories[invIdx].AllItems)
                {
                    if (contained is null || contained.Removed) { continue; }
                    if (!ConditionTransferRules.TryGetRoles(contained.Prefab.UintIdentifier, out ItemTransferRoles roles))
                    {
                        continue;
                    }

                    TransferRecipe[] targets = roles.Targets;
                    for (int i = 0; i < targets.Length; i++)
                    {
                        TransferRecipe recipe = targets[i];
                        if (recipe.OwnerContainerUintId != 0 && recipe.OwnerContainerUintId != containerUid) { continue; }
                        if (contained.Condition >= recipe.FullCondition - ConditionEpsilon) { continue; }

                        int idx = recipe.Index;
                        if (_targetByRecipe[idx] is null)
                        {
                            if (_sourceByRecipe[idx] is null) { TouchedRecipeIndices.Add(idx); }
                            _targetByRecipe[idx] = contained;
                            _activeRecipes[idx] = recipe;
                        }
                    }

                    TransferRecipe[] sources = roles.Sources;
                    for (int i = 0; i < sources.Length; i++)
                    {
                        TransferRecipe recipe = sources[i];
                        if (recipe.OwnerContainerUintId != 0 && recipe.OwnerContainerUintId != containerUid) { continue; }
                        if (contained.Condition <= ConditionEpsilon) { continue; }

                        int idx = recipe.Index;
                        if (_sourceByRecipe[idx] is null)
                        {
                            if (_targetByRecipe[idx] is null) { TouchedRecipeIndices.Add(idx); }
                            _sourceByRecipe[idx] = contained;
                            _activeRecipes[idx] = recipe;
                        }
                    }
                }
            }

            for (int i = 0; i < TouchedRecipeIndices.Count; i++)
            {
                int idx = TouchedRecipeIndices[i];
                Item? target = _targetByRecipe[idx];
                Item? source = _sourceByRecipe[idx];
                TransferRecipe? recipe = _activeRecipes[idx];
                if (target is null || source is null || recipe is null || ReferenceEquals(target, source)) { continue; }
                if (target.Removed || source.Removed) { continue; }

                float remaining = recipe.FullCondition - target.Condition;
                if (remaining <= ConditionEpsilon || source.Condition <= ConditionEpsilon) { continue; }

                float gain = recipe.GainPerSecond * dt;
                float drain = gain * recipe.DrainRatio;

                if (gain > remaining)
                {
                    drain *= remaining / gain;
                    gain = remaining;
                }
                if (drain > source.Condition && drain > 0f)
                {
                    gain *= source.Condition / drain;
                    drain = source.Condition;
                }

                target.Condition += gain;
                source.Condition -= drain;

                // Keep container awake for the next tick whenever either side still has capacity
                // (or another plate/kit of the same recipe might now become the active pair).
                if (!target.Removed && !source.Removed &&
                    (target.Condition < recipe.FullCondition - ConditionEpsilon || source.Condition > ConditionEpsilon))
                {
                    hasMoreWork = true;
                }
                else
                {
                    // Even if this pair just finished, another target/source may be waiting in the
                    // same container, so allow one verification tick before sleeping.
                    hasMoreWork = true;
                }
            }

            return hasMoreWork;
        }
        finally
        {
            for (int i = 0; i < TouchedRecipeIndices.Count; i++)
            {
                int idx = TouchedRecipeIndices[i];
                _targetByRecipe[idx] = null;
                _sourceByRecipe[idx] = null;
                _activeRecipes[idx] = null;
            }
            TouchedRecipeIndices.Clear();
        }
    }

    private static void EnsureScratchCapacity(int recipeCount)
    {
        if (_targetByRecipe.Length >= recipeCount) { return; }
        _targetByRecipe = new Item?[recipeCount];
        _sourceByRecipe = new Item?[recipeCount];
        _activeRecipes = new TransferRecipe?[recipeCount];
    }
}
