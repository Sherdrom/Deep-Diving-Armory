// Game and magazine boundaries are stubbed; stock, storage and loader handlers use production code.
global using Barotrauma;
global using Barotrauma.Items.Components;
global using Barotrauma.Networking;
using System.Xml.Linq;

namespace Barotrauma
{
    public readonly record struct Identifier(string Value)
    {
        public static Identifier Empty => new("");
        public bool IsEmpty => string.IsNullOrEmpty(Value);
        public bool Equals(Identifier other) => StringComparer.OrdinalIgnoreCase.Equals(Value, other.Value);
        public override int GetHashCode() => StringComparer.OrdinalIgnoreCase.GetHashCode(Value ?? "");
    }
    public static class Identifiers { public static Identifier ToIdentifier(this string id) => new(id); }
    public enum IsPropertySaveable { No, Yes }
    public enum ActionType { OnBroken, OnActive }
    [Flags] public enum InvSlotType { LeftHand = 1, RightHand = 2, Any = 4, Bag = 8, OuterClothes = 16, InnerClothes = 32 }
    public sealed class SerializeAttribute : Attribute
    {
        public SerializeAttribute(object value, IsPropertySaveable saveable, bool alwaysUseInstanceValues = false) { }
    }
    public sealed class ContentXElement(XElement element)
    {
        public XElement Element = element;
        public XName Name => Element.Name;
        public int GetAttributeInt(string name, int fallback) => (int?)Element.Attribute(name) ?? fallback;
        public IEnumerable<ContentXElement> Elements() => Element.Elements().Select(e => new ContentXElement(e));
        public Identifier GetAttributeIdentifier(string name, Identifier fallback) =>
            Element.Attributes().FirstOrDefault(a => a.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase)) is { } attribute
                ? attribute.Value.ToIdentifier() : fallback;
    }
    public sealed class IdRemap { }
    public sealed class Camera { }
    public static class Timing { public static double TotalTime; }
    public sealed class NetworkMember { public bool IsClient; }
    public static class GameMain
    {
        public static object? Server = new(), Client;
        public static NetworkMember? NetworkMember;
        public static object SubEditorScreen = new();
    }
    public static class Screen { public static object? Selected; }
    public sealed class Prefabs : IEnumerable<ItemPrefab>
    {
        public readonly List<ItemPrefab> Values = [];
        public bool TryGet(Identifier id, out ItemPrefab prefab)
        {
            prefab = Values.FirstOrDefault(p => p.Identifier == id)!;
            return prefab != null;
        }
        public ItemPrefab? Find(Predicate<ItemPrefab> predicate) => Values.Find(predicate);
        public IEnumerator<ItemPrefab> GetEnumerator() => Values.GetEnumerator();
        System.Collections.IEnumerator System.Collections.IEnumerable.GetEnumerator() => GetEnumerator();
    }
    public sealed class ItemPrefab(string id, uint number, params string[] tags)
    {
        public static readonly Prefabs Prefabs = new();
        public Identifier Identifier = new(id);
        public uint UintIdentifier = number;
        public ContentPackage? ContentPackage;
        public float Health = 100;
        public int MaxStackSize = Inventory.MaxPossibleStackSize;
        public HashSet<Identifier> Tags = tags.Select(t => t.ToIdentifier()).ToHashSet();
        public ContentXElement ConfigElement = new(XElement.Parse("<Item><Projectile /></Item>"));
        public static ItemPrefab FindByIdentifier(Identifier id) => Prefabs.Values.Single(p => p.Identifier == id);
    }
    public sealed partial class Character : Entity
    {
        public bool CanInteract = true;
        public float WeaponsSkill;
        public float GetSkillLevel(Identifier id) => id.Value == "weapons" ? WeaponsSkill : 0;
        public bool CanInteractWith(Item item) => CanInteract && item.IsOwnedBy(this);
        public bool CanAccessInventory(Inventory inventory) => CanInteract && !inventory.Locked;
        public bool TryPutItemInAnySlot(Item item) => Inventory.TryPutItem(item, this);
        public bool HasEquippedItem(Item item, InvSlotType slot) =>
            Inventory.FindIndices(item).Any(i => slot.HasFlag(Inventory.SlotTypes[i]) && Inventory.GetItemAt(i) == item);
        public readonly CharacterInventory Inventory;
        public Character() { Inventory = new(20) { Owner = this }; }
    }
    public sealed partial class Item : Entity
    {
        public Item(ushort id, ItemPrefab prefab) { ID = id; Prefab = prefab; Entity.Items[id] = this; }
        public ItemPrefab Prefab;
        private float condition = 100;
        public Action<float>? BeforeConditionSet;
        public bool IgnoreConditionChanges;
        public int BrokenEffects;
        public float Condition { get => condition; set => SetCondition(value, false); }
        public void SetCondition(float value, bool isNetworkEvent, bool executeEffects = true)
        {
            if (IgnoreConditionChanges) { return; }
            BeforeConditionSet?.Invoke(value);
            float previous = condition;
            condition = value;
            if (executeEffects && condition == 0 && previous > 0) { ApplyStatusEffects(ActionType.OnBroken, 1); }
        }
        public void ApplyStatusEffects(ActionType type, float deltaTime) { if (type == ActionType.OnBroken) { BrokenEffects++; } }
        public ItemInventory? OwnInventory;
        public float MaxCondition = 100;
        public bool Removed, IsInRemoveQueue;
        public bool NonInteractable, IsStuckInHandSlot, ConditionIncreasedRecently, OnInsertedEffectsApplied;
        public double ConditionLastUpdated;
        public bool IsInteractable(Character user) => !NonInteractable;
        public Inventory? ParentInventory;
        public Character? DroppedBy;
        public object GetRootInventoryOwner() => ParentInventory?.Owner is Item parent
            ? parent.GetRootInventoryOwner() : ParentInventory?.Owner ?? this;
        public void Drop(Character user)
        {
            DroppedBy = user;
            ParentInventory?.AllItems.Remove(this);
            ParentInventory = null;
        }
        public readonly List<ItemComponent> Components = [];
        public int GetComponentIndex(ItemComponent component) => Components.IndexOf(component);
        public readonly List<Item> ContainedItems = [];
        public readonly List<ItemComponent.IEventData> Events = [];
        public readonly List<ItemComponent.IEventData> Requests = [];
        public bool HasTag(Identifier id) => Prefab.Tags.Contains(id);
        public T? GetComponent<T>() => Components.OfType<T>().FirstOrDefault();
        public IEnumerable<T> GetComponents<T>() => Components.OfType<T>();
        public bool CanClientAccess(Client client) => client.Allowed;
        public bool IsOwnedBy(Character character)
        {
            for (var inventory = ParentInventory; inventory != null; inventory = (inventory.Owner as Item)?.ParentInventory)
            { if (inventory.Owner == character) { return true; } }
            return false;
        }
        public int StatusEvents;
        public void CreateStatusEvent(bool loadingRound) => StatusEvents++;
        public void CreateServerEvent(ItemComponent component, ItemComponent.IEventData data) => Events.Add(data);
        public void CreateClientEvent(ItemComponent component, ItemComponent.IEventData data) => Requests.Add(data);
    }
    public sealed partial class ItemInventory(int capacity) : Inventory(capacity) { public ItemContainer? Container; }
    public sealed class CharacterInventory(int capacity) : Inventory(capacity)
    {
        public readonly InvSlotType[] SlotTypes = Enumerable.Repeat(InvSlotType.Any, capacity).ToArray();
        public Item? GetItemInLimbSlot(InvSlotType slot) => GetItemAt(Array.IndexOf(SlotTypes, slot));
    }
    public class Inventory(int capacity)
    {
        public const int MaxPossibleStackSize = 63;
        public Entity? Owner;
        public int Capacity = capacity;
        private readonly Dictionary<Item, List<int>> assignedSlots = [];
        public int FindIndex(Item item) => !AllItems.Contains(item) ? -1 :
            assignedSlots.TryGetValue(item, out var indices) ? indices.Min() : AllItems.IndexOf(item);
        public List<int> FindIndices(Item item) => !AllItems.Contains(item) ? [] :
            assignedSlots.TryGetValue(item, out var indices) ? indices.Order().ToList() : [AllItems.IndexOf(item)];
        public bool IsInSlot(Item item, int index) => FindIndices(item).Contains(index);
        public readonly List<Item> AllItems = [];
        public IEnumerable<Item> AllItemsMod => AllItems.ToArray();
        public bool Locked;
        public Item? RejectItem;
        public IEnumerable<Item> GetItemsAt(int slot) => AllItems.Where(i => IsInSlot(i, slot));
        public void ForceToSlot(Item item, int index)
        {
            var indices = FindIndices(item);
            if (!AllItems.Contains(item)) { AllItems.Add(item); }
            if (!indices.Contains(index)) { indices.Add(index); }
            assignedSlots[item] = indices;
            item.ParentInventory = this;
        }
        public void ForceRemoveFromSlot(Item item, int index) => assignedSlots[item].Remove(index);
        public int NetworkEvents;
        public void CreateNetworkEvent() => NetworkEvents++;
        public Item? GetItemAt(int slot) => GetItemsAt(slot).FirstOrDefault();
        public bool CanBePutInSlot(Item item, int slot, bool ignoreCondition = false) => slot >= 0 && slot < Capacity && (Accepts?.Invoke(item.Prefab) ?? true) &&
            GetItemsAt(slot).Count() < item.Prefab.MaxStackSize &&
            GetItemsAt(slot).All(other => other.Prefab == item.Prefab && (ignoreCondition ||
                (other.Condition == item.Condition && (item.Condition == 0 || item.Condition == item.MaxCondition))));
        public bool TryPutItem(Item item, Character user) => Enumerable.Range(0, Capacity).Any(i =>
            (this is not CharacterInventory c || c.SlotTypes[i] == InvSlotType.Any) && TryPutItem(item, i, false, false, user));
        public bool TryPutItem(Item item, int slot, bool allowSwapping, bool allowCombine, Character user,
            bool createNetworkEvent = true, bool ignoreCondition = false, bool triggerOnInsertedEffects = true)
        {
            if (RejectInsertion || RejectItem == item) { return false; }
            if (!CanBePutInSlot(item, slot, ignoreCondition))
            {
                if (!allowSwapping || allowCombine || GetItemAt(slot) is not { } old ||
                    item.ParentInventory is not { } source || Accepts?.Invoke(item.Prefab) == false) { return false; }
                int from = source.FindIndex(item);
                source.AllItems.Remove(item);
                AllItems.Remove(old);
                source.ForceToSlot(old, from);
            }
            item.ParentInventory?.AllItems.Remove(item);
            assignedSlots[item] = [slot];
            AllItems.Add(item);
            item.ParentInventory = this;
            return true;
        }
        public Item? FindItem(Func<Item, bool> predicate, bool recursive) => AllItems.FirstOrDefault(predicate) ??
            (recursive ? AllItems.Select(item => item.OwnInventory?.FindItem(predicate, true)).FirstOrDefault(match => match != null) : null);
        public Func<ItemPrefab, bool>? Accepts;
        public bool RejectInsertion;
        public int HowManyCanBePut(ItemPrefab prefab, int i, float? condition, bool ignoreItemsInSlot = false)
        {
            if (Accepts?.Invoke(prefab) == false) { return 0; }
            if (ignoreItemsInSlot) { return prefab.MaxStackSize; }
            var contents = GetItemsAt(i).ToArray();
            return contents.All(item => item.Prefab == prefab && item.Condition == prefab.Health &&
                (condition == null || condition == prefab.Health)) ? prefab.MaxStackSize - contents.Length : 0;
        }
        public bool CanProbablyBePut(ItemPrefab prefab, float? condition = null, int? quality = null) =>
            Enumerable.Range(0, Capacity).Any(i => HowManyCanBePut(prefab, i, condition) > 0);
    }
    public sealed class EntitySpawner
    {
        public bool Removed;
        public interface IEntitySpawnInfo { }
        public sealed record ItemSpawnInfo(ItemPrefab Prefab, Inventory Inventory, float? Condition,
            Action<Item>? OnSpawned, bool SpawnIfInventoryFull) : IEntitySpawnInfo;
        public readonly Queue<ItemSpawnInfo> Pending = [];
        public readonly List<Item> Spawned = [];
        public Action<Item>? BeforeCallback;
        public bool IsInSpawnQueue(Predicate<IEntitySpawnInfo> predicate) => Pending.Any(p => predicate(p));
        public void AddItemToSpawnQueue(ItemPrefab prefab, Inventory inventory, float? condition = null,
            int? quality = null, Action<Item>? onSpawned = null, bool spawnIfInventoryFull = true) =>
            Pending.Enqueue(new(prefab, inventory, condition, onSpawned, spawnIfInventoryFull));
        public void ProcessQueue()
        {
            while (Pending.TryDequeue(out var spawn))
            {
                // The native spawner does not invoke the callback when this preflight fails.
                if (!spawn.SpawnIfInventoryFull && !spawn.Inventory.CanProbablyBePut(spawn.Prefab)) { continue; }
                var item = new Item((ushort)(100 + Spawned.Count), spawn.Prefab)
                    { MaxCondition = spawn.Prefab.Health, Condition = spawn.Condition ?? spawn.Prefab.Health };
                if (VCE_VirtualizedMagazine.ElementHelper.GetFirstComponentElementByID<VCE_VirtualizedMagazine.VirtualizedAmmoStorage>(spawn.Prefab.Identifier) is { } storage)
                { item.Components.Add(new VCE_VirtualizedMagazine.VirtualizedAmmoStorage(item, storage)); }
                Spawned.Add(item);
                if (!spawn.Inventory.RejectInsertion && spawn.Inventory.CanProbablyBePut(spawn.Prefab, item.Condition, 0))
                {
                    for (int slot = 0; slot < spawn.Inventory.Capacity; slot++)
                    {
                        if (spawn.Inventory is CharacterInventory c && c.SlotTypes[slot] != InvSlotType.Any) { continue; }
                        if (spawn.Inventory.TryPutItem(item, slot, false, false, null!)) { break; }
                    }
                }
                BeforeCallback?.Invoke(item);
                spawn.OnSpawned?.Invoke(item);
            }
            foreach (var item in Spawned.Where(i => i.IsInRemoveQueue && !i.Removed))
            {
                item.ParentInventory?.AllItems.Remove(item);
                item.ParentInventory = null;
                item.Removed = true;
            }
        }
        public void AddItemToRemoveQueue(Item item) => item.IsInRemoveQueue = true;
    }
    public class Entity
    {
        public ushort ID;
        public static EntitySpawner Spawner = new();
        public static readonly Dictionary<ushort, Item> Items = [];
        public static object? FindEntityByID(ushort id) => Items.GetValueOrDefault(id);
    }
}

