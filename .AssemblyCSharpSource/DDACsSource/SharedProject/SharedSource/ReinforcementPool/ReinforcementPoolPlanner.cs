using System.Collections;
using System.Reflection;
using System.Xml.Linq;

namespace DeepDivingArmory.ReinforcementPool;

internal readonly record struct PoolKey(
    Identifier NpcSetId,
    Identifier NpcId,
    CharacterTeamType TeamId,
    bool LootingIsStealing,
    Identifier ForceFriendlyWithGroup);

internal readonly record struct PoolPlanEntry(
    PoolKey Key,
    HumanPrefab Prefab,
    int Quota,
    bool Repeatable,
    int MinDepth);

/// <summary>
/// 扫描当前关卡已激活、已选中与任务挂载的 ScriptedEvent 及其 TriggerEventAction 可达子图，
/// 提取 spawnpointtag="deep_enemy_reinforce" 的滚动波次配额计划，并识别 RNGAction 互斥分支。
/// </summary>
internal static class ReinforcementPoolPlanner
{
    internal const string RequiredSpawnPointTag = "deep_enemy_reinforce";
    internal static readonly Identifier RequiredSpawnPointTagId = RequiredSpawnPointTag.ToIdentifier();
    internal const int MaxPerRepeatableKey = 2;
    internal const int MaxPerOneShotKey = 6;
    // 20 个槽位可在渊默等多波次任务中同时预备当前波 RNG 双分支 (7+8=15) 或后续连续三波 (6+6+6=18)。
    internal const int MaxTotal = 20;

    private static readonly FieldInfo? SelectedEventsField =
        AccessTools.Field(typeof(EventManager), "selectedEvents");

    private static readonly Identifier CoalitionId = "coalition".ToIdentifier();
    private static readonly Identifier FactionPlaceholder = "[faction]".ToIdentifier();

    /// <summary>严格复用原版 SpawnAction.TryFindHumanPrefab 的解析顺序。</summary>
    internal static HumanPrefab? ResolveHumanPrefab(Identifier npcSetId, Identifier npcId)
    {
        if (npcSetId.IsEmpty || npcId.IsEmpty) { return null; }
        HumanPrefab? prefab = null;
        if (Level.Loaded?.StartLocation is Location startLocation)
        {
            prefab = TryFindForFaction(npcSetId, npcId, startLocation.Faction)
                  ?? TryFindForFaction(npcSetId, npcId, startLocation.SecondaryFaction);
        }
        return prefab ?? NPCSet.Get(npcSetId, npcId, logError: false);
    }

    private static HumanPrefab? TryFindForFaction(Identifier npcSetId, Identifier npcId, Faction? faction)
    {
        if (faction == null)
        {
            return NPCSet.Get(npcSetId, npcId.Replace(FactionPlaceholder, Identifier.Empty), logError: false)
                ?? NPCSet.Get(npcSetId, npcId.Replace(FactionPlaceholder, CoalitionId), logError: false);
        }
        return NPCSet.Get(npcSetId, npcId.Replace(FactionPlaceholder, faction.Prefab.Identifier), logError: false)
            ?? NPCSet.Get(npcSetId, npcId.Replace(FactionPlaceholder, CoalitionId), logError: false);
    }

    internal static List<EventPrefab> CollectRoots(EventManager manager, out int missionCount, EventPrefab? extraRoot = null)
    {
        var roots = new List<EventPrefab>();
        var rootIds = new HashSet<Identifier>();
        missionCount = 0;

        void AddRootPrefab(EventPrefab? prefab)
        {
            if (prefab?.ConfigElement == null) { return; }
            if (rootIds.Add(prefab.Identifier)) { roots.Add(prefab); }
        }

        void AddRoot(Event? ev) => AddRootPrefab(ev?.Prefab);

        AddRootPrefab(extraRoot);
        if (Quests.ContractRuntime.GetExtraReinforceEventId() is { Length: > 0 } extraReinforceId)
        {
            AddRootPrefab(EventPrefab.FindEventPrefab(extraReinforceId.ToIdentifier(), Identifier.Empty));
        }
        foreach (Event ev in manager.ActiveEvents) { AddRoot(ev); }
        foreach (Event ev in manager.QueuedEvents) { AddRoot(ev); }

        if (GameMain.GameSession?.Missions is { } missions)
        {
            bool isCampaign = GameMain.GameSession.Campaign != null;
            foreach (Mission mission in missions)
            {
                if (mission?.Prefab?.TriggerEvents is not { Count: > 0 } triggers) { continue; }
                missionCount++;
                foreach (var trigger in triggers)
                {
                    if (trigger.CampaignOnly && !isCampaign) { continue; }
                    if (trigger.EventIdentifier.IsEmpty && trigger.EventTag.IsEmpty) { continue; }
                    EventPrefab? ep = EventPrefab.FindEventPrefab(
                        trigger.EventIdentifier,
                        trigger.EventTag,
                        mission.Prefab.ContentPackage);
                    AddRootPrefab(ep);
                }
            }
        }

        if (SelectedEventsField?.GetValue(manager) is IDictionary selectedDict)
        {
            foreach (object? value in selectedDict.Values)
            {
                if (value is IEnumerable events)
                {
                    foreach (object? item in events)
                    {
                        if (item is Event ev) { AddRoot(ev); }
                    }
                }
            }
        }

        return roots;
    }

