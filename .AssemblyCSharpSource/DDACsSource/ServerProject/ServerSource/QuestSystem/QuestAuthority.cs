using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

public static partial class QuestRuntime
{
    private static bool CanDeliver(Item item)
    {
        if (item.Removed || item.IdFreed || item.IsInRemoveQueue || item.Condition <= 0 || item.OwnInventories.Any(i => i.AllItems.Any())) { return false; }
        var owner = item.GetRootInventoryOwner();
        return owner is Character c ? c.IsOnPlayerTeam && !c.IsDead && !c.DisabledByEvent :
            owner.Submarine != null && owner.Submarine == Submarine.MainSub;
    }

    private static bool RefreshStock()
    {
        var targets = State.Active.Keys.Where(Rules.Quests.ContainsKey).SelectMany(id => Rules.Quests[id].Objectives)
            .Where(o => o.Type == ObjectiveType.DeliverItem).Select(o => o.Target).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var counts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        if (targets.Count > 0)
        {
            foreach (var item in Item.ItemList)
            {
                string id = item.Prefab.Identifier.Value;
                if (targets.Contains(id) && CanDeliver(item)) { counts[id] = counts.GetValueOrDefault(id) + 1; }
            }
        }
        if (counts.Count == State.Stock.Count && counts.All(p => State.Stock.GetValueOrDefault(p.Key) == p.Value)) { return false; }
        State.Stock.Clear();
        foreach (var pair in counts) { State.Stock.Add(pair.Key, pair.Value); }
        return true;
    }

    private static int TakeItems(string target, int remaining, Character actor)
    {
        if (Entity.Spawner is not { } spawner) { return 0; }
        var items = Item.ItemList.Where(i => i.Prefab.Identifier == target && CanDeliver(i))
            .OrderByDescending(i => i.GetRootInventoryOwner() == actor).ThenBy(i => i.ID).Take(remaining);
        int taken = 0;
        foreach (var item in items)
        {
            spawner.AddEntityToRemoveQueue(item);
            if (item.IsInRemoveQueue) { taken++; }
        }
        return taken;
    }

    /// <summary>优先使用船上的货物生成点（Cargo），次选船员生成点（Human），返回潜艇本地坐标（对齐 RecyclerServer）。</summary>
    private static bool TryFindShipCargoSpawnPoint(Submarine submarine, out Vector2 spawnPos)
    {
        spawnPos = Vector2.Zero;
        Vector2? human = null;
        Vector2? any = null;
        foreach (WayPoint wayPoint in WayPoint.WayPointList)
        {
            if (wayPoint.Submarine != submarine) { continue; }
            if (wayPoint.SpawnType == SpawnType.Cargo)
            {
                spawnPos = wayPoint.Position;
                return true;
            }
            if (human == null && wayPoint.SpawnType == SpawnType.Human)
            {
                human = wayPoint.Position;
            }
            if (any == null && wayPoint.CurrentHull != null)
            {
                any = wayPoint.Position;
            }
        }
        spawnPos = human ?? any ?? Vector2.Zero;
        return human != null || any != null;
    }

    private static int GetRewardPlayerCount()
    {
#if SERVER
        if (GameMain.IsMultiplayer && GameMain.Server != null)
        {
            return Math.Max(1, GameMain.Server.ConnectedClients.Count(c => c.InGame && c.Character != null));
        }
#endif
        return 1;
    }

