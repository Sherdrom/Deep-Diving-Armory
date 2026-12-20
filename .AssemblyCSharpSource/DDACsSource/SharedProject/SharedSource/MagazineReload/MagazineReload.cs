using Barotrauma.Items.Components;
using VCE_VirtualizedMagazine;

namespace DeepDivingArmory;

/// <summary>Press R swaps whole magazines. Never combine two VCE stacks of rounds.</summary>
internal sealed class MagazineReload
{
    private static readonly Dictionary<Item, double> Replayed = new();
    private static readonly Identifier Weapon = "weapon".ToIdentifier();
    private static readonly Identifier VirtualTag = "deep_virtualmagazine".ToIdentifier();
    private static readonly Identifier VceTag = "VCE_VirtualizedMagazine".ToIdentifier();
    private static readonly InvSlotType[] Gear = [InvSlotType.Bag, InvSlotType.OuterClothes, InvSlotType.InnerClothes];

    private readonly Character user;
    private readonly ItemInventory inventory;
    private readonly Item? current;
    private readonly Item? otherHand;
    private readonly int slot;
    private List<VirtualizedMagazine>? spares;

    internal ushort MagazineId => current?.ID ?? 0;

    private MagazineReload(Character user, ItemInventory inventory, int slot, Item? otherHand)
    {
        this.user = user;
        this.inventory = inventory;
        this.slot = slot;
        this.otherHand = otherHand;
        current = inventory.GetItemAt(slot);
    }

    internal static MagazineReload? Prepare(Character user, Item weapon, ushort? expected = null)
    {
        if (user.Inventory is not { } carried || weapon.Removed || weapon.IsInRemoveQueue || !weapon.HasTag(Weapon) ||
            weapon.Prefab.ContentPackage != Plugin.Package || weapon.OwnInventory is not { Container: { } container } gun)
        { return null; }
        Item? right = carried.GetItemInLimbSlot(InvSlotType.RightHand);
        Item? left = carried.GetItemInLimbSlot(InvSlotType.LeftHand);
        if (weapon != right && weapon != left) { return null; }
        int slot = Slot(container);
        if (slot >= gun.Capacity) { return null; }
        var reload = new MagazineReload(user, gun, slot, weapon == right ? left : right);
        if (expected.HasValue && expected != reload.MagazineId) { return null; }
        // Leave legacy magazines and empty weapons without a virtual spare to Press R.
        if (reload.current is { } mag ? !IsVirtual(mag) : reload.Spares.Count == 0) { return null; }
        return reload;
    }

    internal static void ClearRound() => Replayed.Clear();

    internal static void Replay(Item? weapon)
    {
        if (weapon?.OwnInventory is not { Container: { } container } inventory || !weapon.HasTag(Weapon)) { return; }
        for (int i = 0; i < container.MainContainerCapacity; i++)
        {
            if (inventory.GetItemAt(i) is not { OwnInventory: not null, ConditionIncreasedRecently: true } mag ||
                IsVirtual(mag) ||
                (Replayed.TryGetValue(mag, out double time) && time == mag.ConditionLastUpdated)) { continue; }
            // Legacy Combine refills the same item in place. Replay OnInserted once without swapping it with itself.
            Replayed[mag] = mag.ConditionLastUpdated;
            mag.OnInsertedEffectsApplied = false;
            container.OnItemContained(mag);
        }
    }

    private static int Slot(ItemContainer container)
    {
#if CLIENT
        return Math.Max(0, container.ContainedStateIndicatorSlot);
#else
        // The indicator property itself is client-only.
        return Math.Max(0, container.originalElement.GetAttributeInt("containedstateindicatorslot", -1));
#endif
    }

    private static bool IsVirtual(Item item) => item.GetComponent<VirtualizedMagazine>() != null ||
        item.HasTag(VirtualTag) || item.HasTag(VceTag);

    private static bool CanMove(Character user, Item item) =>
        !item.Removed && !item.IsInRemoveQueue && !item.IsStuckInHandSlot && item.IsInteractable(user);