    internal static List<PoolPlanEntry> BuildPlan(
        EventManager manager,
        out int rootCount,
        out int missionCount,
        out Dictionary<Identifier, HashSet<Identifier>> rngSiblings,
        HashSet<PoolKey>? exhaustedOneShotKeys = null,
        HashSet<Identifier>? skippedBranches = null,
        HashSet<Identifier>? finishedEventIds = null,
        EventPrefab? extraRoot = null)
    {
        var roots = CollectRoots(manager, out missionCount, extraRoot);
        rootCount = roots.Count;
        rngSiblings = new Dictionary<Identifier, HashSet<Identifier>>();
        if (roots.Count == 0) { return []; }

        var activeIds = new HashSet<Identifier>();
        foreach (Event ev in manager.ActiveEvents)
        {
            if (ev?.Prefab is { } ep) { activeIds.Add(ep.Identifier); }
        }

        // BFS 按波次深度推进：当前已激活的未完成事件从 depth=0 开始，未激活入口从 depth=1 开始。
        var visited = new HashSet<Identifier>();
        var repeatableEvents = new HashSet<Identifier>();
        var queue = new Queue<(EventPrefab Prefab, int Depth)>();
        foreach (var root in roots)
        {
            int startDepth = activeIds.Contains(root.Identifier) ? 0 : 1;
            queue.Enqueue((root, startDepth));
        }

        var demandByKey = new Dictionary<PoolKey, (HumanPrefab Prefab, int MaxWaveCount, bool Repeatable, int MinDepth)>();

        while (queue.Count > 0)
        {
            var (prefab, depth) = queue.Dequeue();
            if (skippedBranches != null && skippedBranches.Contains(prefab.Identifier)) { continue; }
            if (!visited.Add(prefab.Identifier)) { continue; }
            if (prefab.ConfigElement is not { } config) { continue; }

            bool skipSpawns = finishedEventIds != null && finishedEventIds.Contains(prefab.Identifier);
            var perEventCounts = new Dictionary<PoolKey, (HumanPrefab Prefab, int Count)>();

            // 记录该事件内所有 RNGAction 产生的互斥分支对。
            foreach (XElement rngElem in config.Descendants())
            {
                if (!rngElem.Name.LocalName.Equals("RNGAction", StringComparison.OrdinalIgnoreCase)) { continue; }
                var successIds = CollectDirectTriggerIds(rngElem, "Success", prefab.ContentPackage);
                var failureIds = CollectDirectTriggerIds(rngElem, "Failure", prefab.ContentPackage);
                if (successIds.Count > 0 && failureIds.Count > 0)
                {
                    foreach (var s in successIds)
                    {
                        foreach (var f in failureIds)
                        {
                            if (s == f) { continue; }
                            AddSiblingPair(rngSiblings, s, f);
                        }
                    }
                }
            }

            foreach (XElement elem in config.Descendants())
            {
                string name = elem.Name.LocalName;
                if (!skipSpawns && name.Equals("SpawnAction", StringComparison.OrdinalIgnoreCase))
                {
                    TryCollectSpawnAction(elem, perEventCounts);
                }
                else if (name.Equals("TriggerEventAction", StringComparison.OrdinalIgnoreCase))
                {
                    bool nextRound = ParseBool(GetAttr(elem, "nextround"), false);
                    if (nextRound) { continue; }

                    string rawId = GetAttr(elem, "identifier") ?? string.Empty;
                    string rawTag = GetAttr(elem, "eventtag") ?? string.Empty;
                    if (rawId.Length == 0 && rawTag.Length == 0) { continue; }

                    EventPrefab? target = EventPrefab.FindEventPrefab(
                        rawId.Length > 0 ? rawId.ToIdentifier() : Identifier.Empty,
                        rawTag.Length > 0 ? rawTag.ToIdentifier() : Identifier.Empty,
                        prefab.ContentPackage);
                    if (target == null) { continue; }
                    if (skippedBranches != null && skippedBranches.Contains(target.Identifier)) { continue; }

                    if (visited.Contains(target.Identifier))
                    {
                        repeatableEvents.Add(target.Identifier);
                        repeatableEvents.Add(prefab.Identifier);
                    }
                    else
                    {
                        queue.Enqueue((target, depth + 1));
                    }
                }
            }

            bool isEventRepeatable = repeatableEvents.Contains(prefab.Identifier);
            foreach (var (key, info) in perEventCounts)
            {
                if (!isEventRepeatable && exhaustedOneShotKeys != null && exhaustedOneShotKeys.Contains(key))
                {
                    continue;
                }
                if (demandByKey.TryGetValue(key, out var existing))
                {
                    demandByKey[key] = (
                        existing.Prefab,
                        Math.Max(existing.MaxWaveCount, info.Count),
                        existing.Repeatable || isEventRepeatable,
                        Math.Min(existing.MinDepth, depth));
                }
                else
                {
                    demandByKey[key] = (info.Prefab, info.Count, isEventRepeatable, depth);
                }
            }
        }

        // 二次传播：凡在循环事件中出现过的 NPC，标记 Repeatable。
        if (repeatableEvents.Count > 0)
        {
            foreach (var rootId in repeatableEvents)
            {
                var target = EventPrefab.FindEventPrefab(rootId, Identifier.Empty);
                if (target?.ConfigElement == null) { continue; }
                foreach (XElement elem in target.ConfigElement.Descendants())
                {
                    if (!elem.Name.LocalName.Equals("SpawnAction", StringComparison.OrdinalIgnoreCase)) { continue; }
                    if (!TryParseSpawnKey(elem, out PoolKey key, out _, out _)) { continue; }
                    if (demandByKey.TryGetValue(key, out var existing) && !existing.Repeatable)
                    {
                        demandByKey[key] = (existing.Prefab, existing.MaxWaveCount, true, existing.MinDepth);
                    }
                }
            }
        }

        var result = new List<PoolPlanEntry>(demandByKey.Count);
        int totalAllocated = 0;
        // 严格按波次深度优先：当前波 -> 紧邻下一波 -> 再下一波。
        foreach (var (key, info) in demandByKey
            .OrderBy(kv => kv.Value.MinDepth)
            .ThenBy(kv => kv.Value.Repeatable ? 1 : 0)
            .ThenByDescending(kv => kv.Value.MaxWaveCount))
        {
            if (totalAllocated >= MaxTotal) { break; }
            int cap = info.Repeatable
                ? Math.Min(info.MaxWaveCount, MaxPerRepeatableKey)
                : Math.Min(info.MaxWaveCount, MaxPerOneShotKey);
            int quota = Math.Clamp(cap, 0, MaxTotal - totalAllocated);
            if (quota <= 0) { continue; }
            result.Add(new PoolPlanEntry(key, info.Prefab, quota, info.Repeatable, info.MinDepth));
            totalAllocated += quota;
        }
        return result;
    }