    private static void TrySpawnRecycleCrate(Vector2 spawnPos, Submarine targetSub, out Item? crate, out ItemContainer? crateContainer)
    {
        crate = null;
        crateContainer = null;
        if (!ItemPrefab.Prefabs.TryGet(RecyclerMerchant.RecyclerShared.CrateIdentifier.ToIdentifier(), out ItemPrefab cratePrefab))
        {
            return;
        }
        crate = new Item(cratePrefab, spawnPos, targetSub);
        crateContainer = crate.GetComponent<ItemContainer>();
        if (crateContainer == null)
        {
            Entity.Spawner?.AddEntityToRemoveQueue(crate);
            crate = null;
            return;
        }
#if SERVER
        if (GameMain.IsMultiplayer && GameMain.Server != null && Entity.Spawner != null)
        {
            Entity.Spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(crate));
        }
#endif
    }

    private static bool PutRewardIntoCrate(Item item, Vector2 spawnPos, Submarine targetSub, ref Item? crate, ref ItemContainer? crateContainer)
    {
        if (crate == null || crateContainer == null)
        {
            TrySpawnRecycleCrate(spawnPos, targetSub, out crate, out crateContainer);
            if (crateContainer == null) { return false; }
        }
        if (crateContainer.Inventory.TryPutItem(item, null)) { return true; }
        TrySpawnRecycleCrate(spawnPos, targetSub, out crate, out crateContainer);
        if (crateContainer == null) { return false; }
        return crateContainer.Inventory.TryPutItem(item, null);
    }

    private static void SpawnRewardToShip(ItemPrefab prefab, float condition, Submarine targetSub, Vector2 spawnPos,
        bool inCrate, ref Item? crate, ref ItemContainer? crateContainer)
    {
        var item = new Item(prefab, spawnPos, targetSub);
        if (condition > 0f && condition < 1f && item.MaxCondition > 0f)
        {
            item.Condition = condition * item.MaxCondition;
        }
        if (inCrate)
        {
            PutRewardIntoCrate(item, spawnPos, targetSub, ref crate, ref crateContainer);
        }
#if SERVER
        if (GameMain.IsMultiplayer && GameMain.Server != null && Entity.Spawner != null)
        {
            Entity.Spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(item));
        }
