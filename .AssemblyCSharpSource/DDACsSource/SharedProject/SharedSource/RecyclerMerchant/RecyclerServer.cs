using System.Linq;
using Barotrauma.Items.Components;
using VCE_VirtualizedMagazine;

namespace RecyclerMerchant;

internal static class RecyclerServer
{
    private sealed class StoredEntry
    {
        public string PrefabId = string.Empty;
        public float Condition;
        // 入库存时物品的实际耐久百分比，避免用 prefab.Health 反算导致与物品提示不一致。
        public float Percent;
        // 入库存时物品的实际耐久上限（含品质/系数的 MaxCondition），用于按百分比正确还原。
        public float Capacity;
    }

    private sealed class Row
    {
        public string PrefabId = string.Empty;
        public int Count;
        public int UnitPrice;
        public float ConditionSum;
        public float Condition;
        // 空字符串 = 敌人装备池；否则为玩家装备池的玩家名称。
        public string Owner = string.Empty;
        // 该行对应的库存列表，取出/贩卖时只操作这个列表。
        public List<StoredEntry> Source = null!;
    }

    private static readonly List<StoredEntry> stored = new List<StoredEntry>();
    private static readonly Dictionary<string, List<StoredEntry>> playerStored = new Dictionary<string, List<StoredEntry>>(StringComparer.OrdinalIgnoreCase);
    // 已回收过装备的玩家角色 ID，避免重复提取。
    private static readonly HashSet<int> processedPlayers = new HashSet<int>();
    // 已登记的死亡深潜敌人角色 ID。
    private static readonly HashSet<int> countedEnemies = new HashSet<int>();
    // 尚未等到遗物袋的死亡敌人：按角色名称计数，并记录尸体位置用于补收溢出掉落物。
    private sealed class PendingCorpse
    {
        public int Count;
        public Vector2 Position;
        // 尸体背包内物品 ID：用来精确补收被挤落到地面的溢出装备。
        public readonly HashSet<int> ItemIds = new HashSet<int>();
    }
    private static readonly Dictionary<string, PendingCorpse> pendingEnemyCorpses = new Dictionary<string, PendingCorpse>(StringComparer.OrdinalIgnoreCase);
    private static bool unlocked;
    private static bool playerUnlocked;
    private static bool autoCollectEnabled = true;
    private static float autoCollectTimer;
    private static GameSession? lastSession;
    private static Action<RecyclerStateMessage>? localStateReceiver;
    private static Action<RecyclerNotice>? localNoticeReceiver;
    // 弹种 identifier -> 对应弹药包 prefab，用于把弹匣/弹药包换算成虚拟弹药包库存。
    private static Dictionary<Identifier, ItemPrefab>? packPrefabCache;

    internal static void Init()
    {
#if SERVER
        DeepDivingArmory.Plugin.Network.RegisterHandler<NetworkHeader, RecyclerRequest>(NetworkHeader.RecyclerRequest, HandleRequest);
#endif
    }

    /// <summary>单人模式下由客户端 UI 注册本地回调，绕过网络消息。</summary>
    internal static void InitLocal(Action<RecyclerStateMessage> onState, Action<RecyclerNotice> onNotice)
    {
        localStateReceiver = onState;
        localNoticeReceiver = onNotice;
    }