namespace Barotrauma.Items.Components
{
    public class ItemComponent
    {
        public ItemComponent(Item item, ContentXElement element) { Item = item; }
        public Item Item;
        public bool IsActive, UpdateWhenBroken;
        public virtual void RemoveComponentSpecific() { }
        public void PlaySound(ActionType type) { }
        public void StopSounds(ActionType type) { }
        public interface IEventData { }
        public virtual void OnItemLoaded() { }
        public virtual void Update(float dt, Camera cam) { }
        public virtual XElement Save(XElement parent) { var saved = new XElement(GetType().Name); parent.Add(saved); return saved; }
        public virtual void Load(ContentXElement element, bool usePrefabValues, IdRemap remap, bool swap) { }
        public virtual IEventData ServerGetEventData() => null!;
        public virtual bool ValidateEventData(NetEntityEvent.IData data) => true;
        protected bool TryExtractEventData<T>(NetEntityEvent.IData data, out T value)
        {
            value = data is NetEntityEvent.Wrapper w && w.Value is T t ? t : default!;
            return value != null;
        }
        protected T ExtractEventData<T>(NetEntityEvent.IData data) => ((NetEntityEvent.Wrapper)data).Value is T t ? t : throw new Exception();
    }
    public class ItemContainer(Item item, int capacity) : ItemComponent(item, new(new XElement("ItemContainer")))
    {
        public readonly ItemInventory Inventory = new(capacity);
        public ContentXElement originalElement = new(new("ItemContainer"));
        public int MainContainerCapacity => Inventory.Capacity;
        public bool CanBeContained(Item item, int slot) => Inventory.Accepts?.Invoke(item.Prefab) ?? true;
        public int Insertions;
        public void OnItemContained(Item item)
        {
            if (!item.OnInsertedEffectsApplied) { Insertions++; item.OnInsertedEffectsApplied = true; }
        }
    }
    public partial class Projectile(Item item, ContentXElement element) : ItemComponent(item, element) { }
    public sealed class RangedWeapon(Item item, ContentXElement element) : ItemComponent(item, element) { public float Penetration; }
}