#endif
    }

    /// <summary>
    /// 按原版 Mission.cs 公式为船员发放与基础马克奖励对应的经验值：
    /// baseMarks * ExperienceRewardMultiplier * Biome.ExperienceFromMissionRewards * (1 + sum(MissionExperienceGainMultiplier))。
    /// 个人 ExperienceGainMultiplier 与联机同步由 CharacterInfo.GiveExperience 内部自动处理。
    /// </summary>
    private static void GiveMarksExperience(CampaignMode campaign, int baseMarks)
    {
        if (baseMarks <= 0) { return; }
        Biome? biome = Level.Loaded?.LevelData?.Biome ?? campaign.Map?.CurrentLocation?.LevelData?.Biome;
        // 原版 Biome.cs 缺省基础系数为 0.09f，避免无关卡上下文时退化为 1.0f 发出 11 倍经验。
        float biomeMult = biome?.ExperienceFromMissionRewards ?? 0.09f;
        float settingsMult = campaign.Settings?.ExperienceRewardMultiplier ?? 1f;

        var crewCharacters = GameSession.GetSessionCrewCharacters(CharacterType.Both);
        float crewXpMult = 1f;
        foreach (Character c in crewCharacters)
        {
            crewXpMult += c.GetStatValue(StatTypes.MissionExperienceGainMultiplier);
        }

        int experienceGain = (int)(baseMarks * settingsMult * biomeMult * crewXpMult);
        if (experienceGain <= 0) { return; }

        var awarded = new HashSet<CharacterInfo>();
#if SERVER
        if (GameMain.Server != null)
        {
            foreach (Client c in GameMain.Server.ConnectedClients)
            {
                CharacterInfo? info = c.Character?.Info ?? c.CharacterInfo;
                if (info != null && awarded.Add(info))
                {
                    info.GiveExperience(experienceGain);
                }
            }
        }
        foreach (Character bot in GameSession.GetSessionCrewCharacters(CharacterType.Bot))
        {
            if (bot.Info != null && awarded.Add(bot.Info))
            {
                bot.Info.GiveExperience(experienceGain);
            }
        }
#else
        foreach (Character member in crewCharacters)
        {
            if (member.Info != null && awarded.Add(member.Info))
            {
                member.Info.GiveExperience(experienceGain);
            }
        }
#endif
    }

    private static bool Settle(Quest q, Character actor)
    {
        var spawner = Entity.Spawner;
        if (spawner == null || actor.Inventory == null || campaign == null) { return false; }
        var changes = new Dictionary<Reputation, float>();
        foreach (var (id, amount) in q.Rewards.Reputation)
        {
            var faction = QuestRewardCalc.ResolveFaction(campaign, id);
            if (faction?.Reputation is not { } reputation)
            {
                if (id.Equals("location", StringComparison.OrdinalIgnoreCase)) { continue; }
                return false;
            }
            // "location" can resolve to another faction named in the same reward.
            float adjusted = QuestRewardCalc.CalculateReputationBeforeStat(campaign, q, amount, triggerTalents: true);
            changes[reputation] = changes.GetValueOrDefault(reputation) + adjusted;
        }
        if (q.Rewards.OpposingReputation is { Count: > 0 } opposingMap)
        {
            foreach (var (id, oppAmount) in opposingMap)
            {
                if (oppAmount == 0) { continue; }
                var faction = QuestRewardCalc.ResolveFaction(campaign, id);
                var opposing = QuestRewardCalc.ResolveOpposingFaction(campaign, faction);
                if (opposing?.Reputation is { } oppRep)
                {
                    float adjusted = QuestRewardCalc.CalculateReputationBeforeStat(campaign, q, oppAmount, triggerTalents: true);
                    changes[oppRep] = changes.GetValueOrDefault(oppRep) + adjusted;
                }
            }
        }
        var rewards = q.Rewards.Items.Select(r => (Prefab: ItemPrefab.FindByIdentifier(r.Id.ToIdentifier()) as ItemPrefab, r.Count, r.Condition, r.ToShip, r.InCrate, r.PerPlayer)).ToArray();
        if (rewards.Any(r => r.Prefab == null)) { return false; }

        Submarine? shipSub = null;
        Vector2 shipSpawnPos = Vector2.Zero;
        if (rewards.Any(r => r.ToShip))
        {
            shipSub = Submarine.MainSub ?? actor.Submarine;
            if (shipSub == null || !TryFindShipCargoSpawnPoint(shipSub, out shipSpawnPos))
            {
                return false;
            }
        }

        int finalMarks = QuestRewardCalc.CalculateMarks(campaign, q, triggerTalents: true);
        if (q.Rewards.Marks > 0)
        {
            GiveMarksExperience(campaign, q.Rewards.Marks);
        }
        if (finalMarks > 0)
        {
#if SERVER
            finalMarks = Mission.DistributeRewardsToCrew(GameSession.GetSessionCrewCharacters(CharacterType.Player), finalMarks);
#endif
            if (finalMarks > 0) { campaign.Bank.Give(finalMarks); }
        }
        foreach (var (reputation, amount) in changes)
        {
            if (amount != 0f) { reputation.AddReputation(amount); }
        }
        Item? crate = null;
        ItemContainer? crateContainer = null;
        bool deliveredToShip = false;
        int playerCount = GetRewardPlayerCount();
        foreach (var reward in rewards)
        {
            int totalCount = reward.PerPlayer ? reward.Count * playerCount : reward.Count;
            if (reward.ToShip && shipSub != null)
            {
                deliveredToShip = true;
                for (int i = 0; i < totalCount; i++)
                {
                    SpawnRewardToShip(reward.Prefab!, reward.Condition, shipSub, shipSpawnPos, reward.InCrate, ref crate, ref crateContainer);
                }
            }
            else if (reward.Condition < 1f)
            {
                var pos = actor.WorldPosition;
                for (int i = 0; i < totalCount; i++)
                {
                    var item = new Item(reward.Prefab!, pos, actor.Submarine);
                    if (item.MaxCondition > 0f) { item.Condition = reward.Condition * item.MaxCondition; }
                    if (!actor.Inventory.TryPutItem(item, actor))
                    {
                        item.Drop(actor);
                    }
#if SERVER
                    if (GameMain.IsMultiplayer && GameMain.Server != null)
                    {
                        Entity.Spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(item));
                    }
#endif
                }
            }
            else
            {
                for (int i = 0; i < totalCount; i++) { spawner.AddItemToSpawnQueue(reward.Prefab, actor.Inventory); }
            }
        }
        if (deliveredToShip)
        {
            NotifyUi("reward_toship_delivered", QuestNoticeTone.Green, target: null);
#if SERVER
            GameServer.Log($"[DDA] Quest '{q.Id}' rewards delivered to main sub cargo spawn.", ServerLog.MessageType.ServerMessage);
#endif
        }
        return true;
    }

    private static void GrantOnAcceptItems(Quest q, ItemAmount[] items, Character actor, Client? client = null)
    {
        var spawner = Entity.Spawner;
        if (spawner == null || actor.Inventory == null) { return; }
        Submarine? shipSub = null;
        Vector2 shipSpawnPos = Vector2.Zero;
        if (items.Any(i => i.ToShip))
        {
            shipSub = Submarine.MainSub ?? actor.Submarine;
            if (shipSub != null) { TryFindShipCargoSpawnPoint(shipSub, out shipSpawnPos); }
        }
        Item? crate = null;
        ItemContainer? crateContainer = null;
        foreach (var entry in items)
        {
            if (ItemPrefab.FindByIdentifier(entry.Id.ToIdentifier()) is not ItemPrefab prefab) { continue; }
            if (entry.ToShip && shipSub != null)
            {
                for (int i = 0; i < entry.Count; i++)
                {
                    SpawnRewardToShip(prefab, entry.Condition, shipSub, shipSpawnPos, entry.InCrate, ref crate, ref crateContainer);
                }
            }
            else if (entry.Condition < 1f)
            {
                for (int i = 0; i < entry.Count; i++)
                {
                    var item = new Item(prefab, actor.WorldPosition, actor.Submarine);
                    if (item.MaxCondition > 0f) { item.Condition = entry.Condition * item.MaxCondition; }
                    if (!actor.Inventory.TryPutItem(item, actor)) { item.Drop(actor); }
#if SERVER
                    if (GameMain.IsMultiplayer && GameMain.Server != null)
                    {
                        spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(item));
                    }
#endif
                }
            }
            else
            {
                for (int i = 0; i < entry.Count; i++) { spawner.AddItemToSpawnQueue(prefab, actor.Inventory); }
            }
        }
        NotifyUi("onaccept_granted", QuestNoticeTone.Cyan, client);
    }

    internal static long GetAvailableMarks(CampaignMode mode, Character? actor)
    {
        if (!GameMain.IsMultiplayer)
        {
            return mode.Bank.Balance;
        }
#if CLIENT
        if (mode is MultiPlayerCampaign mp)
        {
            return (long)mp.PersonalWallet.Balance + mp.Bank.Balance;
        }
#endif
        return (long)(actor?.Wallet?.Balance ?? 0) + mode.Bank.Balance;
    }

    private static bool TryPayMarks(CampaignMode mode, Character actor, Client? client, int amount)
    {
        if (amount <= 0) { return true; }
        if (!GameMain.IsMultiplayer)
        {
            return mode.Bank.TryDeduct(amount);
        }
#if SERVER
        Wallet wallet = client != null ? mode.GetWallet(client) : actor.Wallet;
        int fromWallet = Math.Min(wallet.Balance, amount);
        int fromBank = amount - fromWallet;
        if (fromBank > 0 && mode.Bank.Balance < fromBank) { return false; }
        if (fromWallet > 0) { wallet.Give(-fromWallet); }
        if (fromBank > 0) { mode.Bank.Give(-fromBank); }
        return true;
#else
        return false;
#endif
    }

    internal static bool Handle(QuestRequest req, Character? actor, bool preview = false, Client? client = null)
    {
        if (!Authority || actor is not { IsDead: false, Removed: false, IsOnPlayerTeam: true } || actor.IsIncapacitated ||
            GameMain.GameSession is not { IsRunning: true, Campaign: { } mode } || !EnsureCampaign(mode) || req.Round != Round || req.Revision != Revision ||
            req.Quest == null || !Rules.Quests.TryGetValue(req.Quest, out var q)) { return false; }
        var speaker = Entity.FindEntityByID(req.Speaker) as Character;
        bool debug = DebugBypass && GameMain.IsSingleplayer;
        var targetPublisher = Rules.Npcs.GetValueOrDefault(q.Npc);
        if (!debug && (targetPublisher == null || !State.IsNpcUnlocked(targetPublisher))) { return false; }
        bool atPublisher = debug || targetPublisher?.RemoteOnly == true || (preview && GameMain.IsSingleplayer) || (Match(speaker)?.Id == q.Npc && InReach(actor, speaker!));
        var action = (QuestAction)req.Action;
        bool changed;
        if (action == QuestAction.Deliver)
        {
            bool priorMetBefore = State.Active.ContainsKey(q.Id) && State.ArePriorObjectivesMet(q);
            var obj = q.Objectives.FirstOrDefault(o => o.Id == req.ObjectiveId);
            if (obj?.Type == ObjectiveType.DeliverMarks)
            {
                changed = State.DeliverMarks(q, req.ObjectiveId, atPublisher, amount => TryPayMarks(mode, actor, client, amount));
            }
            else
            {
                changed = State.Deliver(q, req.ObjectiveId, atPublisher, (target, remaining) => TakeItems(target, remaining, actor));
            }
            if (changed)
            {
                PlayQuestSound("deep_submit", client);
            }
            if (changed && !priorMetBefore && State.ArePriorObjectivesMet(q) &&
                q.Objectives.Any(o => o.Type == ObjectiveType.CompleteMission && o.Dispatch && o.DispatchAfterObjectives))
            {
                bool dispatched = QuestMissionBridge.DispatchQuestMissions(mode, q, State, onlyUnfinished: true);
                if (dispatched)
                {
                    NotifyUi("mission.unlocked_dispatched", QuestNoticeTone.Green, target: null);
#if SERVER
                    GameServer.Log($"[DDA] Quest '{q.Id}' prerequisites met; voyage mission unlocked and dispatched.", ServerLog.MessageType.ServerMessage);
#endif
                }
            }
        }
        else if (action == QuestAction.Dispatch)
        {
            var targetObj = string.IsNullOrEmpty(req.ObjectiveId)
                ? q.Objectives.FirstOrDefault(o => o.Type == ObjectiveType.CompleteMission && o.Dispatch)
                : q.Objectives.FirstOrDefault(o => o.Id == req.ObjectiveId && o.Type == ObjectiveType.CompleteMission && o.Dispatch);
            changed = State.Active.ContainsKey(q.Id) &&
                targetObj != null &&
                (!targetObj.DispatchAfterObjectives || State.ArePriorObjectivesMet(q)) &&
                QuestMissionBridge.DispatchQuestMissions(mode, q, State, onlyUnfinished: true);
        }
        else if (action == QuestAction.Abandon)
        {
            return false;
        }
        else
        {
            bool wasCompleted = State.Completed.Contains(q.Id);
            changed = State.Apply(Rules, q, action, atPublisher, quest => Settle(quest, actor));
            if (changed && action == QuestAction.Accept)
            {
                PlayQuestSound("deep_accept_quest", client);
                if (q.OnAcceptItems is { Length: > 0 } acceptItems && State.GrantedOnAccept.Add(q.Id))
                {
                    GrantOnAcceptItems(q, acceptItems, actor, client);
                }
                QuestMissionBridge.DispatchQuestMissions(mode, q, State, onlyUnfinished: true);
            }
            else if (changed && action == QuestAction.Submit)
            {
                PlayQuestSound("deep_mission_completed", target: null);
                if (!wasCompleted)
                {
                    foreach (var unlockedNpc in Rules.NpcsUnlockedBy(q.Id))
                    {
                        NotifyUi(unlockedNpc.RemoteOnly ? "unlocknpc_notice_remote" : "unlocknpc_notice",
                            QuestNoticeTone.Cyan, target: null, arg: unlockedNpc.Id);
#if SERVER
                        GameServer.Log($"[DDA] Completing quest '{q.Id}' unlocked NPC '{unlockedNpc.Id}'.", ServerLog.MessageType.ServerMessage);
#endif
                    }
                }
            }
        }
        if (changed && debug && action is QuestAction.Submit or QuestAction.Accept) { ReadyAvailable(); }
        bool stockChanged = RefreshStock();
        bool missionChanged = QuestMissionBridge.RefreshStates(mode, Rules, State);
        if (changed || stockChanged || missionChanged) { Changed(changed); }
        return changed;
    }

    private static Character? FindRewardActor(Character? preferred)
    {
        if (preferred is { IsDead: false, Removed: false, IsOnPlayerTeam: true, Inventory: not null })
        {
            return preferred;
        }
#if CLIENT
        if (Character.Controlled is { IsDead: false, Removed: false, IsOnPlayerTeam: true, Inventory: not null } controlled)
        {
            return controlled;
        }
#endif
        return GameSession.GetSessionCrewCharacters(CharacterType.Player)
            .FirstOrDefault(c => c is { IsDead: false, Removed: false, IsOnPlayerTeam: true, Inventory: not null });
    }

    internal static string CompleteAllActiveCommand(Character? preferredActor = null)
    {
#if CLIENT
        if (!Authority) { return "[DDA] 仅权威端可执行 dda_quest_complete_all。"; }
#endif
        if (GameMain.GameSession is not { IsRunning: true, Campaign: { } mode } || !EnsureCampaign(mode))
        {
            return "[DDA] 请先进入战役存档后再执行 dda_quest_complete_all。";
        }
        var activeIds = State.Active.Keys.ToList();
        if (activeIds.Count == 0)
        {
            return "[DDA] 当前没有已接取的任务。";
        }
        Character? actor = FindRewardActor(preferredActor);
        int completedCount = 0;
        int readyOnlyCount = 0;
        int skippedCount = 0;
        foreach (string questId in activeIds)
        {
            if (!Rules.Quests.TryGetValue(questId, out var q) || !State.Active.TryGetValue(questId, out var counts))
            {
                skippedCount++;
                continue;
            }
            foreach (var o in q.Objectives)
            {
                counts[o.Id] = o.Count;
            }
            if (actor != null)
            {
                bool wasCompleted = State.Completed.Contains(q.Id);
                if (State.Apply(Rules, q, QuestAction.Submit, atPublisher: true, quest => Settle(quest, actor)))
                {
                    completedCount++;
                    if (!wasCompleted)
                    {
                        foreach (var unlockedNpc in Rules.NpcsUnlockedBy(q.Id))
                        {
                            NotifyUi(unlockedNpc.RemoteOnly ? "unlocknpc_notice_remote" : "unlocknpc_notice",
                                QuestNoticeTone.Cyan, target: null, arg: unlockedNpc.Id);
#if SERVER
                            GameServer.Log($"[DDA] Completing quest '{q.Id}' unlocked NPC '{unlockedNpc.Id}'.", ServerLog.MessageType.ServerMessage);
#endif
                        }
                    }
                    continue;
                }
            }
            readyOnlyCount++;
        }
        if (completedCount > 0)
        {
            PlayQuestSound("deep_mission_completed", target: null);
        }
        bool changed = completedCount > 0 || readyOnlyCount > 0;
        RefreshStock();
        QuestMissionBridge.RefreshStates(mode, Rules, State);
        if (changed) { Changed(true); }
        return $"[DDA] 已处理 {activeIds.Count} 个已接取任务：立即完成并发奖 {completedCount} 个，仅拉满目标设为可提交 {readyOnlyCount} 个，跳过 {skippedCount} 个。";
    }
}