    internal static List<PoolPlanEntry> BuildPlan(EventManager manager)
        => BuildPlan(manager, out _, out _, out _);

    /// <summary>收集可达事件内所有 SpawnAction 直接引用的物品 ID（如 deep_white_keycard、deep_reinforce_transmitter），供客户端预热大图集。</summary>
    internal static HashSet<Identifier> CollectEventSpawnItemIds(EventManager manager)
    {
        var itemIds = new HashSet<Identifier>();
        var roots = CollectRoots(manager, out _);
        var visited = new HashSet<Identifier>();
        var queue = new Queue<EventPrefab>(roots);

        while (queue.Count > 0)
        {
            var prefab = queue.Dequeue();
            if (!visited.Add(prefab.Identifier) || prefab.ConfigElement is not { } config) { continue; }
            foreach (XElement elem in config.Descendants())
            {
                string name = elem.Name.LocalName;
                if (name.Equals("SpawnAction", StringComparison.OrdinalIgnoreCase))
                {
                    string rawItem = GetAttr(elem, "itemidentifier") ?? string.Empty;
                    if (rawItem.Length > 0)
                    {
                        itemIds.Add(rawItem.ToIdentifier());
                    }
                }
                else if (name.Equals("TriggerEventAction", StringComparison.OrdinalIgnoreCase))
                {
                    if (ParseBool(GetAttr(elem, "nextround"), false)) { continue; }
                    string rawId = GetAttr(elem, "identifier") ?? string.Empty;
                    string rawTag = GetAttr(elem, "eventtag") ?? string.Empty;
                    if (rawId.Length == 0 && rawTag.Length == 0) { continue; }
                    EventPrefab? target = EventPrefab.FindEventPrefab(
                        rawId.Length > 0 ? rawId.ToIdentifier() : Identifier.Empty,
                        rawTag.Length > 0 ? rawTag.ToIdentifier() : Identifier.Empty,
                        prefab.ContentPackage);
                    if (target != null && !visited.Contains(target.Identifier))
                    {
                        queue.Enqueue(target);
                    }
                }
            }
        }
        return itemIds;
    }

