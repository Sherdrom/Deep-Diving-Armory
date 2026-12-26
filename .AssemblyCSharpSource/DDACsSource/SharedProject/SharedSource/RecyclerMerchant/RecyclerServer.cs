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
        // 物品品质等级（0-3，0 为普通品质）。
        public int Quality;
        // WeaponModify 改装等级，取出或送回船上时还原。
        public int WeaponModifyLevel;
        // Gunsmith 武器配置状态（框架自己的配件选择 JSON），没有 GunsmithData 组件时为空。
        public string GunsmithState = string.Empty;
        // 武器子容器槽位里的配件（瞄准镜/握把/枪口等），主容器槽位（弹匣）不记录。
        public List<StoredAttachment>? Attachments;
    }

    /// <summary>武器子容器内的配件快照：还原时按原槽位塞回武器。</summary>
    private sealed class StoredAttachment
    {
        public int SlotIndex;
        public string PrefabId = string.Empty;
        public float Condition;
        public float Percent;
        public float Capacity;
        public int Quality;
    }

    private sealed class Row
    {
        public string PrefabId = string.Empty;
        public int Count;
        public int UnitPrice;
        public int Quality;
        public int WeaponModifyLevel;
        public float ConditionSum;
        public float Condition;
        // 空字符串 = 敌人装备池；否则为玩家装备池的玩家名称。
        public string Owner = string.Empty;
        // 该行对应的库存列表，取出/贩卖时只操作这个列表。
        public List<StoredEntry> Source = null!;
    }

    private static readonly object stateLock = new object();
    private static readonly List<StoredEntry> stored = new List<StoredEntry>();
    private static readonly Dictionary<string, List<StoredEntry>> playerStored = new Dictionary<string, List<StoredEntry>>(StringComparer.OrdinalIgnoreCase);
    // 已回收过装备的 Team1 角色，避免重复提取。按角色引用记录：
    // 实体 ID 在实体移除后会被复用，用 ID 会把新刷出的 Team1 成员误判成已处理，
    // 导致只有第一位死亡成员被回收。
    private static readonly HashSet<Character> processedPlayers = new HashSet<Character>();
    // 已登记的死亡深潜敌人角色 ID。
    private static readonly HashSet<int> countedEnemies = new HashSet<int>();
    // 通过快捷交互(Improved Quick Interactions)远程打开回收界面的角色:
    // 打开时客户端在 RequestState 中携带远程标记, 之后该角色的回收请求不再做交互距离校验.
    private static readonly HashSet<Character> remoteUiPlayers = new HashSet<Character>();
    // 尚未等到遗物袋的死亡敌人：按角色名称计数，并记录尸体背包内物品 ID 用于补收溢出掉落物。
    private sealed class PendingCorpse
    {
        public int Count;
        // 尸体背包内物品 ID：用来精确补收被挤落到地面的溢出装备。
        public readonly HashSet<int> ItemIds = new HashSet<int>();
    }
    private static readonly Dictionary<string, PendingCorpse> pendingEnemyCorpses = new Dictionary<string, PendingCorpse>(StringComparer.OrdinalIgnoreCase);
    private static bool unlocked;
    private static bool playerUnlocked;
    private static bool autoCollectEnabled = true;
    // 回合结束仍有未处理库存时置位，下一巡回开始时统一结算。
    private static bool settlePending;
    // 已进入新巡回且结算尚未完成（等待主潜艇生成后重试）。
    private static bool settleArmed;
    private static bool settling;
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

        // 上一巡回遗留库存的结算：等主潜艇与生成点就绪后在主线程逐帧重试。
        bool shouldSettle;
        lock (stateLock) { shouldSettle = settleArmed && !settling; }
        if (shouldSettle) { Settle(); }

        if (!unlocked) { return; }

        // 玩家装备：死亡即可回收，不依赖遗物袋事件；逐帧检查成本很低。
        if (CollectDeadPlayerEquipment() > 0)
        {
            BroadcastState();
        }

        if (!autoCollectEnabled) { return; }

        // 每帧登记死亡敌人：despawnnow 会立即抹除尸体，10 秒轮询可能来不及记录，
        // 导致遗物袋生成后无人认领。
        RegisterDeadEnemies();

        autoCollectTimer += deltaTime;
        if (autoCollectTimer < RecyclerShared.AutoCollectInterval) { return; }
        autoCollectTimer = 0f;

        if (CollectDeadEnemyBags() > 0)
        {
            BroadcastState();
        }
    }

    internal static void Reset()
    {
        lock (stateLock)
        {
            settlePending = false;
            settleArmed = false;
            settling = false;
            stored.Clear();
            playerStored.Clear();
            ResetRuntimeState();
        }
    }

    /// <summary>回合结束：解锁与收集状态复位，但保留虚拟库存，等下一巡回开始时结算。</summary>
    internal static void ClearRound()
    {
        lock (stateLock)
        {
            ClearRoundLocked();
        }
    }

    private static void ClearRoundLocked()
    {
        settlePending = settlePending || stored.Count > 0 || playerStored.Count > 0;
        settleArmed = false;
        ResetRuntimeState();
    }

    private static void ResetRuntimeState()
    {
        unlocked = false;
        playerUnlocked = false;
        autoCollectEnabled = true;
        autoCollectTimer = 0f;
        processedPlayers.Clear();
        countedEnemies.Clear();
        pendingEnemyCorpses.Clear();
        remoteUiPlayers.Clear();
        packPrefabCache = null;
    }

    /// <summary>
    /// 新巡回开始：先强制复位解锁状态（兜底多人服务端可能漏掉回合结束钩子），再交由主线程结算遗留库存。
    /// </summary>
    internal static void OnRoundStarted()
    {
        // 单人战役 GameSession.StartRound 运行在 Task.Run 后台线程（CampaignMode.cs:309）：
        // 此处仅复位状态并置位 settleArmed，避免与主线程 Update() 并发枚举/清空 stored 与 playerStored，
        // 也避免在后台线程中创建物品或触发 UI 回调。
        lock (stateLock)
        {
            ClearRoundLocked();
            if (settlePending) { settleArmed = true; }
        }
    }

    /// <summary>
    /// 新巡回开始后的结算：玩家误入下一巡回时，敌人装备按当前售价折算成马克（0 价物品直接丢弃），
    /// 玩家装备沿用「送回至船」逻辑，整批打包进物资回收箱放回船上（装满自动续箱）。
    /// </summary>
    private static void Settle()
    {
        List<StoredEntry> enemySnapshot;
        List<StoredEntry> playerSnapshot;
        lock (stateLock)
        {
            if (!settleArmed || settling) { return; }
            if (stored.Count == 0 && playerStored.Count == 0)
            {
                settleArmed = false;
                settlePending = false;
                return;
            }
            settling = true;
            enemySnapshot = stored.Count > 0 ? new List<StoredEntry>(stored) : new List<StoredEntry>();
            playerSnapshot = new List<StoredEntry>();
            if (playerStored.Count > 0)
            {
                foreach (List<StoredEntry> list in playerStored.Values)
                {
                    playerSnapshot.AddRange(list);
                }
            }
        }

        bool changed = false;
        bool enemySettled = false;
        bool playerSettled = false;
        try
        {
            if (enemySnapshot.Count > 0)
            {
                int total = 0;
                foreach (StoredEntry entry in enemySnapshot)
                {
                    if (!ItemPrefab.Prefabs.TryGet(entry.PrefabId.ToIdentifier(), out ItemPrefab prefab)) { continue; }
                    int price = GetSellPrice(prefab);
                    if (price > 0) { total += price; }
                }
                if (total > 0) { CreditWallet(total); }
                enemySettled = true;
                changed = true;
            }

            if (playerSnapshot.Count > 0)
            {
                List<(ItemPrefab Prefab, StoredEntry Entry)> playerItems = new List<(ItemPrefab, StoredEntry)>(playerSnapshot.Count);
                foreach (StoredEntry entry in playerSnapshot)
                {
                    if (!ItemPrefab.Prefabs.TryGet(entry.PrefabId.ToIdentifier(), out ItemPrefab prefab)) { continue; }
                    playerItems.Add((prefab, entry));
                }
                if (playerItems.Count == 0 || SendSettledItemsToShip(playerItems))
                {
                    playerSettled = true;
                    changed = true;
                }
            }
        }
        finally
        {
            lock (stateLock)
            {
                if (enemySettled) { stored.Clear(); }
                if (playerSettled) { playerStored.Clear(); }
                if (stored.Count == 0 && playerStored.Count == 0)
                {
                    settleArmed = false;
                    settlePending = false;
                }
                settling = false;
            }
        }
        if (changed) { BroadcastState(); }
    }

    private static void CreditWallet(int amount)
    {
        if (amount <= 0) { return; }
        if (GameMain.GameSession?.GameMode is not CampaignMode campaign) { return; }
        // 结算收入与贩卖一致，统一进入战役银行（多人共用）。
        campaign.Bank.Give(amount);
    }

    /// <summary>玩家装备结算：整批共用船上的生成点与物资回收箱（装满自动续箱）。返回是否成功送回。</summary>
    private static bool SendSettledItemsToShip(List<(ItemPrefab Prefab, StoredEntry Entry)> items)
    {
        Submarine? targetSub = Submarine.MainSub ?? Character.Controlled?.Submarine;
        if (targetSub == null) { return false; }
        if (!TryFindSpawnPoint(targetSub, out Vector2 spawnPos)) { return false; }

        Item? crate = null;
        ItemContainer? crateContainer = null;
        foreach ((ItemPrefab prefab, StoredEntry entry) in items)
        {
            Item item = CreateItem(prefab, entry, spawnPos, targetSub);
            if (PutItemIntoCrate(item, spawnPos, targetSub, ref crate, ref crateContainer)) { NotifyItemSpawned(item); continue; }
            // 连续生成多个箱子仍装不下时，物品留在舱室地面。
            NotifyItemSpawned(item);
        }
        return true;
    }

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
        if (character == null) { return; }
        // 状态同步请求必须无条件响应：否则距离/队伍/存活校验失败时，
        // 客户端会永久停在“正在同步回收数据”（读档后站位偏差也会触发）。
        if (request.Kind == RecyclerRequestKind.RequestState)
        {
            // 远程会话标记复用 ToShip 字段: 快捷交互在交互距离外打开界面后,
            // 放行该角色的后续回收请求(超出 InteractRange 也能取出/贩卖/解锁).
            if (request.ToShip && !remoteUiPlayers.Contains(character))
            {
                remoteUiPlayers.Add(character);
            }
            DeliverState(client);
            return;
        }
        if (character.IsDead || character.IsIncapacitated) { return; }
        if (character.TeamID != CharacterTeamType.Team1) { return; }
        if (!IsNearRecycler(character) && !remoteUiPlayers.Contains(character)) { return; }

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
                // 手动收集前先补登记：自动收集关闭时逐帧登记不会执行。
                RegisterDeadEnemies();
                int collected = CollectDeadEnemyBags() + CollectDeadPlayerEquipment();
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

        RemoveItem(ssd);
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

    /// <summary>
    /// 扣款：单人直接扣战役银行；多人先扣玩家钱包，余额不足的部分再扣战役银行，合计不足则支付失败。
    /// </summary>
    private static bool TryPay(Character character, Client? client, int amount)
    {
        if (amount <= 0) { return true; }
        if (GameMain.GameSession?.GameMode is not CampaignMode campaign) { return false; }

        if (!GameMain.IsMultiplayer)
        {
            if (!campaign.Bank.TryDeduct(amount)) { return false; }
            return true;
        }

        // 多人战役里 GetWallet(null) 会抛异常，必须用客户端角色自己的钱包。
        Wallet wallet = client != null ? campaign.GetWallet(client) : character.Wallet;
        int fromWallet = Math.Min(wallet.Balance, amount);
        int fromBank = amount - fromWallet;
        if (fromBank > 0 && campaign.Bank.Balance < fromBank) { return false; }
        if (fromWallet > 0) { wallet.Give(-fromWallet); }
        if (fromBank > 0) { campaign.Bank.Give(-fromBank); }
        return true;
    }

    private static Item? FindSsd(Character character)
    {
        // 优先消耗玩家随身携带的 SSD；船上/容器里的只作为兜底，
        // 避免遍历顺序先命中船上的另一块 SSD，导致玩家手上的没被扣除。
        Item? shipSsd = null;
        // 兜底仅限玩家自己的潜艇，不能把哨站里的 SSD 当成消耗品。
        Submarine? outpost = Level.Loaded?.StartOutpost;
        Submarine? playerSub = Submarine.MainSub != null && Submarine.MainSub != outpost ? Submarine.MainSub : null;
        foreach (Item item in Item.ItemList)
        {
            if (item.Removed || !RecyclerShared.IsSsd(item)) { continue; }
            Entity owner = item.GetRootInventoryOwner();
            if (owner == character) { return item; }
            if (owner is Character) { continue; }
            if (shipSsd == null && playerSub != null && item.Submarine == playerSub)
            {
                shipSsd = item;
            }
        }
        return shipSsd;
    }

    /// <summary>
    /// 死亡瞬间快照（Character.Kill 前缀调用）：死亡当帧手里的武器可能被直接震落到地面，
    /// 逐帧扫描（RegisterDeadEnemies）会错过这些已离开背包的物品，
    /// 因此在击杀处理前先把背包内全部物品（含手持/穿戴）的 ID 登记到待认领记录。
    /// </summary>
    internal static void CaptureDeathInventory(Character character)
    {
        if (character == null || character.Removed || !character.IsHuman || character.IsDead) { return; }
        // 回收逻辑只在服务端/单机执行，多人客户端不做快照。
        if (GameMain.NetworkMember is { IsClient: true }) { return; }
        Submarine? outpost = Level.Loaded?.StartOutpost;
        if (outpost == null) { return; }
        if (!IsEnemyJob(character)) { return; }
        if (character.Submarine != outpost) { return; }
        if (character.Inventory == null) { return; }

        if (!pendingEnemyCorpses.TryGetValue(character.Name, out PendingCorpse? corpse))
        {
            corpse = new PendingCorpse();
            pendingEnemyCorpses[character.Name] = corpse;
        }
        foreach (Item item in character.Inventory.AllItemsMod)
        {
            corpse.ItemIds.Add(item.ID);
        }
    }

    /// <summary>
    /// 敌人装备回收第一步：登记哨站内死亡的深潜敌人，等待其变成遗物袋。
    /// 逐帧执行，保证 despawnnow 立即抹除尸体前已记录角色名称与背包物品 ID。
    /// </summary>
    private static void RegisterDeadEnemies()
    {
        Submarine? outpost = Level.Loaded?.StartOutpost;
        if (outpost == null) { return; }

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
            // 持续刷新该角色背包内物品 ID：装不进遗物袋的装备会被原版丢在尸体位置，
            // 用 ID 精确匹配，避免误收哨站物品。
            if (character.Inventory != null)
            {
                foreach (Item item in character.Inventory.AllItemsMod)
                {
                    corpse.ItemIds.Add(item.ID);
                }
            }
        }
    }

    /// <summary>
    /// 敌人装备回收第二步：只回收哨站内、由指定深潜敌人尸体生成的遗物袋（duffelbag）。
    /// 尸体本身不回收；原版会在尸体 despawn 后（约 30 秒）生成遗物袋，此时才会被收走。
    /// </summary>
    private static int CollectDeadEnemyBags()
    {
        Submarine? outpost = Level.Loaded?.StartOutpost;
        if (outpost == null) { return 0; }

        // 两段式：先收集候选遗物袋，再逐个回收。
        // 回收过程只会给袋子和内容物打上移除队列标记，与枚举分离后
        // 既避免枚举期间集合变化的风险，也无需复制整张物品表。
        List<Item>? bags = null;
        foreach (Item item in Item.ItemList)
        {
            if (item.Removed || item.IsInRemoveQueue || item.Submarine != outpost) { continue; }
            if (!IsRelicBag(item)) { continue; }
            // 只认领深潜敌人 job 的遗物袋：哨站 NPC 的遗物袋（含阵亡的哨站守卫）即使角色重名也必须排除。
            if (!IsEnemyJobBag(item)) { continue; }
            (bags ??= new List<Item>()).Add(item);
        }

        int collected = 0;
        if (bags != null)
        {
            foreach (Item bag in bags)
            {
                if (bag.Removed || bag.IsInRemoveQueue) { continue; }
                if (!TryClaimEnemyBag(bag, out PendingCorpse? corpse))
                {
                    // despawnnow 在登记前就抹掉了尸体，没有名字记录，只能按 job: 标签认领空壳袋。
                    corpse = new PendingCorpse();
                }
                collected += AbsorbRelicBag(bag, stored, corpse, outpost);
            }
        }

        // 补收：已登记尸体甩落到地面的物品（遗物袋装不下、或遗物袋未生成的情况），
        // 与遗物袋认领解耦，保证死亡瞬间被震落的武器不会掉队。
        collected += CollectTrackedGroundDrops(outpost);
        return collected;
    }

    /// <summary>
    /// 补收已登记尸体甩落到地面的物品：只认记录过的物品 ID，不按半径扫描，
    /// 避免把倒在旁边的哨站物品/被震落的装饰一起收走。
    /// </summary>
    private static int CollectTrackedGroundDrops(Submarine outpost)
    {
        if (pendingEnemyCorpses.Count == 0) { return 0; }

        int collected = 0;
        foreach (Item item in Item.ItemList)
        {
            if (item.Removed || item.IsInRemoveQueue) { continue; }
            if (item.ParentInventory != null) { continue; }
            if (item.Submarine != outpost) { continue; }
            if (!IsTrackedCorpseItem(item.ID)) { continue; }
            AbsorbItem(item, stored, ref collected);
            ForgetTrackedItem(item.ID);
        }
        return collected;
    }

    private static bool IsTrackedCorpseItem(int itemId)
    {
        foreach (PendingCorpse corpse in pendingEnemyCorpses.Values)
        {
            if (corpse.ItemIds.Contains(itemId)) { return true; }
        }
        return false;
    }

    /// <summary>物品被回收后从所有待认领记录里移除 ID，防止实体 ID 复用后误收新物品。</summary>
    private static void ForgetTrackedItem(int itemId)
    {
        foreach (PendingCorpse corpse in pendingEnemyCorpses.Values)
        {
            corpse.ItemIds.Remove(itemId);
        }
    }

    private static bool IsEnemyJob(Character character)
        => TalentsEnemy.EnemyTalentsPatch.IsAnyDeepEnemy(character);

    /// <summary>
    /// 遗物袋带 job:职业本地化名称 标签（由 Character.Despawn 写入）。
    /// 没有登记记录时用它兜底认定袋子属于深潜敌人，而不是普通船员或哨站 NPC。
    /// </summary>
    private static bool IsEnemyJobBag(Item bag)
    {
        foreach (Identifier jobId in TalentsEnemy.EnemyJobProfileRules.EnemyJobIdentifiers)
        {
            string jobName = TextManager.Get("JobName." + jobId.Value).Value;
            if (string.IsNullOrEmpty(jobName)) { continue; }
            if (bag.HasTag(("job:" + jobName).ToIdentifier())) { return true; }
        }
        return false;
    }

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
        RemoveItem(bag);

        // 装不进遗物袋的装备会被原版丢在尸体位置：只补收该角色背包内有记录的物品 ID，
        // 绝不按半径扫描，避免把倒在旁边的哨站物品/被震落的装饰一起收走。
        // 同理直接枚举 Item.ItemList: 回收只会把物品加入移除队列, 不会修改集合.
        foreach (Item drop in Item.ItemList)
        {
            if (drop.Removed || drop.IsInRemoveQueue || drop.ParentInventory != null) { continue; }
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

        // Gunsmith 武器：子容器里的配件随武器本身一起记录（GunsmithState/Attachments），
        // 不能再递归单独入库，否则取出时配件会重复（武器内还原一份 + 库存里还留一份）。
        if (item.GetComponent<ItemContainer>() is { } container)
        {
            bool keepSubContainerItems = FindGunsmithData(item) != null;
            int mainCapacity = container.Capacity;
            for (int slot = 0; slot < container.Inventory.slots.Length; slot++)
            {
                if (keepSubContainerItems && slot >= mainCapacity) { continue; }
                foreach (Item content in container.Inventory.slots[slot].Items.ToList())
                {
                    AbsorbItem(content, target, ref collected);
                }
            }
        }

        if (TryCollectVirtualAmmo(item, target))
        {
            collected++;
            return;
        }

        target.Add(CreateStoredEntry(item));
        RemoveItem(item);
        collected++;
    }

    /// <summary>
    /// 玩家装备：Team1 的人形生物（含 AI 船员与机器人，它们不算 IsPlayer）死亡即可回收，
    /// 按角色名称分池存放，禁止贩卖；回收专员自身除外。
    /// </summary>
    private static int CollectDeadPlayerEquipment()
    {
        if (!playerUnlocked) { return 0; }

        int collected = 0;
        foreach (Character character in Character.CharacterList.ToList())
        {
            if (character.Removed || !character.IsDead || !character.IsHuman) { continue; }
            if (character.TeamID != CharacterTeamType.Team1) { continue; }
            if (RecyclerShared.IsRecyclerNpc(character)) { continue; }
            if (character.Inventory == null) { continue; }
            if (!processedPlayers.Add(character)) { continue; }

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
            target.Add(CreateStoredEntry(item, 0f, 0f));
            RemoveItem(item);
            return true;
        }

        if (item.GetComponent<VirtualizedAmmoStorage>() is { } storage)
        {
            float rounds = item.Condition;
            if (rounds > 0f && TryGetPackPrefab(storage.AmmoIdentifier, out ItemPrefab packPrefab))
            {
                // 用物品自身的 MaxCondition 作为容量，保证还原出的耐久百分比与提示一致。
                float capacity = item.MaxCondition > 0f ? item.MaxCondition : packPrefab.Health;
                AddAmmoRounds(packPrefab, rounds, capacity, item.Quality, target);
            }
            else
            {
                StorePlain(item, target);
                return true;
            }
            RemoveItem(item);
            return true;
        }

        return false;
    }

    private static void StorePlain(Item item, List<StoredEntry> target)
    {
        target.Add(CreateStoredEntry(item));
        RemoveItem(item);
    }

    /// <summary>把物品的通用状态与 Gunsmith 配件数据打包成库存条目。</summary>
    private static StoredEntry CreateStoredEntry(Item item, float? conditionOverride = null, float? percentOverride = null)
    {
        StoredEntry entry = new StoredEntry
        {
            PrefabId = item.Prefab.Identifier.Value,
            Condition = conditionOverride ?? item.Condition,
            Percent = percentOverride ?? item.ConditionPercentage,
            Capacity = item.MaxCondition,
            Quality = item.Quality,
            WeaponModifyLevel = item.GetComponent<WeaponModifyMod.WeaponModify>()?.WeaponModifyLevel ?? 0
        };
        CaptureGunsmithState(item, entry);
        return entry;
    }

    /// <summary>
    /// 记录 Gunsmith 武器的状态：SavedState 是框架的配件选择 JSON；
    /// 同时按槽位记录子容器里的配件物品，取出时原样还原。
    /// 只处理带 GunsmithData 的武器，普通容器的子槽物品仍走递归入库，避免重复存储。
    /// </summary>
    private static void CaptureGunsmithState(Item item, StoredEntry entry)
    {
        ItemComponent? gunsmith = FindGunsmithData(item);
        if (gunsmith == null) { return; }
        entry.GunsmithState = GetGunsmithState(gunsmith);

        var inventory = item.OwnInventory;
        ItemContainer? container = item.GetComponent<ItemContainer>();
        if (inventory == null || container == null) { return; }

        // 跳过主容器槽位（弹匣/弹药由虚拟弹药逻辑单独处理），只记录子容器里的配件。
        for (int slot = container.Capacity; slot < inventory.slots.Length; slot++)
        {
            foreach (Item contained in inventory.slots[slot].Items)
            {
                if (contained == null || contained.Removed) { continue; }
                entry.Attachments ??= new List<StoredAttachment>();
                entry.Attachments.Add(new StoredAttachment
                {
                    SlotIndex = slot,
                    PrefabId = contained.Prefab.Identifier.Value,
                    Condition = contained.Condition,
                    Percent = contained.ConditionPercentage,
                    Capacity = contained.MaxCondition,
                    Quality = contained.Quality
                });
            }
        }
    }

    // GunsmithFramework 不保证被本插件引用：通过反射访问 GunsmithData.SavedState，避免编译期硬依赖。
    private static System.Reflection.PropertyInfo? gunsmithStateProperty;

    private static ItemComponent? FindGunsmithData(Item item)
    {
        foreach (ItemComponent component in item.Components)
        {
            if (component != null && component.GetType().Name == "GunsmithData") { return component; }
        }
        return null;
    }

    private static string GetGunsmithState(ItemComponent component)
    {
        if (component == null) { return string.Empty; }
        gunsmithStateProperty ??= component.GetType().GetProperty("SavedState",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public);
        return gunsmithStateProperty?.GetValue(component) as string ?? string.Empty;
    }

    private static void SetGunsmithState(Item item, string state)
    {
        if (string.IsNullOrEmpty(state)) { return; }
        ItemComponent? component = FindGunsmithData(item);
        if (component == null) { return; }
        gunsmithStateProperty ??= component.GetType().GetProperty("SavedState",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public);
        gunsmithStateProperty?.SetValue(component, state);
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
            AddAmmoRounds(packPrefab, pair.Value, packPrefab.Health, 0, target);
        }
        return true;
    }

    /// <summary>把发数写入同种弹药包的虚拟库存：优先补满容量相同的包，剩余按整包拆分。</summary>
    private static void AddAmmoRounds(ItemPrefab packPrefab, float rounds, float capacity, int quality, List<StoredEntry> target)
    {
        if (capacity <= 0f) { capacity = packPrefab.Health > 0f ? packPrefab.Health : 1f; }
        string prefabId = packPrefab.Identifier.Value;

        foreach (StoredEntry entry in target)
        {
            if (rounds <= 0f) { return; }
            if (!string.Equals(entry.PrefabId, prefabId, StringComparison.OrdinalIgnoreCase)) { continue; }
            if (entry.Quality != quality) { continue; }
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
                Capacity = capacity,
                Quality = quality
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
        GiveMoney(character, total);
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
            if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase) &&
                row.Source[i].Quality == row.Quality &&
                row.Source[i].WeaponModifyLevel == row.WeaponModifyLevel)
            {
                matched.Add(i);
            }
        }
        if (matched.Count == 0) { BroadcastState(); return; }

        int total = row.UnitPrice * matched.Count;
        RemoveStored(matched, row.Source);
        GiveMoney(character, total);
        BroadcastState();
        SendNotice(client, RecyclerNoticeKind.SoldRow, total, matched.Count);
    }

    private static void GiveMoney(Character character, int amount)
    {
        if (amount <= 0) { return; }
        // 贩卖所得优先存入战役银行（多人共用）。
        if (GameMain.GameSession?.GameMode is CampaignMode campaign)
        {
            campaign.Bank.Give(amount);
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
            if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase) &&
                row.Source[i].Quality == row.Quality &&
                row.Source[i].WeaponModifyLevel == row.WeaponModifyLevel)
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

    /// <summary>购物车批量取出：一次请求处理多行，送回时共用物资回收箱（装满自动续箱）。</summary>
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
                if (row.Source[i].PrefabId.Equals(row.PrefabId, StringComparison.OrdinalIgnoreCase) &&
                    row.Source[i].Quality == row.Quality &&
                row.Source[i].WeaponModifyLevel == row.WeaponModifyLevel)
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
                if (TryPutItemToCharacter(character, item))
                {
                    NotifyItemSpawned(item);
                    taken.Add(index);
                    moved++;
                    continue;
                }
                RemoveUnsyncedItem(item);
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

        // 整批共用物资回收箱；箱子装满时自动在同一位置再生成新箱子。
        Item? crate = null;
        ItemContainer? crateContainer = null;
        int moved = 0;
        foreach ((Row row, ItemPrefab prefab, List<int> matched) in picks)
        {
            List<int> taken = new List<int>();
            foreach (int index in matched)
            {
                StoredEntry entry = row.Source[index];
                Item item = CreateItem(prefab, entry, spawnPos, targetSub);
                if (PutItemIntoCrate(item, spawnPos, targetSub, ref crate, ref crateContainer))
                {
                    NotifyItemSpawned(item);
                    taken.Add(index);
                    moved++;
                    continue;
                }
                // 连续生成多个箱子仍装不下时物品留在货舱地面，同样视为已送回。
                NotifyItemSpawned(item);
                taken.Add(index);
                moved++;
            }
            if (taken.Count > 0) { results.Add((row, taken)); }
        }
        return moved;
    }

    /// <summary>
    /// 把物品放进角色身上：优先主物品栏，槽位不够时依次尝试角色携带的容器（背包、工具带等）。
    /// </summary>
    private static bool TryPutItemToCharacter(Character character, Item item)
    {
        // CharacterInventory.TryPutItem 必须显式传入槽位类型，否则直接返回 false。
        if (character.Inventory.TryPutItem(item, character, CharacterInventory.AnySlot)) { return true; }
        // 主物品栏已满：尝试随身容器（背包/工具带等），容器内容物单独占空间，不会改动角色槽位。
        foreach (Item equipped in character.Inventory.AllItems)
        {
            if (equipped == null || equipped.Removed) { continue; }
            ItemContainer? container = equipped.GetComponent<ItemContainer>();
            if (container?.Inventory == null) { continue; }
            if (container.Inventory.TryPutItem(item, null)) { return true; }
        }
        return false;
    }

    /// <summary>
    /// 丢弃从未同步给客户端的本地物品：直接 Remove 而不是走移除队列，
    /// 否则会向客户端广播未知实体的移除事件，导致 “entity not found / Error while reading EntityEvent”。
    /// </summary>
    private static void RemoveUnsyncedItem(Item item)
    {
        if (item == null || item.Removed) { return; }
        item.Remove();
    }

    private static int TakeImmediate(Character character, ItemPrefab prefab, List<StoredEntry> source, List<int> matched, List<int> taken)
    {
        int moved = 0;
        foreach (int index in matched)
        {
            StoredEntry entry = source[index];
            Item item = CreateItem(prefab, entry, character.Position, character.Submarine);
            if (TryPutItemToCharacter(character, item))
            {
                NotifyItemSpawned(item);
                taken.Add(index);
                moved++;
                continue;
            }
            RemoveUnsyncedItem(item);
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
            if (PutItemIntoCrate(item, spawnPos, targetSub, ref crate, ref crateContainer))
            {
                NotifyItemSpawned(item);
                taken.Add(index);
                moved++;
                continue;
            }
            // 连续生成多个箱子仍装不下时，物品直接留在舱室地面，同样视为已送回。
            NotifyItemSpawned(item);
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
        // 先还原品质：品质会影响 MaxCondition，再按耐久百分比还原才能与列表显示一致。
        if (entry.Quality > 0)
        {
            item.Quality = entry.Quality;
        }
        if (entry.WeaponModifyLevel != 0 && item.GetComponent<WeaponModifyMod.WeaponModify>() is { } weaponModify)
        {
            weaponModify.WeaponModifyLevel = entry.WeaponModifyLevel;
        }
        // 按记录的百分比还原，抵消品质/系数造成的 MaxCondition 差异，保证与列表显示一致。
        if (entry.Percent > 0f && item.MaxCondition > 0f)
        {
            item.Condition = entry.Percent / 100f * item.MaxCondition;
        }
        else
        {
            item.Condition = entry.Condition;
        }
        RestoreGunsmithState(item, entry);
        return item;
    }

    /// <summary>
    /// 还原 Gunsmith 配置与子容器配件。配件先入槽但不发网络事件，
    /// 由 NotifyItemSpawned 在武器生成事件之后统一补发，避免客户端收到未知实体引用。
    /// </summary>
    private static void RestoreGunsmithState(Item item, StoredEntry entry)
    {
        SetGunsmithState(item, entry.GunsmithState);
        if (entry.Attachments == null || entry.Attachments.Count == 0) { return; }

        var inventory = item.OwnInventory;
        if (inventory == null) { return; }

        foreach (StoredAttachment attachment in entry.Attachments)
        {
            if (attachment.SlotIndex < 0 || attachment.SlotIndex >= inventory.slots.Length) { continue; }
            if (!ItemPrefab.Prefabs.TryGet(attachment.PrefabId.ToIdentifier(), out ItemPrefab prefab)) { continue; }

            Item contained = new Item(prefab, item.WorldPosition, item.Submarine);
            if (attachment.Quality > 0) { contained.Quality = attachment.Quality; }
            contained.Condition = attachment.Percent > 0f && contained.MaxCondition > 0f
                ? attachment.Percent / 100f * contained.MaxCondition
                : attachment.Condition;

            // 触发 OnInserted 特效（瞄准镜射程、枪口音效等），但不发网络事件。
            bool inserted = inventory.TryPutItem(contained, attachment.SlotIndex,
                allowSwapping: false, allowCombine: false, user: null,
                createNetworkEvent: false, ignoreCondition: false, triggerOnInsertedEffects: true) == true;
            if (!inserted) { RemoveUnsyncedItem(contained); }
        }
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
            RemoveItem(crate);
            crate = null;
            return;
        }
        NotifyItemSpawned(crate);
    }

    /// <summary>
    /// 把物品放进物资回收箱：当前箱子装满时，在同一位置再生成一个新箱子继续装。
    /// 返回 false 表示新箱子仍装不下（例如物品体积超过箱子容量），由调用方决定是否放地面。
    /// </summary>
    private static bool PutItemIntoCrate(Item item, Vector2 worldPosition, Submarine submarine,
        ref Item? crate, ref ItemContainer? crateContainer)
    {
        if (crate == null || crateContainer == null)
        {
            TrySpawnCrate(worldPosition, submarine, out crate, out crateContainer);
            if (crateContainer == null) { return false; }
        }
        if (crateContainer.Inventory.TryPutItem(item, null)) { return true; }

        // 当前箱子已满：在同一位置生成新箱子重试一次；新箱子会成为本批次后续物品的目标箱。
        TrySpawnCrate(worldPosition, submarine, out crate, out crateContainer);
        if (crateContainer == null) { return false; }
        return crateContainer.Inventory.TryPutItem(item, null);
    }

    /// <summary>
    /// 多人服务端：为本地创建的物品补发网络生成事件，否则客户端不知道这个实体。
    /// 必须在物品完成放置后调用，事件会记录其库存归属与槽位。
    /// </summary>
    private static void NotifyItemSpawned(Item item)
    {
#if SERVER
        if (!GameMain.IsMultiplayer || GameMain.Server == null || Entity.Spawner == null) { return; }
        Entity.Spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(item));

        // 服务端本地新建的武器自带配件：父实体事件在前，配件事件紧随其后，
        // 否则客户端会因引用未知实体而读包失败。
        var inventory = item.OwnInventory;
        if (inventory == null) { return; }
        ItemContainer? container = item.GetComponent<ItemContainer>();
        int firstSubSlot = container?.Capacity ?? 0;
        for (int slot = firstSubSlot; slot < inventory.slots.Length; slot++)
        {
            foreach (Item contained in inventory.slots[slot].Items)
            {
                if (contained == null || contained.Removed) { continue; }
                Entity.Spawner.CreateNetworkEvent(new EntitySpawner.SpawnEntity(contained));
            }
        }
