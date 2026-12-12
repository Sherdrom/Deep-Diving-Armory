using System.Text;
using Barotrauma.Items.Components;

namespace NpcMagazineLoadout;

/// <summary>
/// Fills VCE virtual magazines of freshly spawned NPCs and crew members with the rounds configured
/// for their identity. Ported from Lua/Scripts/PeachTechnology/AmmoFill/NpcMagazineLoadout.lua.
///
/// Two spawn paths are queued (HumanPrefab.InitializeItem for npcsets, Job.GiveJobItems for the player
/// start and new hires) and processed 0.5 s later from the update hook, because the ItemSet items and
/// the magazine's inner virtual container do not exist yet when the postfix runs. Magazines are found by
/// the deep_virtualmagazine tag, including ones nested inside weapons and bags (the Lua relied on the
/// same recursive walk). Only the authority fills: dedicated server always, client only in single player.
///
/// Kept from the Lua original: identities without a config entry stay empty (no DefaultAmmo), Team1
/// characters are skipped unless whitelisted, and a magazine that is already full is left alone, so
/// repeated passes are idempotent.
///
/// Deviation: the Lua exposed NpcMagazineLoadout.RequeueCharacter so SpawnBlindBox could ask for a second
/// pass after its asynchronous spawn. LuaCs only allows registering Barotrauma.* types from Lua, so that
/// bridge is unavailable; instead every queued character is processed up to three times within the first
/// 5 seconds, which covers the entity spawner's budget delay without keeping a permanent watcher.
/// </summary>
internal static class NpcMagazineLoadoutPatch
{
    private const string LogPrefix = "[NpcMagazineLoadout] ";

    private static readonly Identifier LoadedAmmoProperty = new("LoadedAmmoIdentifiersArray");

    /// <summary>Extra passes after the first one, measured from the postfix (see the class comment).</summary>
    private static readonly float[] RetryDelays = [2f, 5f];

    private static readonly Dictionary<Character, string> Identities = [];
    private static readonly Dictionary<Character, string[]?> Preferences = [];
    private static readonly Dictionary<Character, (double DueTime, int Pass)> Pending = [];
    private static readonly HashSet<Character> Queued = [];

    internal static void Install(Harmony harmony)
    {
        var patched = 0;
        MethodInfo? initializeItem = AccessTools.DeclaredMethod(typeof(HumanPrefab), nameof(HumanPrefab.InitializeItem),
            [typeof(Character), typeof(ContentXElement), typeof(Submarine), typeof(HumanPrefab), typeof(WayPoint), typeof(Item), typeof(bool)]);
        if (initializeItem is null)
        {
            DebugConsole.ThrowError(LogPrefix + "HumanPrefab.InitializeItem not found; NPC magazines stay empty.");
        }
        else
        {
            harmony.Patch(initializeItem, postfix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(QueueOnInitializeItem)));
            patched++;
        }

        MethodInfo? giveJobItems = AccessTools.DeclaredMethod(typeof(Job), nameof(Job.GiveJobItems),
            [typeof(Character), typeof(bool), typeof(WayPoint)]);
        if (giveJobItems is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Job.GiveJobItems not found; crew magazines stay empty.");
        }
        else
        {
            harmony.Patch(giveJobItems, postfix: new HarmonyMethod(typeof(NpcMagazineLoadoutPatch), nameof(QueueOnGiveJobItems)));
            patched++;
        }

