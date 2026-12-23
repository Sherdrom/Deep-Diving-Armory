using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

/// <summary>
/// Data-driven contract equipment restrictions powered by the <c>deep_contracttags</c> item XML attribute
/// and <c>banTags</c>/<c>exemptTags</c>/<c>containerScope</c> rules on <c>&lt;Contract&gt;</c> elements in
/// <c>Quests/contracts.xml</c>.
///
/// Hot path guarantees:
/// - Zero work when no active restriction contract is locked (<c>_anyBannedMask == 0</c>).
/// - Prefab tags, weapon containers and armor containers are pre-parsed into <c>uint</c>-keyed tables
///   during <see cref="Warm"/> (never allocates <c>Item.Tags</c> or calls <c>GetComponent</c>).
/// - Players can always pick up and keep banned items in <c>InvSlotType.Any</c> inventory slots and
///   ordinary storage bags; only equipping them (hand/wearable slots) or installing them into matching
///   weapon/armor containers is blocked.
/// - Enemy/non-player characters are completely unaffected (<c>IsOnPlayerTeam</c>).
/// </summary>
internal static class ContractRestrictions
{
    private const string LogPrefix = "[ContractRestrictions] ";
    private const string TagAttribute = "deep_contracttags";
    private const int MaxContainerDepth = 2;

    private readonly record struct ActiveRule(ulong BanMask, ulong ExemptMask, ContractContainerScope Scope);

    private static readonly Identifier DeepRigTag = "deep_rig".ToIdentifier();
    private static readonly Identifier DeepArmorSubcategory = "deep_armor".ToIdentifier();

    private static Dictionary<string, int> _tagBits = new(StringComparer.OrdinalIgnoreCase);
    private static Dictionary<uint, ulong> _itemMasks = new();
    private static HashSet<uint> _weaponContainers = new();
    private static HashSet<uint> _armorContainers = new();
    private static ActiveRule[] _activeRules = [];
    private static ulong _anyBannedMask;
    private static ulong _weaponBannedMask;
    private static ulong _armorBannedMask;
    private static string _lastSignature = string.Empty;
    private static bool _overflowWarned;
    private static bool _installed;

#if CLIENT
    private static double _lastNoticeTime = -10.0;
    private const double NoticeCooldownSeconds = 1.25;
    [ThreadStatic]
    private static int _playerPutDepth;
#endif

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        MethodInfo? canPut = AccessTools.DeclaredMethod(typeof(CharacterInventory), "CanBePutInSlot",
            [typeof(Item), typeof(int), typeof(bool), typeof(bool)]);
        if (canPut is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterInventory.CanBePutInSlot not found; equip restrictions disabled.");
        }
        else
        {
            harmony.Patch(canPut, prefix: new HarmonyMethod(typeof(ContractRestrictions), nameof(PrefixCanBePutInSlot)));
        }

        MethodInfo? canContainAny = AccessTools.DeclaredMethod(typeof(ItemContainer), "CanBeContained", [typeof(Item)]);
        MethodInfo? canContainSlot = AccessTools.DeclaredMethod(typeof(ItemContainer), "CanBeContained", [typeof(Item), typeof(int)]);
        if (canContainAny is null && canContainSlot is null)
        {
            DebugConsole.ThrowError(LogPrefix + "ItemContainer.CanBeContained not found; container restrictions disabled.");
        }
        else
        {
            var patch = new HarmonyMethod(typeof(ContractRestrictions), nameof(PrefixCanBeContained));
            if (canContainAny is not null) { harmony.Patch(canContainAny, prefix: patch); }
            if (canContainSlot is not null) { harmony.Patch(canContainSlot, prefix: patch); }
        }