#endif
    }

    /// <summary>
    /// 移除物品必须交给 EntitySpawner 队列：多人下由它发送移除事件并安全回收实体 ID。
    /// 直接 Item.Remove() 只会在服务端删除实体，客户端仍保留该 ID，
    /// 之后服务器复用该 ID 生成新实体时，客户端会因"ID 已被占用"读取失败并被踢出。
    /// </summary>
    private static void RemoveItem(Item item)
    {
        if (item == null || item.Removed) { return; }
        if (Entity.Spawner != null)
        {
            Entity.Spawner.AddItemToRemoveQueue(item);
            return;
        }
        item.Remove();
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
        Dictionary<string, Row> byKey = new Dictionary<string, Row>(StringComparer.OrdinalIgnoreCase);
        foreach (StoredEntry entry in source)
        {
            // 同一 prefab 的不同品质或改装等级分开成行：取出时可原样还原，价格/耐久也按行独立显示。
            string key = entry.PrefabId + "\u0001" + entry.Quality + "\u0001" + entry.WeaponModifyLevel;
            if (!byKey.TryGetValue(key, out Row? row))
            {
                if (!ItemPrefab.Prefabs.TryGet(entry.PrefabId.ToIdentifier(), out ItemPrefab prefab)) { continue; }
                row = new Row
                {
                    PrefabId = entry.PrefabId,
                    Quality = entry.Quality,
                    WeaponModifyLevel = entry.WeaponModifyLevel,
                    // 玩家装备禁止贩卖：单价固定为 0。
                    UnitPrice = owner.Length == 0 ? GetSellPrice(prefab) : 0,
                    Owner = owner,
                    Source = source
                };
                byKey.Add(key, row);
                rows.Add(row);
                prefabs[entry.PrefabId] = prefab;
            }
            row.Count++;
            row.ConditionSum += entry.Percent;
        }
        foreach (Row row in byKey.Values)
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

    // 状态同步的行数上限: 网络序列化数组按 ArrayMaxSize 位宽写长度,
    // 超过位宽上限会静默截断长度导致客户端读错行数, 这里主动截断并标记.
    private const int MaxStateRows = 1000;

    private static RecyclerStateMessage BuildState()
    {
        List<Row> rows = BuildRows();
        bool truncated = rows.Count > MaxStateRows;
        if (truncated)
        {
            rows = rows.Take(MaxStateRows).ToList();
        }
        return new RecyclerStateMessage
        {
            Unlocked = unlocked,
            AutoCollectEnabled = autoCollectEnabled,
            PlayerUnlocked = playerUnlocked,
            PrefabIds = rows.Select(r => r.PrefabId).ToArray(),
            Counts = rows.Select(r => r.Count).ToArray(),
            UnitPrices = rows.Select(r => r.UnitPrice).ToArray(),
            Conditions = rows.Select(r => r.Condition).ToArray(),
            Qualities = rows.Select(r => r.Quality).ToArray(),
            WeaponModifyLevels = rows.Select(r => r.WeaponModifyLevel).ToArray(),
            Owners = rows.Select(r => r.Owner).ToArray(),
            Truncated = truncated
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

/// <summary>
/// 击杀瞬间快照深潜敌人的背包物品：Character.Kill 前先把物品 ID 登记到待认领记录，
/// 避免死亡当帧手中武器被震落到地面后，逐帧扫描因物品已离开背包而漏记。
/// </summary>
[HarmonyPatch(typeof(Character), "Kill")]
internal static class RecyclerDeathSnapshotPatch
{
    private static void Prefix(Character __instance)
    {
        RecyclerServer.CaptureDeathInventory(__instance);
    }
}
