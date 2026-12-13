using System.Text;
using System.Xml.Linq;
using Barotrauma.Items.Components;

namespace NpcMagazineLoadout;

/// <summary>
/// Fills VCE virtual magazines from the <c>loadoutammo</c> attribute on the item elements of NPC itemsets
/// (HumanPrefab.InitializeItem) and job loadouts (Job.InitializeJobItem). The magazine is filled when the
/// item is constructed, before it is placed in an inventory or combined into a weapon.
///
/// Magazines that are spawned outside those item sets (SpawnBlindBox and other StatusEffect spawns go through
/// EntitySpawner, which constructs the item directly) never see a spawn context. For them the patch learns the
/// ammo hints of every non-player character from the same <c>loadoutammo</c> attributes and fills empty magazines
/// after they reach the character: the owning character is resolved from the item itself one second after
/// construction, and the inventory is swept at 0.5 s / 2 s / 5 s after the first hint is learned.
///
/// Replaces the identity tables of the Lua original: there is no faction/team check, no hardcoded ammo table and
/// no job lookup. An item only gets filled when the ammo is configured in XML, so unconfigured items stay empty.
/// </summary>
internal static class NpcMagazineLoadoutPatch
{
    private const string LogPrefix = "[NpcMagazineLoadout] ";
    private const string LoadoutAmmoAttribute = "loadoutammo";
    private const float OwnerFillDelay = 1f;
    private const int MaxSweepDepth = 4;

    private static readonly Identifier LoadedAmmoProperty = new("LoadedAmmoIdentifiersArray");
    private static readonly char[] AmmoSeparators = [';', ','];
    private static readonly HashSet<string> ReportedErrors = new(StringComparer.OrdinalIgnoreCase);
    private static readonly ConditionalWeakTable<JobPrefab.JobItem, LoadoutAmmo> JobItemAmmo = new();

    /// <summary>Ammo values learned from the itemset of a spawned character, used to fill magazines spawned later.</summary>
    private static readonly ConditionalWeakTable<Character, AmmoHints> HintsByCharacter = new();

    /// <summary>
    /// Fallback ammo per NPC identity for magazines whose caliber is not covered by the itemset
    /// (blind-box weapons spawn magazines of another caliber than the itemset magazines).
    /// Only used for non-player characters and only when the itemset hints reject every candidate.
    /// </summary>
    private static readonly Dictionary<string, string[]> IdentityAmmo = new(StringComparer.OrdinalIgnoreCase)
    {
        ["deep_separatist_soldier_moderate"] = ["9x18round_lead", "545x39round_tit", "762x39round_tit", "556x45round_tit"],
        ["deep_ghost_Fearless_Vanguard"] = ["57x28round_phy", "46x30round_phy", "9x19round_FU"],
        ["deep_ghost_Fearless_Vanguard_elite"] = ["57x28round_phy", "46x30round_phy", "9x19round_FU"],
        ["deep_ghost_sniper"] = ["57x28round_phy", "338lmround_tit", "762x51round_phy"],
        ["deep_ghost_sniper_elite"] = ["57x28round_phy", "127x99round_lead", "338lmround_phy", "762x51round_M61"],
        ["deep_ghost_special_forces"] = ["57x28round_phy", "556x45round_phy"],
        ["deep_ghost_special_forces_elite"] = ["57x28round_phy", "556x45round_phy"],
        ["deep_ghost_leader"] = ["45acpround_phy", "762x51round_phy", "556x45round_phy"],
        ["deep_ghost_leader_elite"] = ["45acpround_phy", "762x51round_phy", "556x45round_phy"],
        ["deep_ghost_hunter_elite"] = ["57x28round_phy", "46x30round_fu", "556x45round_phy"],
    };

    /// <summary>Delays for rescanning a character inventory after its first hint is learned (EntitySpawner throttles spawns).</summary>
    private static readonly float[] SweepDelays = [0.5f, 2f, 5f];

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

    private sealed class AmmoHints
    {
        internal readonly List<string> Magazines = new();
        internal readonly List<string> Ammos = new();
        internal string Identity = string.Empty;
        internal bool Scheduled;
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

    private static void BeginHumanPrefabItem(Character character, HumanPrefab humanPrefab, ContentXElement itemElement, out PendingLoadout? __state)
    {
        __state = BeginItem(itemElement);
        RememberHints(character, humanPrefab, itemElement);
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
        if (stack is { Count: > 0 } && ReferenceEquals(stack.Peek().Expected, __instance.Prefab))
        {
            PendingLoadout context = stack.Peek();
            stack.Pop();
            FillMagazine(__instance, context.Ammo);
            return;
        }

        // No item-set context: the magazine was spawned directly (SpawnBlindBox, event effects, ...).
        // Its owner is unknown until it is put in an inventory, so resolve it a moment later.
        ScheduleOwnerFill(__instance);
    }