namespace Barotrauma.Networking
{
    public interface IClientSerializable { }
    public interface IServerSerializable { }
    public sealed class Client { public bool Allowed = true, InGame = true; public Character? Character; }
    public static class NetEntityEvent
    {
        public interface IData { }
        public sealed record Wrapper(ItemComponent.IEventData Value) : IData;
    }
    public interface IWriteMessage
    {
        void WriteSingle(float n); void WriteByte(byte n); void WriteUInt32(uint n); void WriteUInt16(ushort n);
        void WriteInt32(int n); void WriteString(string text);
    }
    public interface IReadMessage
    {
        float ReadSingle(); byte ReadByte(); uint ReadUInt32(); ushort ReadUInt16(); int ReadInt32(); string ReadString();
    }
    public sealed class Message : IWriteMessage, IReadMessage
    {
        private readonly MemoryStream stream = new();
        private readonly BinaryWriter writer;
        private readonly BinaryReader reader;
        public Message() { writer = new(stream); reader = new(stream); }
        public int Length => (int)stream.Length;
        public Message Rewind() { stream.Position = 0; return this; }
        public void WriteSingle(float n) => writer.Write(n);
        public float ReadSingle() => reader.ReadSingle();
        public void WriteByte(byte n) => writer.Write(n);
        public void WriteUInt32(uint n) => writer.Write(n);
        public void WriteUInt16(ushort n) => writer.Write(n);
        public void WriteInt32(int n) => writer.Write(n);
        public void WriteString(string text) => writer.Write(text);
        public byte ReadByte() => reader.ReadByte();
        public uint ReadUInt32() => reader.ReadUInt32();
        public ushort ReadUInt16() => reader.ReadUInt16();
        public int ReadInt32() => reader.ReadInt32();
        public string ReadString() => reader.ReadString();
    }
}