    private static List<Identifier> CollectDirectTriggerIds(XElement rngElem, string branchName, ContentPackage? package)
    {
        var list = new List<Identifier>();
        foreach (XElement child in rngElem.Elements())
        {
            if (!child.Name.LocalName.Equals(branchName, StringComparison.OrdinalIgnoreCase)) { continue; }
            foreach (XElement trigger in child.Descendants())
            {
                if (!trigger.Name.LocalName.Equals("TriggerEventAction", StringComparison.OrdinalIgnoreCase)) { continue; }
                string rawId = GetAttr(trigger, "identifier") ?? string.Empty;
                string rawTag = GetAttr(trigger, "eventtag") ?? string.Empty;
                if (rawId.Length == 0 && rawTag.Length == 0) { continue; }
                EventPrefab? target = EventPrefab.FindEventPrefab(
                    rawId.Length > 0 ? rawId.ToIdentifier() : Identifier.Empty,
                    rawTag.Length > 0 ? rawTag.ToIdentifier() : Identifier.Empty,
                    package);
                if (target != null) { list.Add(target.Identifier); }
            }
        }
        return list;
    }

    private static void AddSiblingPair(Dictionary<Identifier, HashSet<Identifier>> map, Identifier a, Identifier b)
    {
        if (!map.TryGetValue(a, out var setA)) { setA = new HashSet<Identifier>(); map[a] = setA; }
        setA.Add(b);
        if (!map.TryGetValue(b, out var setB)) { setB = new HashSet<Identifier>(); map[b] = setB; }
        setB.Add(a);
    }

    private static void TryCollectSpawnAction(
        XElement elem,
        Dictionary<PoolKey, (HumanPrefab Prefab, int Count)> perEventCounts)
    {
        if (!TryParseSpawnKey(elem, out PoolKey key, out HumanPrefab? prefab, out int amount) || prefab == null)
        {
            return;
        }
        if (perEventCounts.TryGetValue(key, out var existing))
        {
            perEventCounts[key] = (existing.Prefab, existing.Count + amount);
        }
        else
        {
            perEventCounts[key] = (prefab, amount);
        }
    }

    private static bool TryParseSpawnKey(
        XElement elem,
        out PoolKey key,
        out HumanPrefab? prefab,
        out int amount)
    {
        key = default;
        prefab = null;
        amount = 1;

        string? spawnPointTag = GetAttr(elem, "spawnpointtag");
        if (!string.Equals(spawnPointTag, RequiredSpawnPointTag, StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        string rawSet = GetAttr(elem, "npcsetidentifier") ?? string.Empty;
        string rawNpc = GetAttr(elem, "npcidentifier") ?? string.Empty;
        if (rawSet.Length == 0 || rawNpc.Length == 0) { return false; }

        Identifier npcSetId = rawSet.ToIdentifier();
        Identifier npcId = rawNpc.ToIdentifier();
        prefab = ResolveHumanPrefab(npcSetId, npcId);
        if (prefab == null) { return false; }

        string? rawTeam = GetAttr(elem, "teamid") ?? GetAttr(elem, "teamtag") ?? GetAttr(elem, "team");
        CharacterTeamType teamId = CharacterTeamType.None;
        if (!string.IsNullOrEmpty(rawTeam) && Enum.TryParse(rawTeam, ignoreCase: true, out CharacterTeamType parsedTeam))
        {
            teamId = parsedTeam;
        }

        bool lootingIsStealing = ParseBool(GetAttr(elem, "lootingisstealing"), defaultValue: true);
        string rawFriendly = GetAttr(elem, "forcefriendlywithgroup") ?? string.Empty;
        Identifier friendlyGroup = rawFriendly.Length > 0 ? rawFriendly.ToIdentifier() : Identifier.Empty;

        string? rawAmount = GetAttr(elem, "amount");
        if (!string.IsNullOrEmpty(rawAmount) && int.TryParse(rawAmount, out int parsedAmount) && parsedAmount > 0)
        {
            amount = parsedAmount;
        }

        key = new PoolKey(npcSetId, npcId, teamId, lootingIsStealing, friendlyGroup);
        return true;
    }

    private static string? GetAttr(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (attr.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    private static bool ParseBool(string? value, bool defaultValue)
        => !string.IsNullOrEmpty(value) && bool.TryParse(value, out bool parsed) ? parsed : defaultValue;
}
