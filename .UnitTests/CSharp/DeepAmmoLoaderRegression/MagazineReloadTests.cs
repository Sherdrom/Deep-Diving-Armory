using DeepDivingArmory;
using VCE_VirtualizedMagazine;

internal static class MagazineReloadTests
{
    internal static void Run(Action<bool, string> check)
    {
        ushort id = 25000;
        var prefab = new ItemPrefab("stanag", 1, "deep_virtualmagazine") { MaxStackSize = 4 };
        Item Mag(int count, ItemPrefab? type = null)
        {
            var item = new Item(++id, type ?? prefab) { MaxCondition = 30.5f };
            var mag = new VirtualizedMagazine(item);
            item.Components.Add(mag);
            item.OwnInventory = mag.Inventory;
            mag.LoadedAmmoIdentifiersArray = Enumerable.Range(0, count).Select(i => new Identifier("round" + i % 2)).ToArray();
            return item;
        }
        Item Container(string tag)
        {
            var item = new Item(++id, new ItemPrefab(tag, id, tag) { ContentPackage = Plugin.Package });
            var container = new ItemContainer(item, 2);
            item.OwnInventory = container.Inventory;
            container.Inventory.Owner = item;
            container.Inventory.Container = container;
            return item;
        }
        var user = new Character();
        var carried = user.Inventory;
        carried.SlotTypes[0] = InvSlotType.RightHand;
        carried.SlotTypes[1] = InvSlotType.LeftHand;
        carried.SlotTypes[2] = InvSlotType.Bag;
        var gun = Container("weapon");
        var inv = gun.OwnInventory!;
        var container = inv.Container!;
        container.originalElement.Element.SetAttributeValue("containedstateindicatorslot", 1);
        var bag = Container("bag");
        var other = Container("weapon");
        carried.ForceToSlot(gun, 0);
        carried.ForceToSlot(other, 1);
        carried.ForceToSlot(bag, 2);
        other.OwnInventory!.ForceToSlot(Mag(30), 0);
        var spare = Mag(24);
        var tie = Mag(24);
        var low = Mag(3);
        var wrong = Mag(29, new ItemPrefab("incompatible", 2));
        var locked = Mag(28);
        locked.IsStuckInHandSlot = true;
        inv.Accepts = p => p == prefab;
        carried.ForceToSlot(tie, 3);
        carried.ForceToSlot(low, 4);
        carried.ForceToSlot(wrong, 5);
        carried.ForceToSlot(locked, 6);
        var inner = Container("pouch");
        bag.OwnInventory!.ForceToSlot(inner, 0);
        inner.OwnInventory!.ForceToSlot(spare, 0);
        var current = Mag(8);
        inv.ForceToSlot(current, 1);
        string Contents(Item item) => string.Join(",", item.GetComponent<VirtualizedMagazine>()!.LoadedAmmoIdentifiers);
        string before = Contents(current), rounds = Contents(spare);
        void Reload() => (MagazineReload.Prepare(user, gun) ?? throw new Exception("virtual hand unclaimed")).Execute();
        Item? Loaded() => inv.GetItemAt(1);

        check(MagazineReload.Prepare(user, gun, low.ID) == null, "ignore request for stale magazine");
        check(MagazineReload.Prepare(user, Container("weapon")) == null, "ignore weapon outside both hands");
        gun.Prefab.ContentPackage = new("other");
        check(MagazineReload.Prepare(user, gun) == null, "foreign weapon belongs to Press R");
        gun.Prefab.ContentPackage = Plugin.Package;
        // A stale condition mirror must not affect VCE round ordering or capacity checks.
        spare.Condition = 1;
        Reload();
        check(Loaded() == spare && current.ParentInventory == inner.OwnInventory &&
            Contents(current) == before && Contents(spare) == rounds, "swap fullest, stable ID tie, preserve both feed orders");
        spare.NonInteractable = true;
        Reload();
        check(Loaded() == spare, "do not bypass a reload animation lock");
        spare.NonInteractable = false;
        inv.RejectInsertion = true;
        Reload();
        check(Loaded() == spare && Contents(spare) == rounds, "failed swap remains claimed, no combine");
        inv.RejectInsertion = false;
        spare.Drop(user);
        var full = Mag(30);
        inv.ForceToSlot(full, 1);
        Reload();
        check(Loaded() == full, "full magazine must not be replaced");
        full.Drop(user);
        var legacy = Container("legacy");
        inv.ForceToSlot(legacy, 1);
        check(MagazineReload.Prepare(user, gun) == null, "legacy magazine falls back to Press R");
        legacy.ConditionIncreasedRecently = legacy.OnInsertedEffectsApplied = true;
        MagazineReload.Replay(gun);
        MagazineReload.Replay(gun);
        check(container.Insertions == 1 && Loaded() == legacy, "replay once across frames, even after an empty first slot");
        legacy.ConditionLastUpdated++;
        MagazineReload.Replay(gun);
        check(container.Insertions == 2, "second refill re-arms even within a second");
        legacy.Drop(user);
        tie.Drop(user);
        low.Drop(user);
        inner.OwnInventory.Locked = true;
        check(MagazineReload.Prepare(user, gun) == null, "empty weapon cannot take from locked pouch, second gun, stuck or incompatible spare");
        inner.OwnInventory.Locked = false;
        Reload();
        check(Loaded() == current, "load empty weapon from nested pouch");
        Reload();
        check(Loaded() == current, "do not eject partial magazine without spare");
        current.Drop(user);
        var empty = Mag(0);
        empty.ConditionIncreasedRecently = true;
        inv.ForceToSlot(empty, 1);
        MagazineReload.Replay(gun);
        check(container.Insertions == 2, "virtual magazines use native insertion only");
        var peer = Mag(0);
        var bagPeer = Mag(0);
        carried.ForceToSlot(peer, 7);
        bag.OwnInventory.ForceToSlot(bagPeer, 1);
        carried.ForceToSlot(low, 8);
        inv.Accepts = _ => false;
        Reload();
        check(Loaded() == null && carried.IsInSlot(empty, 7), "prefer main empty stack when no compatible spare");
        empty.Drop(user);
        inv.ForceToSlot(empty, 1);
        inv.Accepts = p => p == prefab;
        inv.RejectItem = low;
        Reload();
        check(Loaded() == empty && empty.ParentInventory == inv, "failed load restores the pre-stacked empty");
        inv.RejectItem = null;
        carried.ForceToSlot(spare, 9);
        inv.RejectInsertion = true;
        Reload();
        check(Loaded() == null && carried.IsInSlot(empty, 7), "rejected restore leaves empty safely stowed");
        inv.RejectInsertion = false;
        empty.Drop(user);
        inv.ForceToSlot(empty, 1);
        peer.Drop(user);
        Reload();
        check(Loaded() == spare && bag.OwnInventory.IsInSlot(empty, 1), "stack empty with matching bag magazine before swap");
        spare.Drop(user);
        low.Drop(user);
        bagPeer.Drop(user);
        empty.Drop(user);
        inv.ForceToSlot(empty, 1);
        Reload();
        check(empty.ParentInventory == bag.OwnInventory, "stow empty in worn bag first");
        empty.Drop(user);
        inv.ForceToSlot(empty, 1);
        bag.OwnInventory.Locked = true;
        Reload();
        check(empty.ParentInventory == carried, "fall back to main inventory");
        empty.Drop(user);
        inv.ForceToSlot(empty, 1);
        carried.RejectInsertion = true;
        Reload();
        check(empty.ParentInventory == null && empty.DroppedBy == user, "only drop an empty when storage is full");
        MagazineReload.ClearRound();
    }
}