    internal static void Update(float deltaTime)
    {
#if CLIENT
        // 多人客户端由服务端权威处理，本地逻辑只在单人模式运行。
        if (GameMain.IsMultiplayer) { return; }
#endif
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, lastSession))
        {
            lastSession = session;
            Reset();
        }

        if (!unlocked) { return; }

        // 玩家装备：死亡即可回收，不依赖遗物袋事件；逐帧检查成本很低。
        if (CollectDeadPlayerEquipment() > 0)
        {
            BroadcastState();
        }

        if (!autoCollectEnabled) { return; }

        autoCollectTimer += deltaTime;
        if (autoCollectTimer < RecyclerShared.AutoCollectInterval) { return; }
        autoCollectTimer = 0f;

        if (CollectDeadEnemyEquipment() > 0)
        {
            BroadcastState();
        }
    }

    internal static void Reset()
    {
        unlocked = false;
        playerUnlocked = false;
        autoCollectEnabled = true;
        autoCollectTimer = 0f;
        stored.Clear();
        playerStored.Clear();
        processedPlayers.Clear();
        countedEnemies.Clear();
        pendingEnemyCorpses.Clear();
        packPrefabCache = null;
    }

    internal static void ClearRound() => Reset();

    /// <summary>单人模式下 UI 直接调用，不经过网络层。</summary>
    internal static void HandleLocalRequest(RecyclerRequestKind kind, int rowIndex, int amount)
    {
        Character? character = Character.Controlled;
        if (character == null || character.IsDead || character.IsIncapacitated) { return; }

        RecyclerRequest request = new RecyclerRequest { Kind = kind, RowIndex = rowIndex, Amount = amount };
        ExecuteRequest(request, character, null);
    }

    /// <summary>购物车批量请求：单人模式下直接执行。</summary>
    internal static void HandleLocalRequest(RecyclerRequest request)
    {
        Character? character = Character.Controlled;
        if (character == null || character.IsDead || character.IsIncapacitated) { return; }

        ExecuteRequest(request, character, null);
    }

    private static void HandleRequest(RecyclerRequest request, Client client)
    {
        Character? character = client.Character;
        if (character == null || character.IsDead || character.IsIncapacitated) { return; }
        if (character.TeamID != CharacterTeamType.Team1) { return; }
        if (!IsNearRecycler(character)) { return; }

        ExecuteRequest(request, character, client);
    }

    private static void ExecuteRequest(RecyclerRequest request, Character character, Client? client)
    {
        switch (request.Kind)
        {
            case RecyclerRequestKind.RequestState:
                DeliverState(client);
                break;

            case RecyclerRequestKind.Unlock:
                HandleUnlock(character, client);
                break;

            case RecyclerRequestKind.UnlockPlayer:
                HandleUnlockPlayer(character, client);
                break;

            case RecyclerRequestKind.Collect:
                if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }
                if (Level.Loaded?.StartOutpost == null) { SendNotice(client, RecyclerNoticeKind.NoOutpost); return; }
                autoCollectTimer = 0f;
                int collected = CollectDeadEnemyEquipment() + CollectDeadPlayerEquipment();
                if (collected > 0)
                {
                    BroadcastState();
                    SendNotice(client, RecyclerNoticeKind.Collected, collected);
                }
                else
                {
                    SendNotice(client, RecyclerNoticeKind.Nothing);
                }
                break;

            case RecyclerRequestKind.Sell:
                HandleSell(character, client);
                break;

            case RecyclerRequestKind.SellRow:
                HandleSellRow(character, client, request.RowIndex, request.Amount);
                break;

            case RecyclerRequestKind.TakeImmediate:
                HandleTake(character, client, request.RowIndex, request.Amount, toShip: false);
                break;

            case RecyclerRequestKind.TakeToShip:
                HandleTake(character, client, request.RowIndex, request.Amount, toShip: true);
                break;

            case RecyclerRequestKind.TakeCart:
                HandleTakeCart(character, client, request);
                break;

            case RecyclerRequestKind.ToggleAuto:
                if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }
                autoCollectEnabled = request.Amount != 0;
                autoCollectTimer = 0f;
                BroadcastState();
                break;
        }
    }

    private static bool IsNearRecycler(Character character)
    {
        foreach (Character npc in Character.CharacterList)
        {
            if (npc.Removed || npc.IsDead) { continue; }
            if (!RecyclerShared.IsRecyclerNpc(npc)) { continue; }
            if (Vector2.DistanceSquared(npc.WorldPosition, character.WorldPosition) <= RecyclerShared.InteractRange * RecyclerShared.InteractRange)
            {
                return true;
            }
        }
        return false;
    }

    private static void HandleUnlock(Character character, Client? client)
    {
        if (unlocked)
        {
            DeliverState(client);
            return;
        }

        Item? ssd = FindSsd(character);
        if (ssd == null)
        {
            SendNotice(client, RecyclerNoticeKind.UnlockDenied);
            return;
        }

        ssd.Remove();
        unlocked = true;
        autoCollectEnabled = true;
        autoCollectTimer = 0f;
        BroadcastState();
        SendNotice(client, RecyclerNoticeKind.Unlocked);
    }

    /// <summary>玩家装备回收需要额外付费解锁（SSD 解锁之后的第二步）。</summary>
    private static void HandleUnlockPlayer(Character character, Client? client)
    {
        if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }
        if (playerUnlocked)
        {
            DeliverState(client);
            return;
        }
        if (!TryPay(character, client, RecyclerShared.PlayerUnlockPrice))
        {
            SendNotice(client, RecyclerNoticeKind.PlayerUnlockDenied, RecyclerShared.PlayerUnlockPrice);
            return;
        }

        playerUnlocked = true;
        CollectDeadPlayerEquipment();
        BroadcastState();
        SendNotice(client, RecyclerNoticeKind.PlayerUnlocked);
    }

    private static bool TryPay(Character character, Client? client, int amount)
    {
        if (amount <= 0) { return true; }
        if (GameMain.GameSession?.GameMode is CampaignMode campaign)
        {
            Wallet? wallet = campaign.GetWallet(client);
            if (wallet == null || wallet.Balance < amount) { return false; }
            wallet.Give(-amount);
            return true;
        }
        if (GameMain.IsMultiplayer)
        {
            if (character.Wallet.Balance < amount) { return false; }
            character.Wallet.Give(-amount);
            return true;
        }
        return false;
    }

    private static Item? FindSsd(Character character)
    {
        foreach (Item item in Item.ItemList)
        {
            if (item.Removed || !RecyclerShared.IsSsd(item)) { continue; }
            Entity owner = item.GetRootInventoryOwner();
            if (owner == character) { return item; }
            if (owner is Character) { continue; }
            if (item.Submarine != null && item.Submarine == Submarine.MainSub) { return item; }
        }
        return null;
    }

    /// <summary>
    /// 敌人装备回收：只回收哨站内、由指定深潜敌人尸体生成的遗物袋（duffelbag）。
    /// 尸体本身不回收；原版会在尸体 despawn 后（约 30 秒）生成遗物袋，此时才会被收走。
    /// </summary>
    private static int CollectDeadEnemyEquipment()
    {
        Submarine? outpost = Level.Loaded?.StartOutpost;
        if (outpost == null) { return 0; }

        // 1) 登记哨站内死亡的深潜敌人，等待其变成遗物袋。
        foreach (Character character in Character.CharacterList)
        {
            if (character.Removed || !character.IsHuman || !character.IsDead) { continue; }
            if (!IsEnemyJob(character)) { continue; }
            if (character.Submarine != outpost) { continue; }

            if (!pendingEnemyCorpses.TryGetValue(character.Name, out PendingCorpse? corpse))
            {
                corpse = new PendingCorpse();
                pendingEnemyCorpses[character.Name] = corpse;
            }
            if (countedEnemies.Add(character.ID))
            {
                corpse.Count++;
            }
            // 持续刷新尸体位置与该角色背包内物品 ID：
            // 装不进遗物袋的装备会被原版丢在尸体位置，用 ID 精确匹配，避免误收哨站物品。
            corpse.Position = character.WorldPosition;
            if (character.Inventory != null)
            {
                foreach (Item item in character.Inventory.AllItemsMod)
                {
                    corpse.ItemIds.Add(item.ID);
                }
            }
        }

        if (pendingEnemyCorpses.Count == 0) { return 0; }

        // 2) 回收已经生成的遗物袋（可能被脚本转移到保险箱内）。
        int collected = 0;
        // 使用快照枚举：回收会当场移除遗物袋与其内容物。
        foreach (Item item in Item.ItemList.ToList())
        {
            if (item.Removed || item.Submarine != outpost) { continue; }
            if (!IsRelicBag(item)) { continue; }
            if (!TryClaimEnemyBag(item, out PendingCorpse? corpse)) { continue; }
            collected += AbsorbRelicBag(item, stored, corpse!, outpost);
        }
        return collected;
    }

    private static bool IsEnemyJob(Character character)
        => character.Info?.Job?.Prefab?.Identifier.Value is string jobId
           && Array.IndexOf(RecyclerShared.EnemyJobIdentifiers, jobId) >= 0;

    private static bool IsRelicBag(Item item)
        => item.HasTag(RecyclerShared.RelicBagTag.ToIdentifier())
           || item.Prefab.Identifier.Value.Equals(RecyclerShared.RelicBagIdentifier, StringComparison.OrdinalIgnoreCase);

    /// <summary>遗物袋带 name:角色名 标签，用于匹配是哪名敌人留下的袋子。</summary>
    private static bool TryClaimEnemyBag(Item bag, out PendingCorpse? corpse)
    {
        corpse = null;
        foreach (string name in pendingEnemyCorpses.Keys.OrderBy(k => k, StringComparer.OrdinalIgnoreCase))
        {
            if (!bag.HasTag(("name:" + name).ToIdentifier())) { continue; }
            corpse = pendingEnemyCorpses[name];
            if (corpse.Count <= 1) { pendingEnemyCorpses.Remove(name); }
            else { corpse.Count--; }
            return true;
        }
        return false;
    }

    /// <summary>把遗物袋里的装备全部取出入库，然后移除空袋子，并补收尸体背包溢出到地面的物品。</summary>
    private static int AbsorbRelicBag(Item bag, List<StoredEntry> target, PendingCorpse corpse, Submarine outpost)
    {
        int collected = 0;
        if (bag.GetComponent<ItemContainer>() is { } container)
        {
            foreach (Item content in container.Inventory.AllItemsMod.ToList())
            {
                AbsorbItem(content, target, ref collected);
            }
        }
        bag.Remove();

        // 装不进遗物袋的装备会被原版丢在尸体位置：只补收该角色背包内有记录的物品 ID，
        // 避免像按半径扫描那样误收哨站里的基础物资。
        foreach (Item drop in Item.ItemList.ToList())
        {
            if (drop.Removed || drop.ParentInventory != null) { continue; }
            if (drop.Submarine != outpost) { continue; }
            if (!corpse.ItemIds.Contains(drop.ID)) { continue; }
            AbsorbItem(drop, target, ref collected);
        }
        return collected;
    }

    /// <summary>
    /// 逐件回收：容器先递归回收内容物，容器本身作为独立条目入库，避免嵌套内容丢失。
    /// 弹匣/弹药包没有商店价格，折算成虚拟弹药包条目。
    /// </summary>
    private static void AbsorbItem(Item item, List<StoredEntry> target, ref int collected)
    {
        if (item.Removed) { return; }
        // 隐藏的内部物品（天赋载体、幽灵/分离者装备载体、护盾虚拟弹药等）不是战利品，不回收。
        if (item.Prefab.HideInMenus || string.IsNullOrEmpty(item.Prefab.Name.Value)) { return; }

        if (item.GetComponent<ItemContainer>() is { } container)
        {
            foreach (Item content in container.Inventory.AllItemsMod.ToList())
            {
                AbsorbItem(content, target, ref collected);
            }
        }

        if (TryCollectVirtualAmmo(item, target))
        {
            collected++;
            return;
        }

        target.Add(new StoredEntry
        {
            PrefabId = item.Prefab.Identifier.Value,
            Condition = item.Condition,
            Percent = item.ConditionPercentage,
            Capacity = item.MaxCondition
        });
        item.Remove();
        collected++;
    }

    /// <summary>玩家装备：玩家角色死亡即可回收（无需遗物袋），按玩家名称分池存放，禁止贩卖。</summary>
    private static int CollectDeadPlayerEquipment()
    {
        if (!playerUnlocked) { return 0; }

        int collected = 0;
        foreach (Character character in Character.CharacterList.ToList())
        {
            if (character.Removed || !character.IsDead || !character.IsPlayer) { continue; }
            if (!processedPlayers.Add(character.ID)) { continue; }
            if (character.Inventory == null) { continue; }

            if (!playerStored.TryGetValue(character.Name, out List<StoredEntry>? list))
            {
                list = new List<StoredEntry>();
                playerStored[character.Name] = list;
            }
            foreach (Item item in character.Inventory.AllItemsMod.ToList())
            {
                AbsorbItem(item, list, ref collected);
            }
        }
        return collected;
    }

    /// <summary>
    /// 弹匣与弹药包没有商店价格（CanBeSold 为 false），无法走普通回收。
    /// 这里把内部弹药折算成对应弹药包入库：同一弹种会优先补满已有弹药包（30% + 50% 合并成一个 80%）。
    /// </summary>
    private static bool TryCollectVirtualAmmo(Item item, List<StoredEntry> target)
    {
        if (item.GetComponent<VirtualizedMagazine>() is { } magazine)
        {
            // 子弹折算成对应弹药包入库，弹匣本体仍然保留（已空，耐久 0）。
            // 之前直接把弹匣 Remove 掉，导致“子弹被取出后弹匣直接消失”。
            if (magazine.LoadedCount > 0)
            {
                TryConvertMagazine(magazine, target);
            }
            target.Add(new StoredEntry
            {
                PrefabId = item.Prefab.Identifier.Value,
                Condition = 0f,
                Percent = 0f,
                Capacity = item.MaxCondition
            });
            item.Remove();
            return true;
        }

        if (item.GetComponent<VirtualizedAmmoStorage>() is { } storage)
        {
            float rounds = item.Condition;
            if (rounds > 0f && TryGetPackPrefab(storage.AmmoIdentifier, out ItemPrefab packPrefab))
            {
                // 用物品自身的 MaxCondition 作为容量，保证还原出的耐久百分比与提示一致。
                float capacity = item.MaxCondition > 0f ? item.MaxCondition : packPrefab.Health;
                AddAmmoRounds(packPrefab, rounds, capacity, target);
            }
            else
            {
                StorePlain(item, target);
                return true;
            }
            item.Remove();
            return true;
        }

        return false;
    }

    private static void StorePlain(Item item, List<StoredEntry> target)
    {
        target.Add(new StoredEntry
        {
            PrefabId = item.Prefab.Identifier.Value,
            Condition = item.Condition,
            Percent = item.ConditionPercentage,
            Capacity = item.MaxCondition
        });
        item.Remove();
    }

    private static bool TryConvertMagazine(VirtualizedMagazine magazine, List<StoredEntry> target)
    {
        Dictionary<Identifier, int> rounds = new Dictionary<Identifier, int>();
        foreach (Identifier ammoId in magazine.LoadedAmmoIdentifiers)
        {
            if (ammoId.IsEmpty) { continue; }
            rounds.TryGetValue(ammoId, out int count);
            rounds[ammoId] = count + 1;
        }
        if (rounds.Count == 0) { return false; }

        // 所有弹种都能找到对应弹药包才转换，避免丢失无法映射的弹药。
        foreach (Identifier ammoId in rounds.Keys)
        {
            if (!TryGetPackPrefab(ammoId, out _)) { return false; }
        }
        foreach (KeyValuePair<Identifier, int> pair in rounds)
        {
            if (!TryGetPackPrefab(pair.Key, out ItemPrefab packPrefab)) { continue; }
            AddAmmoRounds(packPrefab, pair.Value, packPrefab.Health, target);
        }
        return true;
    }

    /// <summary>把发数写入同种弹药包的虚拟库存：优先补满容量相同的包，剩余按整包拆分。</summary>
    private static void AddAmmoRounds(ItemPrefab packPrefab, float rounds, float capacity, List<StoredEntry> target)
    {
        if (capacity <= 0f) { capacity = packPrefab.Health > 0f ? packPrefab.Health : 1f; }
        string prefabId = packPrefab.Identifier.Value;

        foreach (StoredEntry entry in target)
        {
            if (rounds <= 0f) { return; }
            if (!string.Equals(entry.PrefabId, prefabId, StringComparison.OrdinalIgnoreCase)) { continue; }
            if (System.Math.Abs(entry.Capacity - capacity) > 0.5f) { continue; }
            if (entry.Condition >= entry.Capacity - 0.01f) { continue; }
            float add = System.Math.Min(entry.Capacity - entry.Condition, rounds);
            entry.Condition += add;
            entry.Percent = entry.Capacity > 0f ? entry.Condition / entry.Capacity * 100f : 0f;
            rounds -= add;
        }

        while (rounds > 0f)
        {
            float amount = System.Math.Min(capacity, rounds);
            target.Add(new StoredEntry
            {
                PrefabId = prefabId,
                Condition = amount,
                Percent = amount / capacity * 100f,
                Capacity = capacity
            });
            rounds -= amount;
        }
    }

    private static bool TryGetPackPrefab(Identifier ammoId, out ItemPrefab packPrefab)
    {
        packPrefabCache ??= BuildPackPrefabCache();
        if (packPrefabCache.TryGetValue(ammoId, out ItemPrefab? found))
        {
            packPrefab = found!;
            return true;
        }
        packPrefab = null!;
        return false;
    }

    /// <summary>扫描物品定义，建立 弹种 -> 弹药包 prefab 的映射。</summary>
    private static Dictionary<Identifier, ItemPrefab> BuildPackPrefabCache()
    {
        Dictionary<Identifier, ItemPrefab> cache = new Dictionary<Identifier, ItemPrefab>();
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab.Identifier.IsEmpty || prefab.ConfigElement == null) { continue; }
            foreach (ContentXElement child in prefab.ConfigElement.Elements())
            {
                if (!child.Name.ToString().Equals("VirtualizedAmmoStorage", StringComparison.OrdinalIgnoreCase)) { continue; }
                Identifier ammoId = child.GetAttributeIdentifier("ProjectileIdentifier", Identifier.Empty);
                if (ammoId.IsEmpty) { continue; }
                cache.TryAdd(ammoId, prefab);
            }
        }
        return cache;
    }

    private static void HandleSell(Character character, Client? client)
    {
        if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }

        if (stored.Count == 0)
        {
            SendNotice(client, RecyclerNoticeKind.Nothing);
            return;
        }

        // 贩卖白名单：只有敌人装备池里商店价格大于 0 的物品会被出售。
        // 玩家装备禁止贩卖，价格为 0 的物品保留在库存中。
        int total = 0;
        HashSet<string> sellable = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (Row row in BuildRows())
        {
            if (row.Owner.Length > 0) { continue; }
            if (row.UnitPrice <= 0) { continue; }
            total += row.UnitPrice * row.Count;
            sellable.Add(row.PrefabId);
        }
        if (sellable.Count == 0)
        {
            SendNotice(client, RecyclerNoticeKind.NothingSellable);
            return;
        }

        stored.RemoveAll(entry => sellable.Contains(entry.PrefabId));
        GiveMoney(character, client, total);
        BroadcastState();
        SendNotice(client, RecyclerNoticeKind.Sold, total);
    }

    private static void HandleSellRow(Character character, Client? client, int rowIndex, int amount)
    {
        if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }

        List<Row> rows = BuildRows();
        if (rowIndex < 0 || rowIndex >= rows.Count) { return; }

        Row row = rows[rowIndex];
        if (row.Owner.Length > 0)
        {
            // 玩家装备禁止贩卖。
            SendNotice(client, RecyclerNoticeKind.SoldZeroPrice);
            BroadcastState();
            return;
        }
        if (row.UnitPrice <= 0)
        {
            SendNotice(client, RecyclerNoticeKind.SoldZeroPrice);
            BroadcastState();
            return;
        }
        amount = Math.Clamp(amount, 1, row.Count);

        List<int> matched = new List<int>();
        for (int i = 0; i < row.Source.Count && matched.Count < amount; i++)
        {
            if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase))
            {
                matched.Add(i);
            }
        }
        if (matched.Count == 0) { BroadcastState(); return; }

        int total = row.UnitPrice * matched.Count;
        RemoveStored(matched, row.Source);
        GiveMoney(character, client, total);
        BroadcastState();
        SendNotice(client, RecyclerNoticeKind.SoldRow, total, matched.Count);
    }

    private static void GiveMoney(Character character, Client? client, int amount)
    {
        if (amount <= 0) { return; }
        // 单人模式禁止直接访问角色钱包，必须通过战役银行；多人模式走客户端钱包。
        if (GameMain.GameSession?.GameMode is CampaignMode campaign)
        {
            campaign.GetWallet(client).Give(amount);
            return;
        }
        if (GameMain.IsMultiplayer)
        {
            character.Wallet.Give(amount);
        }
    }

    private static void HandleTake(Character character, Client? client, int rowIndex, int amount, bool toShip)
    {
        if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }

        List<Row> rows = BuildRows(out Dictionary<string, ItemPrefab> prefabs);
        if (rowIndex < 0 || rowIndex >= rows.Count) { return; }

        Row row = rows[rowIndex];
        if (!prefabs.TryGetValue(row.PrefabId, out ItemPrefab? prefab) || prefab == null)
        {
            BroadcastState();
            return;
        }

        amount = Math.Clamp(amount, 1, row.Count);

        List<int> matched = new List<int>();
        for (int i = 0; i < row.Source.Count && matched.Count < amount; i++)
        {
            if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase))
            {
                matched.Add(i);
            }
        }
        if (matched.Count == 0)
        {
            BroadcastState();
            return;
        }

        List<int> taken = new List<int>();
        int moved = toShip
            ? TakeToShip(character, prefab, row.Source, matched, taken)
            : TakeImmediate(character, prefab, row.Source, matched, taken);

        RemoveStored(taken, row.Source);
        if (moved > 0)
        {
            BroadcastState();
            SendNotice(client, toShip ? RecyclerNoticeKind.TakenToShip : RecyclerNoticeKind.TakenImmediate, moved);
        }
        else if (toShip)
        {
            SendNotice(client, RecyclerNoticeKind.CrateFailed);
        }
        else
        {
            // 背包空间不足：库存不变，按实际取出 0 件提示。
            SendNotice(client, RecyclerNoticeKind.TakenImmediate, 0);
        }
    }

    /// <summary>购物车批量取出：一次请求处理多行，送回时只生成一个金属箱。</summary>
    private static void HandleTakeCart(Character character, Client? client, RecyclerRequest request)
    {
        if (!unlocked) { SendNotice(client, RecyclerNoticeKind.NotUnlocked); return; }

        int[] rowIndices = request.RowIndices ?? Array.Empty<int>();
        int[] amounts = request.Amounts ?? Array.Empty<int>();
        if (rowIndices.Length == 0 || rowIndices.Length != amounts.Length) { return; }

        List<Row> rows = BuildRows(out Dictionary<string, ItemPrefab> prefabs);
        Dictionary<int, int> wanted = new Dictionary<int, int>();
        for (int i = 0; i < rowIndices.Length; i++)
        {
            int rowIndex = rowIndices[i];
            if (rowIndex < 0 || rowIndex >= rows.Count) { continue; }
            wanted.TryGetValue(rowIndex, out int existing);
            wanted[rowIndex] = existing + Math.Max(amounts[i], 1);
        }

        List<(Row Row, ItemPrefab Prefab, List<int> Matched)> picks = new List<(Row, ItemPrefab, List<int>)>();
        foreach (KeyValuePair<int, int> pair in wanted)
        {
            Row row = rows[pair.Key];
            if (!prefabs.TryGetValue(row.PrefabId, out ItemPrefab? prefab) || prefab == null) { continue; }
            int amount = Math.Clamp(pair.Value, 1, row.Count);
            List<int> matched = new List<int>();
            for (int i = 0; i < row.Source.Count && matched.Count < amount; i++)
            {
                if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase))
                {
                    matched.Add(i);
                }
            }
            if (matched.Count == 0) { continue; }
            picks.Add((row, prefab, matched));
        }
        if (picks.Count == 0) { BroadcastState(); return; }

        int moved = request.ToShip
            ? TakeCartToShip(character, picks, out List<(Row Row, List<int> Taken)> results)
            : TakeCartImmediate(character, picks, out results);

        // 同一池中的多行共享同一个库存列表，必须合并去重后一次性倒序删除，
        // 否则逐行删除会让后面行的下标整体前移，导致越界或删错物品。
        Dictionary<List<StoredEntry>, HashSet<int>> removals = new Dictionary<List<StoredEntry>, HashSet<int>>();
        foreach ((Row row, List<int> taken) in results)
        {
            if (!removals.TryGetValue(row.Source, out HashSet<int>? indices))
            {
                indices = new HashSet<int>();
                removals[row.Source] = indices;
            }
            foreach (int index in taken)
            {
                indices.Add(index);
            }
        }
        foreach (KeyValuePair<List<StoredEntry>, HashSet<int>> pair in removals)
        {
            RemoveStored(pair.Value, pair.Key);
        }

        BroadcastState();
        if (moved > 0)
        {
            SendNotice(client, request.ToShip ? RecyclerNoticeKind.TakenToShip : RecyclerNoticeKind.TakenImmediate, moved);
        }
        else if (request.ToShip)
        {
            SendNotice(client, RecyclerNoticeKind.CrateFailed);
        }
        else
        {
            SendNotice(client, RecyclerNoticeKind.TakenImmediate, 0);
        }
    }

    private static int TakeCartImmediate(Character character, List<(Row Row, ItemPrefab Prefab, List<int> Matched)> picks,
        out List<(Row Row, List<int> Taken)> results)
    {
        results = new List<(Row, List<int>)>();
        int moved = 0;
        foreach ((Row row, ItemPrefab prefab, List<int> matched) in picks)
        {
            List<int> taken = new List<int>();
            foreach (int index in matched)
            {
                StoredEntry entry = row.Source[index];
                Item item = CreateItem(prefab, entry, character.Position, character.Submarine);
                if (character.Inventory.TryPutItem(item, character, CharacterInventory.AnySlot))
                {
                    taken.Add(index);
                    moved++;
                    continue;
                }
                item.Remove();
                break;
            }
            if (taken.Count > 0) { results.Add((row, taken)); }
        }
        return moved;
    }

    private static int TakeCartToShip(Character character, List<(Row Row, ItemPrefab Prefab, List<int> Matched)> picks,
        out List<(Row Row, List<int> Taken)> results)
    {
        results = new List<(Row, List<int>)>();
        Submarine? outpost = Level.Loaded?.StartOutpost;
        Submarine? targetSub = ResolvePlayerSub(character, outpost);
        if (targetSub == null) { return 0; }
        if (!TryFindSpawnPoint(targetSub, out Vector2 spawnPos)) { return 0; }

        // 整批共用同一个金属箱，避免每次送回都生成一个新箱子。
        Item? crate = null;
        ItemContainer? crateContainer = null;
        bool crateTried = false;
        int moved = 0;
        foreach ((Row row, ItemPrefab prefab, List<int> matched) in picks)
        {
            List<int> taken = new List<int>();
            foreach (int index in matched)
            {
                StoredEntry entry = row.Source[index];
                Item item = CreateItem(prefab, entry, spawnPos, targetSub);
                if (!crateTried)
                {
                    crateTried = true;
                    TrySpawnCrate(spawnPos, targetSub, out crate, out crateContainer);
                }
                if (crateContainer != null && crateContainer.Inventory.TryPutItem(item, null))
                {
                    taken.Add(index);
                    moved++;
                    continue;
                }
                // 箱子装不下时物品直接留在货舱地面，同样视为已送回。
                taken.Add(index);
                moved++;
            }
            if (taken.Count > 0) { results.Add((row, taken)); }
        }
        return moved;
    }

    private static int TakeImmediate(Character character, ItemPrefab prefab, List<StoredEntry> source, List<int> matched, List<int> taken)
    {
        int moved = 0;
        foreach (int index in matched)
        {
            StoredEntry entry = source[index];
            Item item = CreateItem(prefab, entry, character.Position, character.Submarine);
            // CharacterInventory.TryPutItem 必须显式传入槽位类型，否则直接返回 false。
            if (character.Inventory.TryPutItem(item, character, CharacterInventory.AnySlot))
            {
                taken.Add(index);
                moved++;
                continue;
            }
            item.Remove();
            break;
        }
        return moved;
    }

    private static int TakeToShip(Character character, ItemPrefab prefab, List<StoredEntry> source, List<int> matched, List<int> taken)
    {
        Submarine? outpost = Level.Loaded?.StartOutpost;
        Submarine? targetSub = ResolvePlayerSub(character, outpost);
        if (targetSub == null) { return 0; }

        // Item 构造函数配合 submarine 参数时按潜艇本地坐标解释，不能传世界坐标。
        if (!TryFindSpawnPoint(targetSub, out Vector2 spawnPos)) { return 0; }
        Item? crate = null;
        ItemContainer? crateContainer = null;
        int moved = 0;
        foreach (int index in matched)
        {
            StoredEntry entry = source[index];
            Item item = CreateItem(prefab, entry, spawnPos, targetSub);
            if (crate == null)
            {
                TrySpawnCrate(spawnPos, targetSub, out crate, out crateContainer);
            }
            if (crateContainer != null && crateContainer.Inventory.TryPutItem(item, null))
            {
                taken.Add(index);
                moved++;
                continue;
            }
            // 箱子不存在或装不下时，物品直接留在舱室地面，同样视为已送回。
            taken.Add(index);
            moved++;
        }
        return moved;
    }

    /// <summary>确定玩家的潜艇：优先 MainSub，其次所在潜艇，最后从哨站停靠的潜艇中查找。</summary>
    private static Submarine? ResolvePlayerSub(Character character, Submarine? outpost)
    {
        if (Submarine.MainSub != null && Submarine.MainSub != outpost)
        {
            return Submarine.MainSub;
        }
        if (character.Submarine != null && character.Submarine != outpost)
        {
            return character.Submarine;
        }
        if (outpost != null)
        {
            foreach (Submarine docked in outpost.DockedTo)
            {
                if (docked != outpost && docked.Info.Type == SubmarineType.Player)
                {
                    return docked;
                }
            }
        }
        return null;
    }

    /// <summary>优先使用船上的货物生成点（Cargo），没有则使用船员生成点（Human）。返回潜艇本地坐标。</summary>
    private static bool TryFindSpawnPoint(Submarine submarine, out Vector2 spawnPos)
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

    private static Item CreateItem(ItemPrefab prefab, StoredEntry entry, Vector2 worldPosition, Submarine? submarine)
    {
        Item item = new Item(prefab, worldPosition, submarine);
        // 按记录的百分比还原，抵消品质/系数造成的 MaxCondition 差异，保证与列表显示一致。
        if (entry.Percent > 0f && item.MaxCondition > 0f)
        {
            item.Condition = entry.Percent / 100f * item.MaxCondition;
        }
        else
        {
            item.Condition = entry.Condition;
        }
        return item;
    }

    private static void TrySpawnCrate(Vector2 worldPosition, Submarine submarine, out Item? crate, out ItemContainer? crateContainer)
    {
        crate = null;
        crateContainer = null;
        if (!ItemPrefab.Prefabs.TryGet(RecyclerShared.CrateIdentifier.ToIdentifier(), out ItemPrefab cratePrefab)) { return; }
        crate = new Item(cratePrefab, worldPosition, submarine);
        crateContainer = crate.GetComponent<ItemContainer>();
        if (crateContainer == null)
        {
            crate.Remove();
            crate = null;
        }
    }

    private static void RemoveStored(IEnumerable<int> taken, List<StoredEntry> source)
    {
        List<int> indices = taken.ToList();
        indices.Sort();
        // 从后往前删除，保证未删除元素的下标仍然有效。
        for (int i = indices.Count - 1; i >= 0; i--)
        {
            source.RemoveAt(indices[i]);
        }
    }

    private static List<Row> BuildRows() => BuildRows(out _);

    private static List<Row> BuildRows(out Dictionary<string, ItemPrefab> prefabs)
    {
        prefabs = new Dictionary<string, ItemPrefab>(StringComparer.OrdinalIgnoreCase);
        List<Row> rows = new List<Row>();
        AppendRows(rows, stored, string.Empty, prefabs);
        // 玩家装备按名称分池，顺序固定，保证与服务端状态数组下标一致。
        foreach (KeyValuePair<string, List<StoredEntry>> pair in playerStored.OrderBy(p => p.Key, StringComparer.CurrentCultureIgnoreCase))
        {
            AppendRows(rows, pair.Value, pair.Key, prefabs);
        }
        return rows;
    }

    private static void AppendRows(List<Row> rows, List<StoredEntry> source, string owner, Dictionary<string, ItemPrefab> prefabs)
    {
        Dictionary<string, Row> byId = new Dictionary<string, Row>(StringComparer.OrdinalIgnoreCase);
        foreach (StoredEntry entry in source)
        {
            if (!byId.TryGetValue(entry.PrefabId, out Row? row))
            {
                if (!ItemPrefab.Prefabs.TryGet(entry.PrefabId.ToIdentifier(), out ItemPrefab prefab)) { continue; }
                row = new Row
                {
                    PrefabId = entry.PrefabId,
                    // 玩家装备禁止贩卖：单价固定为 0。
                    UnitPrice = owner.Length == 0 ? GetSellPrice(prefab) : 0,
                    Owner = owner,
                    Source = source
                };
                byId.Add(entry.PrefabId, row);
                rows.Add(row);
                prefabs[entry.PrefabId] = prefab;
            }
            row.Count++;
            row.ConditionSum += entry.Percent;
        }
        foreach (Row row in byId.Values)
        {
            row.Condition = row.Count > 0 ? row.ConditionSum / row.Count : 0f;
        }
    }

    private static int GetSellPrice(ItemPrefab prefab)
    {
        Location.StoreInfo? store = GameMain.GameSession?.Map?.CurrentLocation?.Stores?.Values.FirstOrDefault();
        if (store != null)
        {
            return Math.Max(store.GetAdjustedItemSellPrice(prefab), 0);
        }
        if (prefab.DefaultPrice != null)
        {
            return Math.Max(prefab.DefaultPrice.Price, 0);
        }
        return 0;
    }

    private static RecyclerStateMessage BuildState()
    {
        List<Row> rows = BuildRows();
        return new RecyclerStateMessage
        {
            Unlocked = unlocked,
            AutoCollectEnabled = autoCollectEnabled,
            PlayerUnlocked = playerUnlocked,
            PrefabIds = rows.Select(r => r.PrefabId).ToArray(),
            Counts = rows.Select(r => r.Count).ToArray(),
            UnitPrices = rows.Select(r => r.UnitPrice).ToArray(),
            Conditions = rows.Select(r => r.Condition).ToArray(),
            Owners = rows.Select(r => r.Owner).ToArray()
        };
    }

    private static void BroadcastState()
    {
        DeliverState(null);
    }

    private static void DeliverState(Client? client)
    {
        RecyclerStateMessage state = BuildState();
#if SERVER
        if (client == null)
        {
            DeepDivingArmory.Plugin.Network.Broadcast(NetworkHeader.RecyclerState, state);
        }
        else
        {
            DeepDivingArmory.Plugin.Network.SendToClient(client, NetworkHeader.RecyclerState, state);
        }
#else
        localStateReceiver?.Invoke(state);
#endif
    }

    private static void SendNotice(Client? client, RecyclerNoticeKind kind, int amount = 0, int count = 0)
    {
        RecyclerNotice notice = new RecyclerNotice { Kind = kind, Amount = amount, Count = count };
#if SERVER
        if (client == null)
        {
            DeepDivingArmory.Plugin.Network.Broadcast(NetworkHeader.RecyclerNotice, notice);
        }
        else
        {
            DeepDivingArmory.Plugin.Network.SendToClient(client, NetworkHeader.RecyclerNotice, notice);
        }
#else
        localNoticeReceiver?.Invoke(notice);
#endif
    }
}