        if (patched == 0) { return; }
        DebugConsole.NewMessage(LogPrefix + "fills NPC and crew virtual magazines by identity after spawn.");
    }

    /// <summary>Single player still simulates the authority on the client, so run there and on servers.</summary>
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

    /// <summary>Runs once per item of an NPC's ItemSet; the npcset identity is the humanPrefab parameter.</summary>
    private static void QueueOnInitializeItem(Character? character, HumanPrefab? humanPrefab)
    {
        if (!IsAuthoritative) { return; }
        if (character is null || character.Removed || !character.IsHuman || !character.IsBot) { return; }

        string identity = humanPrefab?.Identifier.Value ?? character.Prefab.Identifier.Value;
        if (character.TeamID == CharacterTeamType.Team1 && !NpcMagazineLoadoutRule.IsTeam1Allowed(identity)) { return; }

        string[]? preference = NpcMagazineLoadoutRule.GetNpcAmmo(identity);
        if (preference is null && !NpcMagazineLoadoutRule.HasOverrides) { return; }

        Queue(character, identity, preference);
    }

    /// <summary>Player start / new hire loadout; this path includes the player, so no bot or team filter.</summary>
    private static void QueueOnGiveJobItems(Job? __instance, Character? character)
    {
        if (!IsAuthoritative) { return; }
        if (character is null || character.Removed || !character.IsHuman) { return; }
        if (__instance?.Prefab is null) { return; }

        string jobIdentifier = __instance.Prefab.Identifier.Value;
        string[]? preference = NpcMagazineLoadoutRule.GetCrewAmmo(jobIdentifier);
        if (preference is null && !NpcMagazineLoadoutRule.HasOverrides) { return; }

        Queue(character, "crew_" + jobIdentifier, preference);
    }

    /// <summary>Insertion order does not matter, the queue is drained by due time.</summary>
    private static void Queue(Character character, string identity, string[]? preference)
    {
        if (!Queued.Add(character)) { return; }

        Identities[character] = identity;
        Preferences[character] = preference;
        Pending[character] = (Timing.TotalTime + NpcMagazineLoadoutRule.ProcessDelay, 0);
    }

    /// <summary>Per-frame drain of the delayed queue (the Lua used a think hook).</summary>
    internal static void Update(float deltaTime)
    {
        if (Pending.Count == 0) { return; }

        double now = Timing.TotalTime;
        List<Character>? due = null;
        foreach ((Character character, (double dueTime, int pass)) in Pending)
        {
            if (now < dueTime) { continue; }
            (due ??= []).Add(character);
        }
        if (due is null) { return; }

        foreach (Character character in due)
        {
            (double dueTime, int pass) = Pending[character];
            Pending.Remove(character);
            ProcessCharacter(character);

            if (pass < RetryDelays.Length && !character.Removed)
            {
                Pending[character] = (dueTime + RetryDelays[pass], pass + 1);
            }
            else
            {
                Queued.Remove(character);
            }
        }
    }

    internal static void Clear()
    {
        Identities.Clear();
        Preferences.Clear();
        Pending.Clear();
        Queued.Clear();
    }

    private static void ProcessCharacter(Character character)
    {
        if (character is null || character.Removed || !character.IsHuman) { return; }
        CharacterInventory? inventory = character.Inventory;
        if (inventory is null) { return; }

        string identity = Identities.TryGetValue(character, out string? known) ? known : character.Prefab.Identifier.Value;
        string[]? preference = Preferences.TryGetValue(character, out string[]? stored) ? stored : null;

        List<Item> magazines = [];
        CollectMagazines(inventory, magazines, []);
        foreach (Item magazine in magazines)
        {
            ProcessMagazine(magazine, preference);
        }

        Trace(identity + " processed, magazines=" + magazines.Count);
    }

    private static void CollectMagazines(Inventory inventory, List<Item> result, HashSet<Item> visited)
    {
        foreach (Item item in inventory.AllItemsMod)
        {
            if (item is null || item.Removed || !visited.Add(item)) { continue; }
            if (item.HasTag(NpcMagazineLoadoutRule.MagazineTagId)) { result.Add(item); }
            if (item.OwnInventory is { } ownInventory)
            {
                CollectMagazines(ownInventory, result, visited);
            }
        }
    }

    /// <summary>
    /// One TrySetValue call per magazine. Each candidate is repeated to fill every free slot, exactly like
    /// the Lua (the VCE setter takes the first compatible round and syncs the whole array once).
    /// </summary>
    private static bool ProcessMagazine(Item item, string[]? preference)
    {
        string[]? candidates = NpcMagazineLoadoutRule.TryGetOverride(item.Prefab.Identifier.Value, out string ammo)
            ? [ammo]
            : preference;
        if (candidates is null || candidates.Length == 0) { return false; }

        float before = item.Condition;
        int remaining = (int)MathF.Floor(item.MaxCondition) - (int)MathF.Floor(before);
        if (remaining <= 0) { return false; }

        ItemContainer? container = item.OwnInventory?.Container;
        if (container?.SerializableProperties is not { } properties) { return false; }
        if (!properties.TryGetValue(LoadedAmmoProperty, out SerializableProperty? property)) { return false; }

        StringBuilder builder = new();
        for (int i = 0; i < candidates.Length; i++)
        {
            for (int n = 0; n < remaining; n++)
            {
                if (i > 0 || n > 0) { builder.Append(';'); }
                builder.Append(candidates[i]);
            }
        }

        return property.TrySetValue(container, builder.ToString()) && item.Condition > before;
    }

    private static void Trace(string message)
    {
        // The Lua had a Debug switch; keep it off in release without unreachable-code warnings.
        if (DebugLogging) { DebugConsole.NewMessage(LogPrefix + message); }
    }

    private static readonly bool DebugLogging = false;
}