        MethodInfo? putItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), "PutItem",
            [typeof(Item), typeof(int), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        if (putItem is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterInventory.PutItem not found; stripping banned attachments on equip is disabled.");
        }
        else
        {
            harmony.Patch(putItem, postfix: new HarmonyMethod(typeof(ContractRestrictions), nameof(PostfixPutItem)));
        }

        if (canPut is null && canContainAny is null && canContainSlot is null && putItem is null) { return; }

#if CLIENT
        var enterPut = new HarmonyMethod(typeof(ContractRestrictions), nameof(PrefixEnterPlayerPut));
        var exitPut = new HarmonyMethod(typeof(ContractRestrictions), nameof(FinalizerExitPlayerPut));
        Type[] tryPutBySlots =
        [
            typeof(Item), typeof(Character), typeof(IEnumerable<InvSlotType>),
            typeof(bool), typeof(bool), typeof(bool), typeof(bool), typeof(bool)
        ];
        Type[] tryPutByIndex =
        [
            typeof(Item), typeof(int), typeof(bool), typeof(bool), typeof(Character),
            typeof(bool), typeof(bool), typeof(bool), typeof(bool), typeof(bool)
        ];

        PatchPutAttempt(harmony, typeof(CharacterInventory), tryPutBySlots, enterPut, exitPut);
        PatchPutAttempt(harmony, typeof(CharacterInventory), tryPutByIndex, enterPut, exitPut);
        PatchPutAttempt(harmony, typeof(Inventory), tryPutBySlots, enterPut, exitPut);
        PatchPutAttempt(harmony, typeof(Inventory), tryPutByIndex, enterPut, exitPut);
#endif

        _installed = true;
        Warm();
        DebugConsole.NewMessage(LogPrefix + "data-driven contract equip restrictions installed.");
    }

    internal static void Warm()
    {
        var tagBits = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var itemMasks = new Dictionary<uint, ulong>();
        var weaponContainers = new HashSet<uint>();
        var armorContainers = new HashSet<uint>();
        int nextBit = 0;

        ulong GetBit(string rawTag, bool create)
        {
            if (tagBits.TryGetValue(rawTag, out int bit)) { return 1UL << bit; }
            if (!create) { return 0UL; }
            if (nextBit >= 64)
            {
                if (!_overflowWarned)
                {
                    _overflowWarned = true;
                    DebugConsole.AddWarning(LogPrefix + $"more than 64 distinct contract tags encountered; ignoring '{rawTag}'.");
                }
                return 0UL;
            }
            bit = nextBit++;
            tagBits[rawTag] = bit;
            return 1UL << bit;
        }

        // Reserve bits for tags referenced by contracts.xml first so ordering is stable across reloads.
        foreach (var def in ContractRuntime.Rules.OrderedContracts)
        {
            foreach (string tag in def.BanTags) { GetBit(tag, create: true); }
            foreach (string tag in def.ExemptTags) { GetBit(tag, create: true); }
        }

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            uint id = prefab.UintIdentifier;

            if (prefab.ConfigElement is { } element)
            {
                string rawTags = element.GetAttributeString(TagAttribute, "");
                if (!string.IsNullOrEmpty(rawTags))
                {
                    ulong mask = 0UL;
                    foreach (string part in rawTags.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
                    {
                        mask |= GetBit(part, create: true);
                    }
                    if (mask != 0UL) { itemMasks[id] = mask; }
                }

                bool hasContainer = false;
                bool hasRangedWeapon = false;
                bool acceptsDeepPlate = false;
                foreach (var child in element.Elements())
                {
                    string name = child.Name.LocalName;
                    if (name.Equals("ItemContainer", StringComparison.OrdinalIgnoreCase))
                    {
                        hasContainer = true;
                        if (!acceptsDeepPlate && ContainerAcceptsTag(child, "deep_plate"))
                        {
                            acceptsDeepPlate = true;
                        }
                    }
                    else if (name.EndsWith("RangedWeapon", StringComparison.OrdinalIgnoreCase)) { hasRangedWeapon = true; }
                }
                if (hasContainer)
                {
                    if (hasRangedWeapon) { weaponContainers.Add(id); }
                    if (acceptsDeepPlate ||
                        prefab.Tags.Contains(DeepRigTag) ||
                        (prefab.Category == MapEntityCategory.Equipment &&
                         element.GetAttributeIdentifier("subcategory", Identifier.Empty) == DeepArmorSubcategory))
                    {
                        armorContainers.Add(id);
                    }
                }
            }
        }

        _tagBits = tagBits;
        _itemMasks = itemMasks;
        _weaponContainers = weaponContainers;
        _armorContainers = armorContainers;
        RebuildActive();

        if (itemMasks.Count == 0 && _lastSignature.Length == 0) { return; }
        string signature = $"{itemMasks.Count}:{tagBits.Count}:{weaponContainers.Count}:{armorContainers.Count}";
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage($"{LogPrefix}{itemMasks.Count} tagged item prefab(s), {tagBits.Count} tag(s), {weaponContainers.Count} weapon / {armorContainers.Count} armor container(s).");
    }

    internal static void RebuildActive()
    {
        var state = ContractRuntime.State;
        if (state.EffectsCleared || state.Confirmed.Count == 0)
        {
            _activeRules = [];
            _anyBannedMask = 0UL;
            _weaponBannedMask = 0UL;
            _armorBannedMask = 0UL;
            return;
        }

        var list = new List<ActiveRule>();
        ulong anyMask = 0UL;
        ulong weaponMask = 0UL;
        ulong armorMask = 0UL;

        foreach (string contractId in state.Confirmed)
        {
            if (!ContractRuntime.Rules.Contracts.TryGetValue(contractId, out var def)) { continue; }
            if (def.BanTags.Length == 0) { continue; }

            ulong banMask = ResolveMask(def.BanTags);
            if (banMask == 0UL) { continue; }
            ulong exemptMask = ResolveMask(def.ExemptTags);

            list.Add(new ActiveRule(banMask, exemptMask, def.ContainerScope));
            anyMask |= banMask;
            if (def.ContainerScope == ContractContainerScope.Weapon) { weaponMask |= banMask; }
            else if (def.ContainerScope == ContractContainerScope.Armor) { armorMask |= banMask; }
        }

        _activeRules = list.Count > 0 ? list.ToArray() : [];
        _anyBannedMask = anyMask;
        _weaponBannedMask = weaponMask;
        _armorBannedMask = armorMask;
    }

    private static bool ContainerAcceptsTag(ContentXElement itemContainer, string targetTag)
    {
        foreach (var child in itemContainer.Elements())
        {
            string local = child.Name.LocalName;
            if (local.Equals("Containable", StringComparison.OrdinalIgnoreCase))
            {
                string raw = child.GetAttributeString("tags", "");
                if (!string.IsNullOrEmpty(raw))
                {
                    foreach (string part in raw.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
                    {
                        if (part.Equals(targetTag, StringComparison.OrdinalIgnoreCase)) { return true; }
                    }
                }
            }
            else if (local.Equals("SubContainer", StringComparison.OrdinalIgnoreCase) && ContainerAcceptsTag(child, targetTag))
            {
                return true;
            }
        }
        return false;
    }

    private static ulong ResolveMask(string[] tags)
    {
        ulong mask = 0UL;
        for (int i = 0; i < tags.Length; i++)
        {
            if (_tagBits.TryGetValue(tags[i], out int bit))
            {
                mask |= 1UL << bit;
            }
        }
        return mask;
    }

    internal static void ClearRound()
    {
        _activeRules = [];
        _anyBannedMask = 0UL;
        _weaponBannedMask = 0UL;
        _armorBannedMask = 0UL;
#if CLIENT
        _lastNoticeTime = -10.0;
        _playerPutDepth = 0;
#endif
    }

    internal static void Clear()
    {
        ClearRound();
        _tagBits.Clear();
        _itemMasks.Clear();
        _weaponContainers.Clear();
        _armorContainers.Clear();
        _lastSignature = string.Empty;
        _overflowWarned = false;
    }

    private static bool IsBanned(uint prefabId, ContractContainerScope? requiredScope = null)
    {
        if (requiredScope is ContractContainerScope.Weapon)
        {
            if (_weaponBannedMask == 0UL) { return false; }
        }
        else if (requiredScope is ContractContainerScope.Armor)
        {
            if (_armorBannedMask == 0UL) { return false; }
        }
        else if (_anyBannedMask == 0UL)
        {
            return false;
        }

        if (!_itemMasks.TryGetValue(prefabId, out ulong mask)) { return false; }
        ulong relevantMask = requiredScope switch
        {
            ContractContainerScope.Weapon => _weaponBannedMask,
            ContractContainerScope.Armor => _armorBannedMask,
            _ => _anyBannedMask
        };
        if ((mask & relevantMask) == 0UL) { return false; }

        var rules = _activeRules;
        for (int i = 0; i < rules.Length; i++)
        {
            var rule = rules[i];
            if (requiredScope.HasValue && rule.Scope != requiredScope.Value) { continue; }
            if ((mask & rule.BanMask) != 0UL && (mask & rule.ExemptMask) == 0UL)
            {
                return true;
            }
        }
        return false;
    }

    private static ContractContainerScope GetContainerScope(uint containerPrefabId)
    {
        if (_weaponBannedMask != 0UL && _weaponContainers.Contains(containerPrefabId))
        {
            return ContractContainerScope.Weapon;
        }
        if (_armorBannedMask != 0UL && _armorContainers.Contains(containerPrefabId))
        {
            return ContractContainerScope.Armor;
        }
        return ContractContainerScope.None;
    }

    private static bool IsEquippedInNonAnySlot(CharacterInventory inventory, Item item)
    {
        for (int i = 0; i < inventory.Capacity; i++)
        {
            if (inventory.SlotTypes[i] == InvSlotType.Any) { continue; }
            if (inventory.GetItemAt(i) == item) { return true; }
        }
        return false;
    }

    private static bool PrefixCanBePutInSlot(CharacterInventory __instance, Item? item, int i, ref bool __result)
    {
        if (_anyBannedMask == 0UL || item is null || item.Removed) { return true; }
        if (!__instance.IsIndexInRange(i) || __instance.SlotTypes[i] == InvSlotType.Any) { return true; }
        if (__instance.Owner is not Character owner || owner.Removed || !owner.IsOnPlayerTeam ||
            ContractCrewEffects.IsContractExempt(owner)) { return true; }

        // Only block equipping banned items themselves. Unbanned weapons/armor carrying banned attachments
        // are allowed to enter the slot and PostfixPutItem strips those attachments on the authoritative side.
        if (IsBanned(item.Prefab.UintIdentifier))
        {
#if CLIENT
            if (_playerPutDepth > 0) { NotifyBlocked(owner); }
#endif
            __result = false;
            return false;
        }
        return true;
    }

    private static void PostfixPutItem(CharacterInventory __instance, Item? item, int i)
    {
        if (_weaponBannedMask == 0UL && _armorBannedMask == 0UL) { return; }
        if (item is null || item.Removed) { return; }
        if (!__instance.IsIndexInRange(i) || __instance.SlotTypes[i] == InvSlotType.Any) { return; }
#if !SERVER
        if (GameMain.IsMultiplayer) { return; }
#endif
        if (__instance.Owner is not Character owner || owner.Removed || owner.IsDead || !owner.IsOnPlayerTeam ||
            ContractCrewEffects.IsContractExempt(owner)) { return; }
        if (IsBanned(item.Prefab.UintIdentifier)) { return; }

        StripBannedAttachments(__instance, owner, item);
    }

    private static bool PrefixCanBeContained(ItemContainer __instance, Item? item, ref bool __result)
    {
        if (_weaponBannedMask == 0UL && _armorBannedMask == 0UL) { return true; }
        if (item is null || item.Removed) { return true; }
        Item? containerItem = __instance.Item;
        if (containerItem is null || containerItem.Removed) { return true; }

        var scope = GetContainerScope(containerItem.Prefab.UintIdentifier);
        if (scope == ContractContainerScope.None) { return true; }
        // If the host weapon/armor itself is already banned (cannot be equipped), keep its attachments intact.
        if (IsBanned(containerItem.Prefab.UintIdentifier)) { return true; }
        if (!IsBanned(item.Prefab.UintIdentifier, scope)) { return true; }

        // Only block inserting banned attachments into currently EQUIPPED player weapons/armor.
        // Items stored in Any inventory slots, backpacks, crates or on enemies may keep attachments for looting.
        if (containerItem.ParentInventory is not CharacterInventory charInv ||
            charInv.Owner is not Character owner || owner.Removed || !owner.IsOnPlayerTeam ||
            ContractCrewEffects.IsContractExempt(owner) ||
            !IsEquippedInNonAnySlot(charInv, containerItem))
        {
            return true;
        }

#if CLIENT
        if (_playerPutDepth > 0) { NotifyBlocked(owner); }
#endif
        __result = false;
        return false;
    }

    /// <summary>
    /// Runs once on the authoritative side immediately after locking contracts:
    /// checks only currently equipped (non-Any) slots on living player-team characters.
    /// Banned items are moved back to Any slots (or dropped if full) with attachments intact;
    /// unbanned equipped weapons/armor have their banned attachments stripped.
    /// </summary>
    internal static void EnforceOnPlayerTeam()
    {
        if (_anyBannedMask == 0UL) { return; }

        var toMove = new List<Item>();
        var seen = new HashSet<Item>();
        foreach (Character character in Character.CharacterList)
        {
            if (character is null || character.Removed || character.IsDead || !character.IsOnPlayerTeam ||
                ContractCrewEffects.IsContractExempt(character)) { continue; }
            CharacterInventory? inventory = character.Inventory;
            if (inventory is null) { continue; }

            toMove.Clear();
            seen.Clear();

            for (int i = 0; i < inventory.Capacity; i++)
            {
                if (inventory.SlotTypes[i] == InvSlotType.Any) { continue; }
                Item? item = inventory.GetItemAt(i);
                if (item is null || item.Removed) { continue; }
                if (IsBanned(item.Prefab.UintIdentifier))
                {
                    if (seen.Add(item)) { toMove.Add(item); }
                }
                else if (_weaponBannedMask != 0UL || _armorBannedMask != 0UL)
                {
                    CollectBannedAttachments(item, toMove, seen, 0);
                }
            }

            for (int i = 0; i < toMove.Count; i++)
            {
                MoveToAnySlotOrDrop(inventory, character, toMove[i]);
            }
        }
    }

    private static void StripBannedAttachments(CharacterInventory inventory, Character character, Item equippedItem)
    {
        if (GetContainerScope(equippedItem.Prefab.UintIdentifier) == ContractContainerScope.None) { return; }
        var toMove = new List<Item>();
        var seen = new HashSet<Item>();
        CollectBannedAttachments(equippedItem, toMove, seen, 0);
        if (toMove.Count == 0) { return; }

        for (int i = 0; i < toMove.Count; i++)
        {
            MoveToAnySlotOrDrop(inventory, character, toMove[i]);
        }
        NotifyBlocked(character);
    }

    private static void CollectBannedAttachments(Item containerItem, List<Item> target, HashSet<Item> seen, int depth)
    {
        if (depth >= MaxContainerDepth) { return; }
        // Do not strip attachments from a weapon/armor that is itself banned and cannot be equipped.
        if (IsBanned(containerItem.Prefab.UintIdentifier)) { return; }
        var scope = GetContainerScope(containerItem.Prefab.UintIdentifier);
        if (scope == ContractContainerScope.None) { return; }
        var inv = containerItem.OwnInventory;
        if (inv is null) { return; }

        foreach (Item sub in inv.AllItems)
        {
            if (sub is null || sub.Removed) { continue; }
            if (IsBanned(sub.Prefab.UintIdentifier, scope) && seen.Add(sub))
            {
                target.Add(sub);
            }
            else
            {
                CollectBannedAttachments(sub, target, seen, depth + 1);
            }
        }
    }

    private static void MoveToAnySlotOrDrop(CharacterInventory inventory, Character character, Item item)
    {
        if (item.Removed) { return; }
        for (int i = 0; i < inventory.Capacity; i++)
        {
            if (inventory.SlotTypes[i] != InvSlotType.Any) { continue; }
            if (inventory.TryPutItem(item, i, allowSwapping: false, allowCombine: true, user: character, createNetworkEvent: true))
            {
                return;
            }
        }
        item.Drop(character);
    }

#if CLIENT
    private static void PatchPutAttempt(Harmony harmony, Type targetType, Type[] parameterTypes, HarmonyMethod prefix, HarmonyMethod finalizer)
    {
        MethodInfo? method = AccessTools.DeclaredMethod(targetType, "TryPutItem", parameterTypes);
        if (method is null)
        {
            DebugConsole.AddWarning($"{LogPrefix}{targetType.Name}.TryPutItem({parameterTypes.Length}) not found; blocked equip notice may not trigger for that path.");
            return;
        }
        harmony.Patch(method, prefix: prefix, finalizer: finalizer);
    }

    private static void PrefixEnterPlayerPut(Character? user, out bool __state)
    {
        if (_anyBannedMask != 0UL && user != null && user == Character.Controlled)
        {
            _playerPutDepth++;
            __state = true;
            return;
        }
        __state = false;
    }

    private static Exception? FinalizerExitPlayerPut(Exception? __exception, bool __state)
    {
        if (__state && _playerPutDepth > 0) { _playerPutDepth--; }
        return __exception;
    }
#endif

    private static void NotifyBlocked(Character owner)
    {
#if CLIENT
        if (owner != Character.Controlled) { return; }
        double now = Timing.TotalTime;
        if (now - _lastNoticeTime < NoticeCooldownSeconds) { return; }
        _lastNoticeTime = now;
        GUI.AddMessage(ContractRuntime.ContractUi("blocked_equip"), GUIStyle.Orange);
#endif
    }
}
