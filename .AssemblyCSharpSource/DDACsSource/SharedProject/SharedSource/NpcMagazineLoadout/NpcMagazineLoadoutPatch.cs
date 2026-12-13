using System.Text;
using System.Xml.Linq;
using Barotrauma.Items.Components;

namespace NpcMagazineLoadout;

/// <summary>
/// Fills VCE virtual magazines from the <c>loadoutammo</c> attribute on the item elements of NPC itemsets
/// (HumanPrefab.InitializeItem) and job loadouts (Job.InitializeJobItem). The magazine is filled when the
/// item is constructed, before it is placed in an inventory or combined into a weapon.
///
/// Replaces the identity tables of the Lua original: there is no faction/team check, no job lookup, no
/// delayed queue and no inventory rescan. An item only gets filled when its own XML element sets the
/// attribute, so unconfigured items stay empty on purpose.
/// </summary>
internal static class NpcMagazineLoadoutPatch
{
    private const string LogPrefix = "[NpcMagazineLoadout] ";
    private const string LoadoutAmmoAttribute = "loadoutammo";

    private static readonly Identifier LoadedAmmoProperty = new("LoadedAmmoIdentifiersArray");
    private static readonly char[] AmmoSeparators = [';', ','];
    private static readonly HashSet<string> ReportedErrors = new(StringComparer.OrdinalIgnoreCase);
    private static readonly ConditionalWeakTable<JobPrefab.JobItem, LoadoutAmmo> JobItemAmmo = new();

    /// <summary>Spawn context pushed by the item-set spawn methods and consumed by the Item constructor.</summary>
    [ThreadStatic] private static Stack<PendingLoadout>? pending;

    private sealed class LoadoutAmmo
    {
        internal string Value = string.Empty;
    }

    private sealed class PendingLoadout
    {
        internal ItemPrefab Expected = null!;
        internal string Ammo = string.Empty;
    }

    internal static void Install(Harmony harmony)
    {
        if (AccessTools.DeclaredConstructor(typeof(Item),
                [typeof(Microsoft.Xna.Framework.Rectangle), typeof(ItemPrefab), typeof(Submarine), typeof(bool), typeof(ushort)]) is { } itemCtor)
        {
            harmony.Patch(itemCtor, postfix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(FillOnItemCreated)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Item constructor not found; loadoutammo fill is disabled.");
            return;
        }

        if (AccessTools.DeclaredMethod(typeof(HumanPrefab), nameof(HumanPrefab.InitializeItem),
                [typeof(Character), typeof(ContentXElement), typeof(Submarine), typeof(HumanPrefab), typeof(WayPoint), typeof(Item), typeof(bool)]) is { } initializeItem)
        {
            harmony.Patch(initializeItem,
                prefix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(BeginHumanPrefabItem)),
                finalizer: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(EndItem)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "HumanPrefab.InitializeItem not found; NPC magazine fill is disabled.");
        }

        if (AccessTools.DeclaredMethod(typeof(Job), "InitializeJobItem",
                [typeof(Character), typeof(bool), typeof(JobPrefab.JobItem), typeof(IEnumerable<JobPrefab.JobItem>), typeof(WayPoint), typeof(Item)]) is { } initializeJobItem)
        {
            harmony.Patch(initializeJobItem,
                prefix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(BeginJobItem)),
                finalizer: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(EndItem)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "Job.InitializeJobItem not found; crew magazine fill is disabled.");
        }

