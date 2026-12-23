using System.Diagnostics;
using System.Reflection;
using System.Text;
using Barotrauma.Extensions;
using Barotrauma.Items.Components;
using HarmonyLib;

namespace DeepDivingArmory.ReinforcementPool;

/// <summary>
/// 基于原版 <see cref="Character.DisabledByEvent"/> 的敌人增援休眠池：
/// - 仅针对 <c>spawnpointtag="deep_enemy_reinforce"</c> 且 <c>Amount == 1</c> 的人类 NPC 增援；
/// - 回合开始延迟 2.5s 后，根据当前关卡可达事件子图分帧预生成角色与装备并立即置 <c>DisabledByEvent = true</c>；
/// - 战斗中 <see cref="SpawnAction.Update"/> 命中休眠池时直接瞬移、补绑门禁/标签并启用，未命中无损回退原版生成；
/// - 回合结束或插件卸载时全部通过 <see cref="EntitySpawner.AddEntityToRemoveQueue"/> 移除（不触发 Kill 播报）。
/// </summary>
internal static class ReinforcementPool
{
    private const string LogPrefix = "[ReinforcementPool] ";
    private const string CommandNames = "deeppool";
    private const float InitialWarmupDelaySeconds = 2.5f;
    private const float RescanIntervalSeconds = 2.0f;
    private const float SpawnIntervalSeconds = 0.25f;
    private const float ItemIntervalSeconds = 0.08f;

    private static bool IsAuthority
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

    private sealed class BuildingActor
    {
        internal required PoolKey Key;
        internal required HumanPrefab Prefab;
        internal required Character Character;
        internal required Submarine? Outpost;
        internal required int RoundGen;
        internal readonly Queue<ContentXElement> PendingItems = new();
    }

    private readonly record struct BuildRequest(PoolKey Key, HumanPrefab Prefab);

    private static readonly Dictionary<PoolKey, Queue<Character>> Pools = new();
    private static readonly Dictionary<PoolKey, (HumanPrefab Prefab, int Quota, bool Repeatable)> Quotas = new();
    private static readonly Queue<BuildRequest> BuildQueue = new();
    private static readonly Dictionary<PoolKey, int> InFlightCount = new();

    private static BuildingActor? activeBuild;
    private static bool spawnInFlight;
    private static bool plannedThisRound;
    private static bool pendingRollAdvance;
    private static float warmupDelayRemaining;
    private static float rescanCooldown;
    private static float spawnCooldown;
    private static float itemCooldown;
    private static int roundGeneration;
    private static int hitCount;
    private static int missCount;
    private static int prebuiltCount;
    private static int lastRootCount;
    private static int lastMissionCount;
    private static double maxActivateMs;
    private static string maxActivateSummary = "none";
    private static readonly HashSet<Identifier> SeenActiveEventIds = new();
    private static readonly HashSet<PoolKey> ExhaustedOneShotKeys = new();
    private static readonly HashSet<Identifier> SkippedBranches = new();
    private static readonly HashSet<Identifier> FinishedEventIds = new();
    private static Dictionary<Identifier, HashSet<Identifier>> rngSiblingGroups = new();
    private static DebugConsole.Command? consoleCommand;

    private static bool membersBound;
    private static MethodInfo? reqMetMethod;
    private static MethodInfo? getSpawnPosMethod;
    private static FieldInfo? spawnedField;
    private static FieldInfo? spawnedEntityField;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? updateMethod = AccessTools.DeclaredMethod(typeof(SpawnAction), nameof(SpawnAction.Update), [typeof(float)]);
        if (updateMethod == null)
        {
            DebugConsole.ThrowError(LogPrefix + "SpawnAction.Update not found; ReinforcementPool is disabled.");
            return;
        }

        BindMembers();
        if (!membersBound)
        {
            DebugConsole.ThrowError(LogPrefix + "Failed to bind SpawnAction internals; ReinforcementPool is disabled.");
            return;
        }