    /// <summary>Learns the ammo of an itemset magazine element so later spawns for the same character can reuse it.</summary>
    private static void RememberHints(Character character, HumanPrefab humanPrefab, ContentXElement itemElement)
    {
        if (!IsAuthoritative || character is null || character.IsPlayer) { return; }
        Identifier identity = humanPrefab is null ? Identifier.Empty : humanPrefab.Identifier;
        XAttribute? attribute = itemElement.GetAttribute(LoadoutAmmoAttribute);
        if (attribute is null)
        {
            // Keep the identity on the hints even when this element has no ammo, so the blind-box
            // fallback table can be used once a hint exists.
            if (!identity.IsEmpty && HintsByCharacter.TryGetValue(character, out AmmoHints? existing) && existing.Identity.Length == 0)
            {
                existing.Identity = identity.Value;
            }
            return;
        }
        string ammo = attribute.Value.Trim();
        if (ammo.Length == 0) { return; }
        Identifier identifier = itemElement.GetAttributeIdentifier("identifier", Identifier.Empty);
        if (identifier.IsEmpty) { return; }

        AmmoHints hints = HintsByCharacter.GetOrCreateValue(character);
        if (hints.Identity.Length == 0 && !identity.IsEmpty)
        {
            hints.Identity = identity.Value;
        }
        for (int i = 0; i < hints.Magazines.Count; i++)
        {
            if (hints.Magazines[i] == identifier.Value && hints.Ammos[i] == ammo) { return; }
        }

        hints.Magazines.Add(identifier.Value);
        hints.Ammos.Add(ammo);
        if (hints.Scheduled) { return; }

        hints.Scheduled = true;
        foreach (float delay in SweepDelays)
        {
            CoroutineManager.Invoke(() => SweepCharacter(character, hints), delay);
        }
    }

    private static void SweepCharacter(Character character, AmmoHints hints)
    {
        if (character.Removed)
        {
            HintsByCharacter.Remove(character);
            return;
        }
        Inventory? inventory = character.Inventory;
        if (inventory is null) { return; }
        SweepInventory(inventory, hints, 0);
    }

    private static void SweepInventory(Inventory inventory, AmmoHints hints, int depth)
    {
        foreach (Item item in inventory.AllItemsMod)
        {
            if (item is null || item.Removed) { continue; }
            FillFromHints(item, hints);
            if (depth < MaxSweepDepth && item.OwnInventory is { } own)
            {
                SweepInventory(own, hints, depth + 1);
            }
        }
    }

    private static void ScheduleOwnerFill(Item item)
    {
        if (!IsAuthoritative) { return; }
        if (!TryGetMagazine(item, out _, out _)) { return; }
        CoroutineManager.Invoke(() => FillFromOwner(item), OwnerFillDelay);
    }

    private static void FillFromOwner(Item item)
    {
        if (item.Removed) { return; }
        if (item.GetRootInventoryOwner() is not Character owner || owner.Removed || owner.IsPlayer) { return; }
        if (!HintsByCharacter.TryGetValue(owner, out AmmoHints? hints)) { return; }
        FillFromHints(item, hints);
    }

    /// <summary>Fills an entirely empty virtual magazine with the best hint of the character; used magazines are left alone.</summary>
    private static void FillFromHints(Item item, AmmoHints hints)
    {
        if (!TryGetMagazine(item, out ItemContainer container, out SerializableProperty property)) { return; }
        if (GetLoadedCount(container, property, item) != 0) { return; }
        int free = (int)MathF.Floor(item.MaxCondition);
        if (free <= 0) { return; }
        string value = BuildHintValue(item, hints, free);
        if (value.Length == 0) { return; }
        property.TrySetValue(container, value);
    }

    /// <summary>Prefers the ammo configured for the same magazine prefab, then the identity table, then every hint in itemset order.</summary>
    private static string BuildHintValue(Item item, AmmoHints hints, int free)
    {
        StringBuilder builder = new();
        for (int i = 0; i < hints.Magazines.Count; i++)
        {
            if (hints.Magazines[i] == item.Prefab.Identifier.Value)
            {
                AppendCandidates(builder, hints.Ammos[i], free);
            }
        }
        if (builder.Length == 0 && hints.Identity.Length > 0 && IdentityAmmo.TryGetValue(hints.Identity, out string[]? identityAmmo))
        {
            foreach (string ammo in identityAmmo)
            {
                AppendCandidates(builder, ammo, free);
            }
        }
        if (builder.Length == 0)
        {
            for (int i = 0; i < hints.Ammos.Count; i++)
            {
                AppendCandidates(builder, hints.Ammos[i], free);
            }
        }
        return builder.ToString();
    }

    private static bool TryGetMagazine(Item item, out ItemContainer container, out SerializableProperty property)
    {
        container = null!;
        property = null!;
        ItemContainer? candidate = item.OwnInventory?.Container;
        if (candidate is null) { return false; }
        if (!candidate.SerializableProperties.TryGetValue(LoadedAmmoProperty, out SerializableProperty? found)) { return false; }
        container = candidate;
        property = found;
        return true;
    }

    private static void FillMagazine(Item item, string ammoValue)
    {
        if (!TryGetMagazine(item, out ItemContainer container, out SerializableProperty property))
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
        AppendCandidates(builder, ammoValue, free);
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

    /// <summary>Repeats every candidate ammo so the magazine accepts the first compatible one and rejects the rest.</summary>
    private static void AppendCandidates(StringBuilder builder, string ammoValue, int free)
    {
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