        if (AccessTools.DeclaredConstructor(typeof(JobPrefab.JobItem),
                [typeof(ContentXElement), typeof(JobPrefab.JobItem)]) is { } jobItemCtor)
        {
            harmony.Patch(jobItemCtor, postfix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(RememberJobItemAmmo)));
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "JobPrefab.JobItem constructor not found; crew magazine fill is disabled.");
        }

        DebugConsole.NewMessage(LogPrefix + "NPC and crew magazines are filled from the loadoutammo item XML attribute on spawn.");
    }

    /// <summary>Dedicated server always simulates the authority; a single-player client does too.</summary>
    private static bool IsAuthoritative
    {
        get
        {
#if SERVER
            return true;
#else
            return !GameMain.IsMultiplayer;
#endif
        }
    }

    private static void BeginHumanPrefabItem(ContentXElement itemElement, out PendingLoadout? __state)
    {
        __state = BeginItem(itemElement);
    }

    private static PendingLoadout? BeginItem(ContentXElement itemElement)
    {
        if (!IsAuthoritative) { return null; }
        XAttribute? attribute = itemElement.GetAttribute(LoadoutAmmoAttribute);
        if (attribute is null) { return null; }

        Identifier identifier = itemElement.GetAttributeIdentifier("identifier", Identifier.Empty);
        string ammo = attribute.Value.Trim();
        if (ammo.Length == 0)
        {
            ReportOnce("empty|" + identifier.Value, "item \"" + identifier.Value + "\" has an empty loadoutammo attribute; ignored.");
            return null;
        }

        if (identifier.IsEmpty) { return null; }
        if (MapEntityPrefab.FindByIdentifier(identifier) is not ItemPrefab prefab) { return null; }

        var context = new PendingLoadout { Expected = prefab, Ammo = ammo };
        (pending ??= new Stack<PendingLoadout>()).Push(context);
        return context;
    }

    private static void BeginJobItem(Character character, bool isPvPMode, JobPrefab.JobItem jobItem, out PendingLoadout? __state)
    {
        __state = null;
        if (!IsAuthoritative) { return; }
        if (!JobItemAmmo.TryGetValue(jobItem, out LoadoutAmmo ammo)) { return; }

        Identifier identifier = jobItem.GetItemIdentifier(character.TeamID, isPvPMode);
        if (identifier.IsEmpty) { return; }
        ItemPrefab? prefab = MapEntityPrefab.FindByIdentifier(identifier) as ItemPrefab
                             ?? MapEntityPrefab.FindByName(identifier.Value) as ItemPrefab;
        if (prefab is null) { return; }

        var context = new PendingLoadout { Expected = prefab, Ammo = ammo.Value };
        (pending ??= new Stack<PendingLoadout>()).Push(context);
        __state = context;
    }

    /// <summary>Remembers the ammo of every job item element that configures cartridges, keyed by the template.</summary>
    private static void RememberJobItemAmmo(JobPrefab.JobItem __instance, ContentXElement element)
    {
        XAttribute? attribute = element.GetAttribute(LoadoutAmmoAttribute);
        if (attribute is null) { return; }
        string ammo = attribute.Value.Trim();
        if (ammo.Length == 0) { return; }

        JobItemAmmo.Remove(__instance);
        JobItemAmmo.Add(__instance, new LoadoutAmmo { Value = ammo });
    }

    /// <summary>Drops the context of a spawn method that returned without constructing its item (or threw).</summary>
    private static void EndItem(PendingLoadout? __state)
    {
        if (__state is null) { return; }
        Stack<PendingLoadout>? stack = pending;
        if (stack is { Count: > 0 } && ReferenceEquals(stack.Peek(), __state))
        {
            stack.Pop();
        }
    }

    /// <summary>Consumes the top spawn context when the item it was pushed for has just been constructed.</summary>
    private static void FillOnItemCreated(Item __instance)
    {
        Stack<PendingLoadout>? stack = pending;
        if (stack is null || stack.Count == 0) { return; }

        PendingLoadout context = stack.Peek();
        if (!ReferenceEquals(__instance.Prefab, context.Expected)) { return; }
        stack.Pop();
        FillMagazine(__instance, context.Ammo);
    }

    private static void FillMagazine(Item item, string ammoValue)
    {
        ItemContainer? container = item.OwnInventory?.Container;
        if (container is null || !container.SerializableProperties.TryGetValue(LoadedAmmoProperty, out SerializableProperty? property))
        {
            ReportOnce(item.Prefab.Identifier.Value + "|" + ammoValue,
                "loadoutammo is set on item \"" + item.Prefab.Identifier.Value + "\", which has no virtual magazine; ignored.");
            return;
        }

        int capacity = (int)MathF.Floor(item.MaxCondition);
        int loaded = GetLoadedCount(container, property, item);
        int free = capacity - loaded;
        if (free <= 0) { return; }

        StringBuilder builder = new();
        foreach (string candidate in ammoValue.Split(AmmoSeparators, StringSplitOptions.RemoveEmptyEntries))
        {
            string ammo = candidate.Trim();
            if (ammo.Length == 0) { continue; }
            for (int i = 0; i < free; i++)
            {
                if (builder.Length > 0) { builder.Append(';'); }
                builder.Append(ammo);
            }
        }

        if (builder.Length == 0)
        {
            ReportOnce(item.Prefab.Identifier.Value + "|" + ammoValue,
                "the loadoutammo value \"" + ammoValue + "\" on item \"" + item.Prefab.Identifier.Value + "\" contains no ammo identifier.");
            return;
        }

        bool set = property.TrySetValue(container, builder.ToString());
        int after = GetLoadedCount(container, property, item);
        if (!set || after <= loaded)
        {
            ReportOnce(item.Prefab.Identifier.Value + "|" + ammoValue,
                "\"" + ammoValue + "\" cannot be loaded into virtual magazine \"" + item.Prefab.Identifier.Value + "\" (unknown or incompatible ammo identifier).");
        }
    }

    /// <summary>VCE keeps Item.Condition equal to the number of loaded rounds; the save property is the exact count.</summary>
    private static int GetLoadedCount(ItemContainer container, SerializableProperty property, Item item)
    {
        if (property.GetValue(container) is Identifier[] { } loaded) { return loaded.Length; }
        return (int)MathF.Floor(item.Condition);
    }

    private static void ReportOnce(string signature, string message)
    {
        if (ReportedErrors.Add(signature))
        {
            DebugConsole.ThrowError(LogPrefix + message);
        }
    }
}