namespace VCE_VirtualizedMagazine
{
    public static class ElementHelper
    {
        public static ContentXElement? GetFirstComponentElementByID<T>(Identifier id) where T : ItemComponent =>
            ItemPrefab.Prefabs.TryGet(id, out var prefab)
                ? prefab.ConfigElement.Elements().FirstOrDefault(e => e.Name.LocalName.Equals(typeof(T).Name, StringComparison.OrdinalIgnoreCase))
                : null;
    }

    public sealed partial class VirtualizedMagazine(Item item) : ItemContainer(item, 1)
    {
        public readonly Stack<Identifier> LoadedAmmoIdentifiers = new();
        public readonly HashSet<Identifier> AllowedAmmoTags = ["compatible".ToIdentifier()];
        public int MaxSize = 30;
        public int LoadedCount => LoadedAmmoIdentifiers.Count;
        public Identifier TopIdentifier => LoadedAmmoIdentifiers.TryPeek(out var id) ? id : default;
        public bool ThrowOnRefresh;
        public Identifier[] LoadedAmmoIdentifiersArray
        {
            get => LoadedAmmoIdentifiers.Reverse().ToArray();
            set { foreach (var id in value) { LoadedAmmoIdentifiers.Push(id); } UpdateAmmoData(); }
        }
        public static bool PrefabHasTag(ItemPrefab prefab, IEnumerable<Identifier> tags) => tags.Any(prefab.Tags.Contains);
        public bool IsAmmoCompatible(Identifier id) => ItemPrefab.Prefabs.TryGet(id, out var prefab) &&
            (AllowedAmmoTags.Count == 0 || PrefabHasTag(prefab, AllowedAmmoTags));
        public void LoadAmmoArray(ref List<Identifier> list)
        {
            var rejected = new List<Identifier>();
            foreach (var id in list)
            {
                if (IsAmmoCompatible(id) && LoadedCount < MaxSize) { LoadedAmmoIdentifiers.Push(id); }
                else { rejected.Add(id); }
            }
            list = rejected;
            UpdateAmmoData();
        }
        public void UnLoadAmmoArray(out List<Identifier> list)
        {
            list = LoadedAmmoIdentifiers.ToList();
            LoadedAmmoIdentifiers.Clear();
            UpdateAmmoData();
        }
        public void UpdateAmmoData()
        {
            Item.Condition = LoadedCount;
            SyncAmmoState();
            if (ThrowOnRefresh) { throw new InvalidOperationException("Injected external projectile failure"); }
        }
        partial void SyncAmmoState();
    }
}

namespace VanillaComponentsExpanded
{
    public static class VCEPlugin
    {
        public static readonly Log DebugConsole = new();
        public sealed class Log : Barotrauma.Plugins.IDebugConsole { public void AddWarning(string message) { } }
    }
}

namespace Barotrauma.Plugins
{
    public interface IDebugConsole { void AddWarning(string message); }
}

namespace Barotrauma { public static class DebugConsole { public static void NewMessage(string message) { } } }

namespace Barotrauma
{
    public static class SaveUtil
    {
        public enum SaveType { Singleplayer }
        public static readonly string Folder = Path.Combine(Path.GetTempPath(), "DeepAmmoLoaderPresets-" + Guid.NewGuid());
        public static string GetSaveFolder(SaveType _) => Folder;
    }
}
namespace VCE_VirtualizedMagazine
{
    public sealed class MagazinePrefab
    {
        public static readonly List<MagazinePrefab> Prefabs = [];
        public List<Identifier> StartSection = [], MainSection = [], EndSection = [];
        public Identifier Identifier;
        public sealed record Name(string Value);
        public Name? DisplayName;
        public Identifier[] CreateAmmoArray(int size) => [];
    }
}