    private List<VirtualizedMagazine> Spares => spares ??= FindSpares();

    private List<VirtualizedMagazine> FindSpares()
    {
        var candidates = new List<VirtualizedMagazine>();
        var visited = new HashSet<Inventory>();
        void Collect(Inventory source)
        {
            if (!visited.Add(source) || !user.CanAccessInventory(source)) { return; }
            foreach (Item item in source.AllItems)
            {
                if (item == otherHand || item.Removed || item.IsInRemoveQueue || item.HasTag(Weapon)) { continue; }
                if (item.GetComponent<VirtualizedMagazine>() is { } mag)
                {
                    if (mag.LoadedCount > 0 && CanMove(user, item) && inventory.Container!.CanBeContained(item, slot))
                    { candidates.Add(mag); }
                }
                else if (item.OwnInventory is { } contents) { Collect(contents); }
            }
        }
        Collect(user.Inventory);
        candidates.Sort(static (a, b) => a.LoadedCount != b.LoadedCount
            ? b.LoadedCount.CompareTo(a.LoadedCount) : a.Item.ID.CompareTo(b.Item.ID));
        return candidates;
    }

    internal void Execute()
    {
        if (inventory.GetItemAt(slot) != current ||
            !user.CanAccessInventory(inventory) || !user.CanAccessInventory(user.Inventory)) { return; }
        var mag = current?.GetComponent<VirtualizedMagazine>();
        if (current != null && (mag == null || mag.LoadedCount >= mag.MaxSize || !CanMove(user, current))) { return; }

        var candidates = Spares;
        bool empty = mag?.LoadedCount == 0;
        // Stacking first frees the weapon slot even when the spare comes from a full stack.
        bool stacked = empty && TryStack(user, current!);
        if (candidates.Count == 0)
        {
            if (empty && !stacked) { Stow(user, current!); }
            return;
        }
        foreach (var spare in candidates)
        {
            if (!inventory.TryPutItem(spare.Item, slot, allowSwapping: !stacked, allowCombine: false, user)) { continue; }
            if (empty && !stacked && current!.GetRootInventoryOwner() == user && current.ParentInventory != inventory)
            { TryStack(user, current); }
            return;
        }
        if (stacked)
        {
            inventory.TryPutItem(current!, slot, false, false, user, triggerOnInsertedEffects: false);
        }
    }

    private static bool TryStack(Character user, Item empty)
    {
        bool TryIn(Inventory destination)
        {
            if (!user.CanAccessInventory(destination)) { return false; }
            for (int i = 0; i < destination.Capacity; i++)
            {
                if (destination is CharacterInventory worn && worn.SlotTypes[i] != InvSlotType.Any) { continue; }
                if (destination.GetItemAt(i) is not { } peer || peer.Prefab != empty.Prefab ||
                    !destination.CanBePutInSlot(empty, i)) { continue; }
                // VCE can allow unequal conditions in the same slot. Only join a stack of empties.
                if (destination.GetItemsAt(i).All(item => item != empty && CanMove(user, item) &&
                    item.GetComponent<VirtualizedMagazine>()?.LoadedCount == 0) &&
                    destination.TryPutItem(empty, i, false, false, user)) { return true; }
            }
            return false;
        }

        if (TryIn(user.Inventory)) { return true; }
        foreach (Item item in user.Inventory.AllItemsMod)
        {
            if (!item.Removed && !item.IsInRemoveQueue && !item.HasTag(Weapon) && !IsVirtual(item) &&
                item.OwnInventory is { } contents && TryIn(contents)) { return true; }
        }
        return false;
    }

    private static void Stow(Character user, Item empty)
    {
        foreach (InvSlotType slot in Gear)
        {
            if (user.Inventory.GetItemInLimbSlot(slot)?.OwnInventory is { } gear &&
                user.CanAccessInventory(gear) && gear.TryPutItem(empty, user)) { return; }
        }
        if (!user.TryPutItemInAnySlot(empty)) { empty.Drop(user); }
    }
}