        harmony.Patch(updateMethod, prefix: new HarmonyMethod(typeof(ReinforcementPool), nameof(PrefixSpawnActionUpdate)));
        RegisterCommand();
        DebugConsole.NewMessage(LogPrefix + "DisabledByEvent reinforcement pool enabled (tag=deep_enemy_reinforce).");
    }

    private static void BindMembers()
    {
        reqMetMethod = AccessTools.DeclaredMethod(typeof(SpawnAction), "PlayerCountAndMultiplayerRequirementsMet", Type.EmptyTypes);
        getSpawnPosMethod = AccessTools.DeclaredMethod(typeof(SpawnAction), "GetSpawnPos", Type.EmptyTypes);
        spawnedField = AccessTools.DeclaredField(typeof(SpawnAction), "spawned");
        spawnedEntityField = AccessTools.DeclaredField(typeof(SpawnAction), "spawnedEntity");

        membersBound = reqMetMethod != null
            && getSpawnPosMethod != null
            && spawnedField != null
            && spawnedEntityField != null;
    }

    private static void RegisterCommand()
    {
        if (consoleCommand != null) { return; }
        consoleCommand = new DebugConsole.Command(
            CommandNames,
            "Inspect or clear the DDA reinforcement pool: deeppool status|clear",
            ExecuteCommand,
            () => [new[] { "status", "clear" }]);
        DebugConsole.Commands.Add(consoleCommand);
    }

    private static void ExecuteCommand(string[] args)
    {
        string sub = args.Length > 0 ? args[0].ToLowerInvariant() : "status";
        if (sub == "clear")
        {
            if (!IsAuthority)
            {
                DebugConsole.NewMessage(LogPrefix + "Only authority can clear the pool.", Color.Orange);
                return;
            }
            int removed = ReleaseAllPooledCharacters();
            BuildQueue.Clear();
            InFlightCount.Clear();
            DebugConsole.NewMessage(LogPrefix + $"Cleared {removed} dormant reinforcement(s).");
            return;
        }

        var sb = new StringBuilder();
        int totalDormant = Pools.Values.Sum(q => q.Count);
        sb.Append($"{LogPrefix}authority={IsAuthority} planned={plannedThisRound} missions={lastMissionCount} roots={lastRootCount} " +
                  $"dormant={totalDormant}/{ReinforcementPoolPlanner.MaxTotal} " +
                  $"queued={BuildQueue.Count} building={(activeBuild != null || spawnInFlight ? 1 : 0)} " +
                  $"prebuilt={prebuiltCount} hits={hitCount} misses={missCount} maxAct={maxActivateMs:F2}ms");
        DebugConsole.NewMessage(sb.ToString());
        if (maxActivateMs > 0.0)
        {
            DebugConsole.NewMessage($"  peak: {maxActivateSummary}");
        }

        foreach (var (key, info) in Quotas)
        {
            int ready = Pools.TryGetValue(key, out var q) ? q.Count : 0;
            int inflight = InFlightCount.GetValueOrDefault(key);
            DebugConsole.NewMessage(
                $"  - {key.NpcSetId}:{key.NpcId} team={key.TeamId} lootSteal={key.LootingIsStealing} " +
                $"ready={ready}/{info.Quota} inflight={inflight} repeatable={info.Repeatable}");
        }
    }

    internal static void OnRoundStarted()
    {
        ClearRound();
        if (!membersBound || !IsAuthority) { return; }
        warmupDelayRemaining = InitialWarmupDelaySeconds;
    }

    internal static void Update(float deltaTime)
    {
        if (!membersBound || !IsAuthority) { return; }
        if (GameMain.GameSession is not { IsRunning: true, EventManager: { } manager }) { return; }
        if (Entity.Spawner == null) { return; }

        if (!plannedThisRound)
        {
            warmupDelayRemaining -= deltaTime;
            if (warmupDelayRemaining > 0f) { return; }
            plannedThisRound = true;
            rescanCooldown = RescanIntervalSeconds;
            BuildRoundPlan(manager, extraRoot: null);
        }
        else if (pendingRollAdvance)
        {
            pendingRollAdvance = false;
            rescanCooldown = RescanIntervalSeconds;
            BuildRoundPlan(manager, extraRoot: null);
        }
        else
        {
            rescanCooldown -= deltaTime;
            if (rescanCooldown <= 0f)
            {
                rescanCooldown = RescanIntervalSeconds;
                TryRescanForNewEvents(manager);
            }
        }

        if (activeBuild != null)
        {
            itemCooldown -= deltaTime;
            if (itemCooldown <= 0f)
            {
                itemCooldown = ItemIntervalSeconds;
                StepActiveBuild();
            }
            return;
        }

        if (spawnInFlight || BuildQueue.Count == 0) { return; }

        spawnCooldown -= deltaTime;
        if (spawnCooldown > 0f) { return; }
        spawnCooldown = SpawnIntervalSeconds;

        StartNextBuild();
    }

    private static void TryRescanForNewEvents(EventManager manager)
    {
        bool foundNew = false;
        foreach (Event ev in manager.ActiveEvents)
        {
            if (ev?.Prefab is not { } prefab) { continue; }
            if (SeenActiveEventIds.Add(prefab.Identifier))
            {
                foundNew = true;
                MarkSkippedRngSiblings(prefab.Identifier);
            }
        }
        foreach (Event ev in manager.FinishedEvents)
        {
            if (ev?.Prefab is { } prefab && FinishedEventIds.Add(prefab.Identifier))
            {
                foundNew = true;
            }
        }
        if (foundNew)
        {
            BuildRoundPlan(manager, extraRoot: null);
        }
    }

    private static void MarkSkippedRngSiblings(Identifier chosenEventId)
    {
        if (!rngSiblingGroups.TryGetValue(chosenEventId, out var siblings)) { return; }
        foreach (var siblingId in siblings)
        {
            if (!SeenActiveEventIds.Contains(siblingId))
            {
                SkippedBranches.Add(siblingId);
            }
        }
    }

    private static void BuildRoundPlan(EventManager manager, EventPrefab? extraRoot)
    {
        foreach (Event ev in manager.ActiveEvents)
        {
            if (ev?.Prefab is { } prefab)
            {
                SeenActiveEventIds.Add(prefab.Identifier);
                MarkSkippedRngSiblings(prefab.Identifier);
            }
        }
        foreach (Event ev in manager.FinishedEvents)
        {
            if (ev?.Prefab is { } prefab) { FinishedEventIds.Add(prefab.Identifier); }
        }

        var plan = ReinforcementPoolPlanner.BuildPlan(
            manager,
            out int rootCount,
            out int missionCount,
            out var discoveredSiblings,
            ExhaustedOneShotKeys,
            SkippedBranches,
            FinishedEventIds,
            extraRoot);

        lastRootCount = rootCount;
        lastMissionCount = missionCount;
        rngSiblingGroups = discoveredSiblings;

        // 再次用最新发现的 RNG 兄弟组淘汰未抽中分支，释放其独占的休眠角色以腾出名额。
        bool skippedChanged = false;
        foreach (var activeId in SeenActiveEventIds)
        {
            if (!rngSiblingGroups.TryGetValue(activeId, out var siblings)) { continue; }
            foreach (var sib in siblings)
            {
                if (!SeenActiveEventIds.Contains(sib) && SkippedBranches.Add(sib))
                {
                    skippedChanged = true;
                }
            }
        }
        if (skippedChanged)
        {
            plan = ReinforcementPoolPlanner.BuildPlan(
                manager,
                out rootCount,
                out missionCount,
                out discoveredSiblings,
                ExhaustedOneShotKeys,
                SkippedBranches,
                FinishedEventIds,
                extraRoot);
            lastRootCount = rootCount;
            lastMissionCount = missionCount;
            rngSiblingGroups = discoveredSiblings;
        }

        var desiredKeys = new HashSet<PoolKey>();
        foreach (var entry in plan) { desiredKeys.Add(entry.Key); }

        // 回收已不在滚动窗口内的未激活休眠角色（如未被抽中的 RNG 分支），腾出槽位给下一波。
        PruneUnwantedCharacters(desiredKeys);

        int reserved = TotalReservedCount();
        foreach (var entry in plan)
        {
            Quotas[entry.Key] = (entry.Prefab, entry.Quota, entry.Repeatable);
            if (!Pools.TryGetValue(entry.Key, out var queue))
            {
                queue = new Queue<Character>();
                Pools[entry.Key] = queue;
            }
            int current = queue.Count + InFlightCount.GetValueOrDefault(entry.Key);
            while (current < entry.Quota && reserved < ReinforcementPoolPlanner.MaxTotal)
            {
                EnqueueBuild(entry.Key, entry.Prefab);
                current++;
                reserved++;
            }
        }
    }

    private static void PruneUnwantedCharacters(HashSet<PoolKey> desiredKeys)
    {
        var spawner = Entity.Spawner;
        if (BuildQueue.Count > 0)
        {
            var kept = new List<BuildRequest>(BuildQueue.Count);
            while (BuildQueue.Count > 0)
            {
                var req = BuildQueue.Dequeue();
                if (desiredKeys.Contains(req.Key))
                {
                    kept.Add(req);
                }
                else
                {
                    DecrementInFlight(req.Key);
                }
            }
            foreach (var req in kept) { BuildQueue.Enqueue(req); }
        }

        var staleKeys = new List<PoolKey>();
        foreach (var (key, queue) in Pools)
        {
            if (desiredKeys.Contains(key)) { continue; }
            while (queue.Count > 0)
            {
                Character c = queue.Dequeue();
                if (c is { Removed: false, DisabledByEvent: true })
                {
                    spawner?.AddEntityToRemoveQueue(c);
                }
            }
            staleKeys.Add(key);
        }
        foreach (var key in staleKeys)
        {
            Pools.Remove(key);
            Quotas.Remove(key);
        }
    }

    private static void EnqueueBuild(PoolKey key, HumanPrefab prefab)
    {
        BuildQueue.Enqueue(new BuildRequest(key, prefab));
        InFlightCount[key] = InFlightCount.GetValueOrDefault(key) + 1;
    }

    private static int TotalReservedCount()
    {
        int ready = 0;
        foreach (var q in Pools.Values) { ready += q.Count; }
        int inflight = 0;
        foreach (var c in InFlightCount.Values) { inflight += c; }
        return ready + inflight;
    }

    private static void StartNextBuild()
    {
        var spawner = Entity.Spawner;
        if (spawner == null || BuildQueue.Count == 0) { return; }

        BuildRequest req = BuildQueue.Dequeue();
        int gen = roundGeneration;
        Submarine? outpost = Level.Loaded?.StartOutpost;
        Vector2 parkPos = outpost?.WorldPosition ?? Vector2.Zero;

        CharacterInfo info;
        try
        {
            info = req.Prefab.CreateCharacterInfo();
        }
        catch (Exception ex)
        {
            DecrementInFlight(req.Key);
            DebugConsole.AddWarning(LogPrefix + $"Failed to create CharacterInfo for {req.Key.NpcSetId}:{req.Key.NpcId}: {ex.Message}");
            return;
        }

        spawnInFlight = true;
        spawner.AddCharacterToSpawnQueue(CharacterPrefab.HumanSpeciesName, parkPos, info, onSpawn: newCharacter =>
        {
            if (gen != roundGeneration)
            {
                if (newCharacter is { Removed: false }) { Entity.Spawner?.AddEntityToRemoveQueue(newCharacter); }
                return;
            }

            spawnInFlight = false;
            if (newCharacter == null || newCharacter.Removed)
            {
                DecrementInFlight(req.Key);
                return;
            }

            try
            {
                newCharacter.DisableCreatureSaving = true;
                newCharacter.HumanPrefab = req.Prefab;
                newCharacter.SetOriginalTeamAndChangeTeam(req.Key.TeamId, processImmediately: true);
                newCharacter.EnableDespawn = false;
                newCharacter.DisabledByEvent = true;

                var building = new BuildingActor
                {
                    Key = req.Key,
                    Prefab = req.Prefab,
                    Character = newCharacter,
                    Outpost = outpost,
                    RoundGen = gen
                };

                if (req.Prefab.ItemSets is { Count: > 0 })
                {
                    var selected = ToolBox.SelectWeightedRandom(req.Prefab.ItemSets, it => it.commonness, Rand.RandSync.Unsynced).element;
                    if (selected != null)
                    {
                        foreach (ContentXElement itemElement in selected.GetChildElements("item"))
                        {
                            int amount = itemElement.GetAttributeInt("amount", 1);
                            for (int i = 0; i < amount; i++)
                            {
                                building.PendingItems.Enqueue(itemElement);
                            }
                        }
                    }
                }

                activeBuild = building;
                itemCooldown = 0f;
            }
            catch (Exception ex)
            {
                DecrementInFlight(req.Key);
                if (!newCharacter.Removed) { Entity.Spawner?.AddEntityToRemoveQueue(newCharacter); }
                DebugConsole.AddWarning(LogPrefix + $"Failed to stage dormant NPC {req.Key.NpcSetId}:{req.Key.NpcId}: {ex.Message}");
            }
        });
    }

    private static void StepActiveBuild()
    {
        var build = activeBuild;
        if (build == null) { return; }

        if (build.RoundGen != roundGeneration || build.Character.Removed || build.Character.IsDead)
        {
            activeBuild = null;
            DecrementInFlight(build.Key);
            if (!build.Character.Removed) { Entity.Spawner?.AddEntityToRemoveQueue(build.Character); }
            return;
        }

        if (build.PendingItems.Count > 0)
        {
            ContentXElement itemElement = build.PendingItems.Dequeue();
            try
            {
                HumanPrefab.InitializeItem(build.Character, itemElement, build.Outpost, build.Prefab, spawnPoint: null, createNetworkEvents: true);
            }
            catch (Exception ex)
            {
                DebugConsole.AddWarning(LogPrefix + $"InitializeItem failed for {build.Key.NpcSetId}:{build.Key.NpcId}: {ex.Message}");
            }
            return;
        }

        // 所有装备就绪，再次确保休眠标记生效后入池。
        activeBuild = null;
        DecrementInFlight(build.Key);
        if (!build.Character.DisabledByEvent)
        {
            build.Character.DisabledByEvent = true;
        }
        if (build.Character.Inventory != null)
        {
            foreach (Item item in build.Character.Inventory.FindAllItems(recursive: true))
            {
                item.IsActive = false;
            }
        }
        if (!Pools.TryGetValue(build.Key, out var queue))
        {
            queue = new Queue<Character>();
            Pools[build.Key] = queue;
        }
        queue.Enqueue(build.Character);
        prebuiltCount++;
    }

    private static void DecrementInFlight(PoolKey key)
    {
        if (!InFlightCount.TryGetValue(key, out int count)) { return; }
        if (count <= 1) { InFlightCount.Remove(key); }
        else { InFlightCount[key] = count - 1; }
    }

    private static bool PrefixSpawnActionUpdate(SpawnAction __instance)
    {
        if (!membersBound || !IsAuthority) { return true; }
        if (__instance.SpawnPointTag != ReinforcementPoolPlanner.RequiredSpawnPointTagId) { return true; }
        if (__instance.Amount != 1) { return true; }
        if (__instance.NPCSetIdentifier.IsEmpty || __instance.NPCIdentifier.IsEmpty) { return true; }
        if (spawnedField!.GetValue(__instance) is true) { return true; }
        if (reqMetMethod!.Invoke(__instance, null) is not true) { return true; }

        HumanPrefab? humanPrefab = ReinforcementPoolPlanner.ResolveHumanPrefab(__instance.NPCSetIdentifier, __instance.NPCIdentifier);
        if (humanPrefab == null) { return true; }

        if (!__instance.AllowDuplicates &&
            Character.CharacterList.Any(c =>
                c.Info?.HumanPrefabIds.NpcIdentifier == __instance.NPCIdentifier &&
                c.Info?.HumanPrefabIds.NpcSetIdentifier == __instance.NPCSetIdentifier))
        {
            spawnedField.SetValue(__instance, true);
            return false;
        }

        var key = new PoolKey(
            __instance.NPCSetIdentifier,
            __instance.NPCIdentifier,
            __instance.TeamID,
            __instance.LootingIsStealing,
            __instance.ForceFriendlyWithGroup);

        Character? character = TryDequeueReady(key);
        if (character == null)
        {
            missCount++;
            // 若该事件由外部/控制台动态触发未进初始规划，立即补扫其后续需求。
            if (GameMain.GameSession?.EventManager is { } mgr && __instance.ParentEvent?.Prefab is { } ep &&
                SeenActiveEventIds.Add(ep.Identifier))
            {
                BuildRoundPlan(mgr, ep);
            }
            return true;
        }

        if (getSpawnPosMethod!.Invoke(__instance, null) is not ISpatialEntity spawnPos)
        {
            // 没有可用出生点：将角色放回池中，交给原版流程等待或输出提示。
            Pools[key].Enqueue(character);
            return true;
        }

        Vector2 worldPos = SpawnAction.OffsetSpawnPos(spawnPos.WorldPosition, Rand.Range(0.0f, __instance.Offset), __instance.PosOffset);

        ActivateCharacter(__instance, humanPrefab, character, spawnPos, worldPos);
        hitCount++;

        // 若属循环波次且存量不足，加入低优先级补建队列；非循环波次消耗完后腾出名额滚动预热后续波次。
        if (Quotas.TryGetValue(key, out var quotaInfo))
        {
            int ready = Pools.TryGetValue(key, out var q) ? q.Count : 0;
            int inflight = InFlightCount.GetValueOrDefault(key);
            if (quotaInfo.Repeatable)
            {
                if (ready + inflight < quotaInfo.Quota && TotalReservedCount() < ReinforcementPoolPlanner.MaxTotal)
                {
                    EnqueueBuild(key, humanPrefab);
                }
            }
            else if (ready + inflight == 0)
            {
                ExhaustedOneShotKeys.Add(key);
                pendingRollAdvance = true;
            }
        }
        return false;
    }

    private static Character? TryDequeueReady(PoolKey key)
    {
        if (!Pools.TryGetValue(key, out var queue)) { return null; }
        while (queue.Count > 0)
        {
            Character c = queue.Dequeue();
            if (c != null && !c.Removed && !c.IsDead && c.DisabledByEvent)
            {
                return c;
            }
        }
        return null;
    }

    private static void ActivateCharacter(
        SpawnAction action,
        HumanPrefab humanPrefab,
        Character character,
        ISpatialEntity spawnPos,
        Vector2 worldPos)
    {
        long t0 = Stopwatch.GetTimestamp();
        character.DisableCreatureSaving = action.DisableCreatureSaving;
        character.HumanPrefab = humanPrefab;
        character.SetOriginalTeamAndChangeTeam(action.TeamID, processImmediately: true);
        character.EnableDespawn = false;

        if (character.Inventory != null)
        {
            var wayPoint = spawnPos as WayPoint;
            if (action.LootingIsStealing)
            {
                foreach (Item item in character.Inventory.FindAllItems(recursive: true))
                {
                    item.SpawnedInNonPlayerOutpostOrSubmarine = true;
                    item.AllowStealing = false;
                }
            }
            if (wayPoint != null)
            {
                foreach (Item item in character.Inventory.AllItems)
                {
                    if (item?.GetComponent<IdCard>() is { } idCard)
                    {
                        idCard.Initialize(wayPoint, character);
                    }
                }
            }
        }
        long tItems = Stopwatch.GetTimestamp();

        humanPrefab.InitializeCharacter(character, spawnPos);
        long tInit = Stopwatch.GetTimestamp();
        character.TeleportTo(worldPos);
        long tTp = Stopwatch.GetTimestamp();
        character.DisabledByEvent = false;
        character.Enabled = true;
        long tEnable = Stopwatch.GetTimestamp();

        if (!action.TargetTag.IsEmpty)
        {
            action.ParentEvent.AddTarget(action.TargetTag, character);
        }

        spawnedEntityField!.SetValue(action, character);
        spawnedField!.SetValue(action, true);

        if (Level.Loaded?.StartOutpost?.Info is { } outpostInfo)
        {
            outpostInfo.AddOutpostNPC(character);
        }

#if SERVER
        character.LoadTalents();
        GameMain.NetworkMember?.CreateEntityEvent(character, new Character.UpdateTalentsEventData());
#endif
        GameMain.GameSession?.EventManager?.EntitySpawned(character);
        long tEnd = Stopwatch.GetTimestamp();

        double scale = 1000.0 / Stopwatch.Frequency;
        double totalMs = (tEnd - t0) * scale;
        if (totalMs > maxActivateMs)
        {
            maxActivateMs = totalMs;
            maxActivateSummary =
                $"{action.NPCSetIdentifier}:{action.NPCIdentifier} total={totalMs:F2}ms " +
                $"items={(tItems - t0) * scale:F2} initChar={(tInit - tItems) * scale:F2} " +
                $"tp={(tTp - tInit) * scale:F2} enable={(tEnable - tTp) * scale:F2} post={(tEnd - tEnable) * scale:F2}";
        }
    }

    private static int ReleaseAllPooledCharacters()
    {
        int removed = 0;
        var spawner = Entity.Spawner;
        if (activeBuild != null)
        {
            if (activeBuild.Character is { Removed: false } buildingChar)
            {
                spawner?.AddEntityToRemoveQueue(buildingChar);
                removed++;
            }
            activeBuild = null;
        }
        foreach (var queue in Pools.Values)
        {
            while (queue.Count > 0)
            {
                Character c = queue.Dequeue();
                if (c is { Removed: false })
                {
                    spawner?.AddEntityToRemoveQueue(c);
                    removed++;
                }
            }
        }
        Pools.Clear();
        return removed;
    }

    internal static void ClearRound()
    {
        roundGeneration++;
        plannedThisRound = false;
        pendingRollAdvance = false;
        spawnInFlight = false;
        warmupDelayRemaining = 0f;
        rescanCooldown = 0f;
        spawnCooldown = 0f;
        itemCooldown = 0f;
        hitCount = 0;
        missCount = 0;
        prebuiltCount = 0;
        lastRootCount = 0;
        lastMissionCount = 0;
        maxActivateMs = 0.0;
        maxActivateSummary = "none";
        SeenActiveEventIds.Clear();
        ExhaustedOneShotKeys.Clear();
        SkippedBranches.Clear();
        FinishedEventIds.Clear();
        rngSiblingGroups.Clear();
        BuildQueue.Clear();
        InFlightCount.Clear();
        Quotas.Clear();
        ReleaseAllPooledCharacters();
    }

    internal static void Dispose()
    {
        ClearRound();
        if (consoleCommand != null)
        {
            DebugConsole.Commands.Remove(consoleCommand);
            consoleCommand = null;
        }
    }
}
