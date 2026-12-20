namespace RecyclerMerchant;

internal static class RecyclerUI
{
    private static GUIFrame? window;
    private static GUIFrame? takeDialog;
    private static GUIFrame? sellConfirm;
    private static GUIFrame? unlockConfirm;
    private static GUIFrame? cartConfirm;
    private static bool pendingRebuild;
    private static bool hasState;
    // 远程会话(快捷交互等途径在交互距离外打开): 不做距离自动关闭, 并让服务端放行回收请求.
    private static bool remoteSession;
    // 多人同步超时计时：服务端未响应时避免界面永久停在“正在同步回收数据”。
    private static float syncTimer;
    private static bool syncFailed;
    private static bool stateUnlocked;
    private static bool statePlayerUnlocked;
    private static bool stateAuto = true;
    // 装备模式：false = 敌人装备（默认），true = 玩家装备。
    private static bool playerMode;
    private static string selectedOwner = string.Empty;
    private static string[] owners = Array.Empty<string>();
    // 购物车：键为 归属玩家 + 分隔符 + prefabId，值为数量。
    private static readonly Dictionary<string, int> cart = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
    // 图标着色：橙色，避免在深色列表或浅色按钮上看不清。
    private static readonly Color iconTint = new Color(255, 166, 48);
    // 已加入购物车的行背景色（调暗的橙色，直接铺色而不是给深色按钮贴图染色）。
    private static readonly Color cartRowTint = new Color(168, 104, 30, 215);
    private static string[] prefabIds = Array.Empty<string>();
    private static int[] counts = Array.Empty<int>();
    private static int[] prices = Array.Empty<int>();
    private static float[] conditions = Array.Empty<float>();
    // 每行品质等级（0-3，0 不显示品质标签）。
    private static int[] qualities = Array.Empty<int>();
    // 每行 WeaponModify 改装等级（0 不显示改装标签）。
    private static int[] weaponModifyLevels = Array.Empty<int>();
    private static RecyclerCategory category = RecyclerCategory.All;
    private static RecyclerSort sortMode = RecyclerSort.None;
    private static string searchText = string.Empty;
    private static GUIListBox? activeList;
    // 服务端因行数超限截断了状态(仅多人大库存时), 界面提示用搜索/分类缩小范围.
    private static bool stateTruncated;
    // 列表虚拟化: 只构建视口内的行(上下各留 RowBuffer 行缓冲), 其余高度用占位撑起滚动条.
    private static List<(int Index, ItemPrefab Prefab, int Count, int Price)> visibleRows;
    private static int builtRowCount = -1;
    private static int builtFirstRow = -1;
    private static int builtLastRow = -1;
    private static float lastScrollValue = float.NaN;
    // 视口外缓冲行数: 越大滚动时重建频率越低, 快速拖动滚动条更顺滑.
    private const int RowBuffer = 10;
    // 购物车侧栏的动态控件，加入购物车时只刷新它们，不重建整个窗口（避免列表滚动位置被重置）。
    private static GUITextBlock? cartTitleText;
    private static GUIButton? cartTakeButton;
    private static GUIButton? cartShipButton;
    private static int lastTakeAmount;
    private static float interactionTimer;
    private static GameSession? lastSession;

    internal static void Init()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<NetworkHeader, RecyclerStateMessage>(NetworkHeader.RecyclerState, OnState);
        DeepDivingArmory.Plugin.Network.RegisterHandler<NetworkHeader, RecyclerNotice>(NetworkHeader.RecyclerNotice, OnNotice);
        RecyclerServer.InitLocal(OnState, OnNotice);
    }

    internal static void Update(float deltaTime)
    {
        // 单机「重试」走 LoadPreviousSave 直接重新读档，不会触发回合结束钩子，
        // 这里用会话实例变化兜底：重试/读档/切存档时立即关闭窗口并清空解锁界面状态。
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, lastSession))
        {
            lastSession = session;
            ClearRound();
        }

        interactionTimer += deltaTime;
        if (interactionTimer >= 1f)
        {
            interactionTimer = 0f;
            EnsureInteractions();
        }

        if (window == null) { return; }

        if (!remoteSession && Character.Controlled != null && !HasRecyclerNear())
        {
            CloseWindow();
            return;
        }

        // 右键关闭：优先关闭确认框，其次取出弹层，最后关闭主窗口。
        if (PlayerInput.SecondaryMouseButtonClicked() &&
            (GUI.IsMouseOn(window) || (sellConfirm != null && GUI.IsMouseOn(sellConfirm)) || (unlockConfirm != null && GUI.IsMouseOn(unlockConfirm)) || (cartConfirm != null && GUI.IsMouseOn(cartConfirm))))
        {
            if (unlockConfirm != null) { CloseUnlockConfirm(); }
            else if (cartConfirm != null) { CloseCartConfirm(); }
            else if (sellConfirm != null) { CloseSellConfirm(); }
            else if (takeDialog != null) { CloseTakeDialog(); }
            else { CloseWindow(); }
            return;
        }

        // 多人：状态请求发出后 5 秒仍未收到回应时切换为超时提示，可重试或关闭。
        if (!hasState && !syncFailed && GameMain.IsMultiplayer)
        {
            syncTimer += deltaTime;
            if (syncTimer >= 5f)
            {
                syncFailed = true;
                pendingRebuild = true;
            }
        }

        window.AddToGUIUpdateList();

        if (pendingRebuild)
        {
            pendingRebuild = false;
            Rebuild();
            return;
        }

        // 虚拟列表: 滚动位置变化时只重建视口内的行.
        UpdateVirtualList();
    }

    /// <summary>ESC 键拦截（由插件钩子调用），窗口打开时优先关闭窗口。</summary>
    internal static bool HandleEscape()
    {
        if (window == null) { return false; }
        if (unlockConfirm != null) { CloseUnlockConfirm(); }
        else if (cartConfirm != null) { CloseCartConfirm(); }
        else if (sellConfirm != null) { CloseSellConfirm(); }
        else if (takeDialog != null) { CloseTakeDialog(); }
        else { CloseWindow(); }
        return true;
    }

    // 兜底：确保回收专员具备商店交互（正常哨站 NPC 已由 CampaignMode 分配，此处仅处理缺失的情况）。
    private static void EnsureInteractions()
    {
        if (GameMain.GameSession?.GameMode is not CampaignMode campaign) { return; }
        foreach (Character npc in Character.CharacterList)
        {
            if (npc.Removed || npc.IsDead) { continue; }
            if (!RecyclerShared.IsRecyclerNpc(npc)) { continue; }
            if (npc.CampaignInteractionType != CampaignMode.InteractionType.None) { continue; }
            campaign.AssignNPCMenuInteraction(npc, CampaignMode.InteractionType.Store);
        }
    }

    internal static void ClearRound()
    {
        CloseWindow();
        hasState = false;
        syncTimer = 0f;
        syncFailed = false;
        stateUnlocked = false;
        statePlayerUnlocked = false;
        stateAuto = true;
        playerMode = false;
        selectedOwner = string.Empty;
        owners = Array.Empty<string>();
        cart.Clear();
        prefabIds = Array.Empty<string>();
        counts = Array.Empty<int>();
        prices = Array.Empty<int>();
        conditions = Array.Empty<float>();
        qualities = Array.Empty<int>();
        weaponModifyLevels = Array.Empty<int>();
        category = RecyclerCategory.All;
        sortMode = RecyclerSort.None;
        searchText = string.Empty;
        activeList = null;
        pendingRebuild = false;
        lastTakeAmount = 0;
    }

    internal static void Open(bool remote = false)
    {
        CloseWindow();
        remoteSession = remote;
        hasState = false;
        syncTimer = 0f;
        syncFailed = false;
        category = RecyclerCategory.All;
        window = new GUIFrame(new RectTransform(new Vector2(0.5f, 0.68f), GUI.Canvas, Anchor.Center), style: "GUIFrame");
        pendingRebuild = true;
        Send(RecyclerRequestKind.RequestState, remoteFlag: remoteSession);
    }

    private static bool HasRecyclerNear()
    {
        if (Character.Controlled == null) { return false; }
        foreach (Character npc in Character.CharacterList)
        {
            if (npc.Removed || npc.IsDead) { continue; }
            if (!RecyclerShared.IsRecyclerNpc(npc)) { continue; }
            if (Vector2.DistanceSquared(npc.WorldPosition, Character.Controlled.WorldPosition) <= 600f * 600f)
            {
                return true;
            }
        }
        return false;
    }

    private static void Send(RecyclerRequestKind kind, int rowIndex = -1, int amount = 0, bool remoteFlag = false)
    {
        if (!GameMain.IsMultiplayer)
        {
            RecyclerServer.HandleLocalRequest(kind, rowIndex, amount);
            return;
        }
        // 数组字段必须非空，否则网络序列化 WriteArray 会抛 ArgumentNullException。
        DeepDivingArmory.Plugin.Network.Send(NetworkHeader.RecyclerRequest, new RecyclerRequest
        {
            Kind = kind,
            RowIndex = rowIndex,
            Amount = amount,
            RowIndices = Array.Empty<int>(),
            Amounts = Array.Empty<int>(),
            // 仅 RequestState 使用: 携带远程会话标记, 服务端据此放行交互距离外的回收请求
            ToShip = remoteFlag
        });
    }

    /// <summary>购物车批量取出：一次请求处理所有已选物品，送回时共用物资回收箱（装满自动续箱）。</summary>
    private static void SendCart(bool toShip)
    {
        int kinds = 0;
        int requested = 0;
        List<int> rowIndices = new List<int>();
        List<int> amounts = new List<int>();
        for (int i = 0; i < prefabIds.Length; i++)
        {
            if (!cart.TryGetValue(CartKey(i), out int amount)) { continue; }
            int count = i < counts.Length ? counts[i] : 0;
            amount = Math.Min(amount, count);
            if (amount <= 0) { continue; }
            rowIndices.Add(i);
            amounts.Add(amount);
            kinds++;
            requested += amount;
        }
        if (rowIndices.Count == 0)
        {
            cart.Clear();
            pendingRebuild = true;
            Message(TextManager.Get("deep-recycler.msg.cartempty"));
            return;
        }

        lastTakeAmount = requested;
        cart.Clear();
        pendingRebuild = true;
        RecyclerRequest request = new RecyclerRequest
        {
            Kind = RecyclerRequestKind.TakeCart,
            RowIndices = rowIndices.ToArray(),
            Amounts = amounts.ToArray(),
            ToShip = toShip
        };
        if (!GameMain.IsMultiplayer)
        {
            RecyclerServer.HandleLocalRequest(request);
            return;
        }
        DeepDivingArmory.Plugin.Network.Send(NetworkHeader.RecyclerRequest, request);
    }

    /// <summary>购物车键：玩家归属 + prefabId + 品质 + 改装等级，避免不同状态的物品互相覆盖。</summary>
    private static string CartKey(int rowIndex)
    {
        string owner = rowIndex >= 0 && rowIndex < owners.Length ? owners[rowIndex] ?? string.Empty : string.Empty;
        string prefabId = rowIndex >= 0 && rowIndex < prefabIds.Length ? prefabIds[rowIndex] ?? string.Empty : string.Empty;
        int quality = rowIndex >= 0 && rowIndex < qualities.Length ? qualities[rowIndex] : 0;
        int weaponModifyLevel = rowIndex >= 0 && rowIndex < weaponModifyLevels.Length ? weaponModifyLevels[rowIndex] : 0;
        return owner + "\u0001" + prefabId + "\u0001" + quality + "\u0001" + weaponModifyLevel;
    }

    /// <summary>状态刷新后清掉已不存在的购物车项，并收敛数量。</summary>
    private static void PruneCart()
    {
        if (cart.Count == 0) { return; }
        Dictionary<string, int> limits = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < prefabIds.Length; i++)
        {
            string key = CartKey(i);
            limits.TryGetValue(key, out int limit);
            limits[key] = limit + (i < counts.Length ? counts[i] : 0);
        }
        foreach (string key in cart.Keys.ToList())
        {
            if (!limits.TryGetValue(key, out int limit) || limit <= 0)
            {
                cart.Remove(key);
                continue;
            }
            if (cart[key] > limit) { cart[key] = limit; }
        }
    }

    private static void CloseWindow()
    {
        remoteSession = false;
        visibleRows = null;
        builtRowCount = -1;
        builtFirstRow = -1;
        builtLastRow = -1;
        lastScrollValue = float.NaN;
        CloseSellConfirm();
        CloseUnlockConfirm();
        CloseCartConfirm();
        takeDialog = null;
        activeList = null;
        cartTitleText = null;
        cartTakeButton = null;
        cartShipButton = null;
        if (window == null) { return; }
        window.Parent?.RemoveChild(window);
        window = null;
    }

    private static void CloseUnlockConfirm()
    {
        if (unlockConfirm == null) { return; }
        unlockConfirm.Parent?.RemoveChild(unlockConfirm);
        unlockConfirm = null;
    }

    private static void CloseSellConfirm()
    {
        if (sellConfirm == null) { return; }
        sellConfirm.Parent?.RemoveChild(sellConfirm);
        sellConfirm = null;
    }

    private static void CloseCartConfirm()
    {
        if (cartConfirm == null) { return; }
        cartConfirm.Parent?.RemoveChild(cartConfirm);
        cartConfirm = null;
    }

    /// <summary>
    /// 居中的是/否确认框。原版 GUIMessageBox 的两个按钮各占 60% 宽，双按钮会向右溢出，
    /// 这里自绘固定布局，保证按钮成对居中。
    /// </summary>
    private static GUIFrame? ShowConfirm(LocalizedString text, Action onYes, Action onClose)
    {
        if (window == null) { return null; }

        GUIFrame frame = new GUIFrame(new RectTransform(new Vector2(0.62f, 0.3f), window.RectTransform, Anchor.Center), style: "GUIFrame");

        new GUITextBlock(new RectTransform(new Vector2(0.9f, 0.14f), frame.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.07f) },
            TextManager.Get("deep-recycler.title"), font: GUIStyle.SubHeadingFont, textAlignment: Alignment.Center);

        new GUITextBlock(new RectTransform(new Vector2(0.88f, 0.34f), frame.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.26f) },
            text, textAlignment: Alignment.Center, wrap: true);

        // 两个按钮以背景框中心为对称轴：左 -0.19、右 +0.19，各占 34% 宽，垂直居中偏下。
        new GUIButton(new RectTransform(new Vector2(0.34f, 0.18f), frame.RectTransform, Anchor.Center) { RelativeOffset = new Vector2(-0.19f, 0.30f) },
            TextManager.Get("deep-recycler.unlock.yes"), style: "DeviceButton")
        {
            OnClicked = (_, _) =>
            {
                onYes();
                onClose();
                return true;
            }
        };
        new GUIButton(new RectTransform(new Vector2(0.34f, 0.18f), frame.RectTransform, Anchor.Center) { RelativeOffset = new Vector2(0.19f, 0.30f) },
            TextManager.Get("deep-recycler.unlock.no"), style: "DeviceButton")
        {
            OnClicked = (_, _) =>
            {
                onClose();
                return true;
            }
        };
        return frame;
    }

    /// <summary>购物车「获得 / 送回」前的确认窗口，避免误操作一次性取空购物车。</summary>
    private static void ConfirmCart(bool toShip)
    {
        int kinds = 0;
        int total = 0;
        foreach (KeyValuePair<string, int> pair in cart)
        {
            kinds++;
            total += pair.Value;
        }
        if (total <= 0)
        {
            Message(TextManager.Get("deep-recycler.msg.cartempty"));
            return;
        }

        CloseCartConfirm();
        string textKey = toShip ? "deep-recycler.cart.ship.confirm" : "deep-recycler.cart.take.confirm";
        cartConfirm = ShowConfirm(
            TextManager.GetWithVariables(textKey, ("[kinds]", kinds.ToString()), ("[count]", total.ToString())),
            () => SendCart(toShip),
            CloseCartConfirm);
    }

    private static void SendSellRequest()
    {
        int total = 0;
        for (int i = 0; i < counts.Length && i < prices.Length; i++)
        {
            total += counts[i] * prices[i];
        }
        if (total <= 0)
        {
            Message(TextManager.Get("deep-recycler.msg.nothingsellable"));
            return;
        }

        sellConfirm = ShowConfirm(
            TextManager.GetWithVariable("deep-recycler.sell.confirm", "[amount]", total.ToString()),
            () => Send(RecyclerRequestKind.Sell),
            CloseSellConfirm);
    }

    private static void CloseTakeDialog()
    {
        if (takeDialog != null)
        {
            takeDialog.Parent?.RemoveChild(takeDialog);
            takeDialog = null;
        }
    }

    private static void OnState(RecyclerStateMessage message)
    {
        stateUnlocked = message.Unlocked;
        statePlayerUnlocked = message.PlayerUnlocked;
        stateAuto = message.AutoCollectEnabled;
        stateTruncated = message.Truncated;
        prefabIds = message.PrefabIds;
        counts = message.Counts;
        prices = message.UnitPrices;
        conditions = message.Conditions ?? Array.Empty<float>();
        qualities = message.Qualities ?? Array.Empty<int>();
        weaponModifyLevels = message.WeaponModifyLevels ?? Array.Empty<int>();
        owners = message.Owners ?? Array.Empty<string>();
        if (playerMode)
        {
            string[] names = GetPlayerNames();
            if (names.Length == 0) { selectedOwner = string.Empty; }
            else if (Array.IndexOf(names, selectedOwner) < 0) { selectedOwner = names[0]; }
        }
        hasState = true;
        syncFailed = false;
        syncTimer = 0f;
        PruneCart();
        pendingRebuild = true;
    }

    private static string[] GetPlayerNames()
    {
        List<string> names = new List<string>();
        foreach (string owner in owners)
        {
            if (string.IsNullOrEmpty(owner)) { continue; }
            if (!names.Contains(owner)) { names.Add(owner); }
        }
        return names.ToArray();
    }

    private static void OnNotice(RecyclerNotice notice)
    {
        switch (notice.Kind)
        {
            case RecyclerNoticeKind.UnlockDenied:
                if (!stateUnlocked)
                {
                    Message(TextManager.Get("deep-recycler.unlock.denied"));
                }
                break;

            case RecyclerNoticeKind.Unlocked:
                SoundPlayer.PlaySound("deep_recycler_ssd", 0.8f);
                pendingRebuild = true;
                break;

            case RecyclerNoticeKind.Collected:
                Message(TextManager.GetWithVariable("deep-recycler.msg.collected", "[count]", notice.Amount.ToString()));
                break;

            case RecyclerNoticeKind.Nothing:
                Message(TextManager.Get("deep-recycler.msg.nothing"));
                break;

            case RecyclerNoticeKind.Sold:
                Message(TextManager.GetWithVariable("deep-recycler.msg.sold", "[amount]", notice.Amount.ToString()));
                break;

            case RecyclerNoticeKind.SoldRow:
                Message(TextManager.GetWithVariables("deep-recycler.msg.soldrow",
                    ("[count]", notice.Count.ToString()), ("[amount]", notice.Amount.ToString())));
                break;

            case RecyclerNoticeKind.TakenImmediate:
                if (lastTakeAmount > 0 && notice.Amount < lastTakeAmount)
                {
                    Message(TextManager.GetWithVariables("deep-recycler.msg.taken.partial",
                        ("[count]", notice.Amount.ToString()), ("[requested]", lastTakeAmount.ToString())));
                }
                else
                {
                    Message(TextManager.GetWithVariable("deep-recycler.msg.taken.immediate", "[count]", notice.Amount.ToString()));
                }
                lastTakeAmount = 0;
                break;

            case RecyclerNoticeKind.TakenToShip:
                Message(TextManager.GetWithVariable("deep-recycler.msg.taken.toship", "[count]", notice.Amount.ToString()));
                lastTakeAmount = 0;
                break;

            case RecyclerNoticeKind.NoOutpost:
                Message(TextManager.Get("deep-recycler.msg.nooutpost"));
                break;

            case RecyclerNoticeKind.NotUnlocked:
                Message(TextManager.Get("deep-recycler.msg.notunlocked"));
                break;

            case RecyclerNoticeKind.CrateFailed:
                Message(TextManager.Get("deep-recycler.msg.cratefailed"));
                break;

            case RecyclerNoticeKind.SoldZeroPrice:
                Message(TextManager.Get("deep-recycler.msg.soldzero"));
                break;

            case RecyclerNoticeKind.NothingSellable:
                Message(TextManager.Get("deep-recycler.msg.nothingsellable"));
                break;

            case RecyclerNoticeKind.PlayerUnlocked:
                SoundPlayer.PlaySound("deep_recycler_player_unlock", 0.8f);
                playerMode = true;
                selectedOwner = string.Empty;
                pendingRebuild = true;
                Message(TextManager.Get("deep-recycler.msg.playerunlocked"));
                break;

            case RecyclerNoticeKind.PlayerUnlockDenied:
                Message(TextManager.Get("deep-recycler.msg.playerunlockdenied"));
                break;
        }
    }

    private static void Message(LocalizedString text)
    {
        new GUIMessageBox(TextManager.Get("deep-recycler.title"), text);
    }

    private static void Rebuild()
    {
        if (window == null) { return; }
        takeDialog = null;
        window.ClearChildren();

        // 标题栏即拖动把手：按住标题区域可拖动窗口（同容器窗口）。
        var titleBar = new GUIFrame(new RectTransform(new Vector2(1f, 0.1f), window.RectTransform, Anchor.TopCenter), style: null);
        new GUITextBlock(new RectTransform(new Vector2(0.7f, 1f), titleBar.RectTransform, Anchor.CenterLeft),
            TextManager.Get("deep-recycler.title"), font: GUIStyle.SubHeadingFont);
        // 把手置于文字之上并保持透明，避免悬停时整条标题栏出现高亮底色。
        var dragHandle = new GUIDragHandle(new RectTransform(Vector2.One, titleBar.RectTransform), window.RectTransform, style: null)
        {
            Color = Color.Transparent,
            HoverColor = Color.Transparent,
            SelectedColor = Color.Transparent,
            PressedColor = Color.Transparent
        };
        new GUIImage(new RectTransform(new Point(24, 16), dragHandle.RectTransform, Anchor.TopCenter) { AbsoluteOffset = new Point(0, 6) },
            style: "GUIDragIndicatorHorizontal");

        var body = new GUIFrame(new RectTransform(new Vector2(1f, 0.9f), window.RectTransform, Anchor.BottomCenter), style: null);

        if (!hasState)
        {
            if (syncFailed)
            {
                BuildSyncFailed(body);
                return;
            }
            new GUITextBlock(new RectTransform(new Vector2(0.9f, 0.3f), body.RectTransform, Anchor.Center),
                TextManager.Get("deep-recycler.msg.loading"), textAlignment: Alignment.Center);
            return;
        }

        if (!stateUnlocked)
        {
            BuildLocked(body);
            return;
        }

        BuildMain(body);
    }

    private static void BuildLocked(GUIFrame body)
    {
        new GUITextBlock(new RectTransform(new Vector2(0.9f, 0.45f), body.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.08f) },
            TextManager.Get("deep-recycler.unlock.prompt"), textAlignment: Alignment.Center, wrap: true);

        var buttons = new GUILayoutGroup(new RectTransform(new Vector2(0.5f, 0.1f), body.RectTransform, Anchor.Center),
            isHorizontal: true, childAnchor: Anchor.Center)
        {
            RelativeSpacing = 0.05f,
            Stretch = true
        };

        new GUIButton(new RectTransform(new Vector2(0.45f, 1f), buttons.RectTransform),
            TextManager.Get("deep-recycler.unlock.no"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { CloseWindow(); return true; }
        };

        new GUIButton(new RectTransform(new Vector2(0.45f, 1f), buttons.RectTransform),
            TextManager.Get("deep-recycler.unlock.yes"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { Send(RecyclerRequestKind.Unlock); return true; }
        };
    }

    /// <summary>同步超时：服务端未响应（插件未加载、版本不一致或被校验拒绝），提供重试与关闭。</summary>
    private static void BuildSyncFailed(GUIFrame body)
    {
        new GUITextBlock(new RectTransform(new Vector2(0.9f, 0.4f), body.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.1f) },
            TextManager.Get("deep-recycler.msg.syncfail"), textAlignment: Alignment.Center, wrap: true);

        var buttons = new GUILayoutGroup(new RectTransform(new Vector2(0.5f, 0.1f), body.RectTransform, Anchor.Center),
            isHorizontal: true, childAnchor: Anchor.Center)
        {
            RelativeSpacing = 0.05f,
            Stretch = true
        };

        new GUIButton(new RectTransform(new Vector2(0.45f, 1f), buttons.RectTransform),
            TextManager.Get("deep-recycler.sync.close"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { CloseWindow(); return true; }
        };

        new GUIButton(new RectTransform(new Vector2(0.45f, 1f), buttons.RectTransform),
            TextManager.Get("deep-recycler.sync.retry"), style: "DeviceButton")
        {
            OnClicked = (_, _) =>
            {
                syncTimer = 0f;
                syncFailed = false;
                pendingRebuild = true;
                Send(RecyclerRequestKind.RequestState);
                return true;
            }
        };
    }

    private static void BuildMain(GUIFrame body)
    {
        // 分类按钮：仿照加工台的左侧竖排图标按钮。
        var categoryBar = new GUILayoutGroup(new RectTransform(new Vector2(0.05f, 0.85f), body.RectTransform, Anchor.TopLeft)
        {
            RelativeOffset = new Vector2(0.005f, 0.02f)
        })
        {
            RelativeSpacing = 0.01f
        };

        int categoryCount = Enum.GetValues(typeof(RecyclerCategory)).Length;
        int buttonSize = Math.Min(categoryBar.Rect.Width, categoryBar.Rect.Height / categoryCount);

        foreach (RecyclerCategory cat in Enum.GetValues(typeof(RecyclerCategory)))
        {
            var tabButton = new GUIButton(new RectTransform(new Point(buttonSize), categoryBar.RectTransform), style: GetCategoryStyle(cat))
            {
                ToolTip = TextManager.Get(RecyclerShared.GetCategoryTextKey(cat)),
                Selected = category == cat
            };
            tabButton.OnClicked = (_, _) =>
            {
                category = (category == cat && cat != RecyclerCategory.All) ? RecyclerCategory.All : cat;
                pendingRebuild = true;
                return true;
            };
        }

        // 工具栏：名称/数量/价格 排序与 敌人装备/玩家装备 模式，五个等宽按钮绝对定位。
        // 不用 GUILayoutGroup：其重排会与按钮绘制矩形产生偏差，导致判定区域不是完整矩形。
        const float toolbarSlot = 0.60f / 5f;
        for (int i = 0; i < 5; i++)
        {
            RectTransform slot = new RectTransform(new Vector2(toolbarSlot - 0.004f, 0.05f), body.RectTransform, Anchor.TopLeft)
            {
                RelativeOffset = new Vector2(0.062f + i * toolbarSlot, 0.005f)
            };
            switch (i)
            {
                case 0: AddSortButton(slot, RecyclerSort.Name, "deep-recycler.sort.name"); break;
                case 1: AddSortButton(slot, RecyclerSort.Count, "deep-recycler.sort.count"); break;
                case 2: AddSortButton(slot, RecyclerSort.Price, "deep-recycler.sort.price"); break;
                case 3: AddModeButton(slot, false, "deep-recycler.mode.enemy"); break;
                default: AddModeButton(slot, true, "deep-recycler.mode.player"); break;
            }
        }

        var searchBox = new GUITextBox(new RectTransform(new Vector2(0.60f, 0.055f), body.RectTransform, Anchor.TopLeft)
        {
            RelativeOffset = new Vector2(0.062f, 0.065f)
        }, text: searchText)
        {
            ToolTip = TextManager.Get("deep-recycler.search.hint")
        };
        searchBox.OnTextChanged += (_, text) =>
        {
            searchText = text ?? string.Empty;
            // 搜索条件变化后回到列表顶部.
            if (activeList != null) { activeList.BarScroll = 0f; }
            PopulateList();
            return true;
        };

        var listBox = new GUIListBox(new RectTransform(new Vector2(0.60f, stateTruncated ? 0.732f : 0.76f), body.RectTransform, Anchor.TopLeft)
        {
            RelativeOffset = new Vector2(0.062f, stateTruncated ? 0.158f : 0.13f)
        });
        activeList = listBox;
        PopulateList();
        if (stateTruncated)
        {
            new GUITextBlock(new RectTransform(new Vector2(0.60f, 0.028f), body.RectTransform, Anchor.TopLeft)
            {
                RelativeOffset = new Vector2(0.062f, 0.128f)
            }, TextManager.Get("deep-recycler.msg.truncated"), font: GUIStyle.SmallFont,
               textColor: new Color(255, 166, 48));
        }

        var side = new GUIFrame(new RectTransform(new Vector2(0.31f, 0.85f), body.RectTransform, Anchor.TopRight)
        {
            RelativeOffset = new Vector2(-0.005f, 0.02f)
        }, style: null);

        int totalCount = 0;
        foreach (int count in counts) { totalCount += count; }

        new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.16f), side.RectTransform, Anchor.TopCenter),
            TextManager.Get(statePlayerUnlocked && playerMode ? "deep-recycler.side.title.player" : "deep-recycler.side.title"),
            font: GUIStyle.SubHeadingFont, textAlignment: Alignment.CenterLeft);
        new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.22f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.18f) },
            TextManager.GetWithVariables("deep-recycler.side.info",
                ("[kinds]", prefabIds.Length.ToString()), ("[total]", totalCount.ToString())), wrap: true);

        if (playerMode)
        {
            // 玩家名称选择：每名玩家的装备独立存放。
            new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.06f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.42f) },
                TextManager.Get("deep-recycler.player.title"), font: GUIStyle.SmallFont);

            var ownerList = new GUIListBox(new RectTransform(new Vector2(0.92f, 0.26f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.48f) });
            string[] playerNames = GetPlayerNames();
            foreach (string name in playerNames)
            {
                string ownerName = name;
                new GUIButton(new RectTransform(new Vector2(1f, 0f), ownerList.Content.RectTransform, minSize: new Point(0, (int)(26 * GUI.Scale))), ownerName)
                {
                    Selected = ownerName.Equals(selectedOwner, StringComparison.OrdinalIgnoreCase),
                    OnClicked = (_, _) =>
                    {
                        selectedOwner = ownerName;
                        pendingRebuild = true;
                        return true;
                    }
                };
            }

            new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.12f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.76f) },
                TextManager.Get("deep-recycler.side.hint.player"), font: GUIStyle.SmallFont, wrap: true);
            AddCartSection(side, 0.86f, 0.9f);
        }
        else
        {
            new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.2f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.44f) },
                TextManager.Get("deep-recycler.side.hint"), font: GUIStyle.SmallFont, wrap: true);
            AddCartSection(side, 0.68f, 0.74f);
        }

        var actions = new GUILayoutGroup(new RectTransform(new Vector2(1f, 0.08f), body.RectTransform, Anchor.BottomCenter),
            isHorizontal: true, childAnchor: Anchor.CenterLeft)
        {
            RelativeSpacing = 0.01f,
            Stretch = true
        };

        new GUIButton(new RectTransform(new Vector2(0.2f, 1f), actions.RectTransform),
            TextManager.Get("deep-recycler.btn.collect"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { Send(RecyclerRequestKind.Collect); return true; }
        };

        var sellAllButton = new GUIButton(new RectTransform(new Vector2(0.2f, 1f), actions.RectTransform),
            TextManager.Get("deep-recycler.btn.sell"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { SendSellRequest(); return true; }
        };
        // 贩卖按钮使用游戏自带的交易图标：高度按按钮高度约 55% 缩放，左侧留出边距。
        new GUIImage(new RectTransform(new Vector2(0.16f, 0.55f), sellAllButton.RectTransform, Anchor.CenterLeft) { RelativeOffset = new Vector2(0.13f, 0f) },
            "StoreTradingIcon", scaleToFit: true)
        {
            CanBeFocused = false,
            Color = iconTint,
            HoverColor = iconTint,
            SelectedColor = iconTint,
            PressedColor = iconTint,
            DisabledColor = iconTint
        };
        // 玩家装备禁止贩卖。
        if (playerMode)
        {
            sellAllButton.Enabled = false;
            sellAllButton.ToolTip = TextManager.Get("deep-recycler.msg.playernosell");
        }

        string autoText = TextManager.Get("deep-recycler.btn.auto").Value + "：" +
            TextManager.Get(stateAuto ? "deep-recycler.state.on" : "deep-recycler.state.off").Value;
        new GUIButton(new RectTransform(new Vector2(0.22f, 1f), actions.RectTransform), autoText, style: "DeviceButton")
        {
            OnClicked = (_, _) => { Send(RecyclerRequestKind.ToggleAuto, -1, stateAuto ? 0 : 1); return true; }
        };

        new GUIButton(new RectTransform(new Vector2(0.14f, 1f), actions.RectTransform),
            TextManager.Get("deep-recycler.btn.close"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { CloseWindow(); return true; }
        };
    }

    private static string GetCategoryStyle(RecyclerCategory cat) => cat switch
    {
        RecyclerCategory.All => "CategoryButton.All",
        RecyclerCategory.Weapon => "CategoryButton.Weapon",
        RecyclerCategory.Medical => "CategoryButton.Medical",
        RecyclerCategory.Material => "CategoryButton.Material",
        RecyclerCategory.Equipment => "CategoryButton.Equipment",
        _ => "CategoryButton.Misc"
    };

    private enum RecyclerSort
    {
        None,
        Name,
        Count,
        Price
    }

    private static void AddSortButton(RectTransform rect, RecyclerSort mode, string textKey)
    {
        new GUIButton(rect, TextManager.Get(textKey), style: "DeviceButton")
        {
            Selected = sortMode == mode,
            OnClicked = (_, _) =>
            {
                sortMode = sortMode == mode ? RecyclerSort.None : mode;
                pendingRebuild = true;
                return true;
            }
        };
    }

    private static void AddModeButton(RectTransform rect, bool player, string textKey)
    {
        new GUIButton(rect, TextManager.Get(textKey), style: "DeviceButton")
        {
            Selected = playerMode == player,
            OnClicked = (_, _) =>
            {
                if (player)
                {
                    // 玩家装备需要付费解锁。
                    if (!statePlayerUnlocked) { OpenUnlockPlayerConfirm(); return true; }
                    playerMode = true;
                    if (selectedOwner.Length == 0)
                    {
                        string[] names = GetPlayerNames();
                        if (names.Length > 0) { selectedOwner = names[0]; }
                    }
                }
                else
                {
                    playerMode = false;
                    selectedOwner = string.Empty;
                }
                pendingRebuild = true;
                return true;
            }
        };
    }

    private static void OpenUnlockPlayerConfirm()
    {
        if (unlockConfirm != null) { return; }
        unlockConfirm = ShowConfirm(
            TextManager.GetWithVariable("deep-recycler.player.confirm", "[price]", RecyclerShared.PlayerUnlockPrice.ToString()),
            () => Send(RecyclerRequestKind.UnlockPlayer),
            CloseUnlockConfirm);
    }

    /// <summary>购物车面板：显示已选种类/数量，提供 获得 / 送回 / 清空。</summary>
    private static void AddCartSection(GUIFrame side, float textOffset, float buttonOffset)
    {
        int kinds = 0;
        int total = 0;
        foreach (KeyValuePair<string, int> pair in cart)
        {
            kinds++;
            total += pair.Value;
        }

        cartTitleText = new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.06f), side.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, textOffset) },
            TextManager.GetWithVariables("deep-recycler.cart.title", ("[kinds]", kinds.ToString()), ("[count]", total.ToString())),
            font: GUIStyle.SmallFont, wrap: true);

        // 四个等宽按钮：全选 / 获得 / 送回 / 清空。
        string[] labels = { "deep-recycler.cart.selectall", "deep-recycler.cart.take", "deep-recycler.cart.ship", "deep-recycler.cart.clear" };
        float[] offsets = { -0.345f, -0.115f, 0.115f, 0.345f };
        for (int i = 0; i < labels.Length; i++)
        {
            int index = i;
            var cartButton = new GUIButton(new RectTransform(new Vector2(0.22f, 0.06f), side.RectTransform, Anchor.TopCenter)
            {
                RelativeOffset = new Vector2(offsets[i], buttonOffset)
            }, TextManager.Get(labels[i]), style: "DeviceButton")
            {
                // 获得/送回在购物车为空时不可用；全选与清空始终可用。
                Enabled = !((index == 1 || index == 2) && total == 0),
                OnClicked = (_, _) =>
                {
                    if (index == 0) { SelectAllVisible(); }
                    else if (index == 1) { ConfirmCart(toShip: false); }
                    else if (index == 2) { ConfirmCart(toShip: true); }
                    else
                    {
                        cart.Clear();
                        pendingRebuild = true;
                    }
                    return true;
                }
            };
            if (index == 0) { cartButton.ToolTip = TextManager.Get("deep-recycler.cart.selectall.tip"); }
            else if (index == 1) { cartTakeButton = cartButton; }
            else if (index == 2) { cartShipButton = cartButton; }
        }
    }

    /// <summary>只刷新购物车计数与按钮可用状态，不重建窗口，避免列表滚动位置回到顶部。</summary>
    private static void RefreshCart()
    {
        int kinds = 0;
        int total = 0;
        foreach (KeyValuePair<string, int> pair in cart)
        {
            kinds++;
            total += pair.Value;
        }
        if (cartTitleText != null)
        {
            cartTitleText.Text = TextManager.GetWithVariables("deep-recycler.cart.title", ("[kinds]", kinds.ToString()), ("[count]", total.ToString()));
        }
        if (cartTakeButton != null) { cartTakeButton.Enabled = total > 0; }
        if (cartShipButton != null) { cartShipButton.Enabled = total > 0; }
    }

    /// <summary>当前列表行高，与 AddRow 的最小高度一致。</summary>
    private static int RowHeight => (int)(34 * GUI.Scale);

    /// <summary>重新过滤/排序数据源，并按当前视口立即构建可见行。</summary>
    private static void PopulateList()
    {
        if (activeList == null) { return; }

        List<(int Index, ItemPrefab Prefab, int Count, int Price)> visible = GetVisibleRows();

        switch (sortMode)
        {
            case RecyclerSort.Name:
                visible.Sort((a, b) => string.Compare(a.Prefab.Name.Value, b.Prefab.Name.Value, StringComparison.CurrentCultureIgnoreCase));
                break;
            case RecyclerSort.Count:
                visible.Sort((a, b) => b.Count.CompareTo(a.Count));
                break;
            case RecyclerSort.Price:
                visible.Sort((a, b) => b.Price.CompareTo(a.Price));
                break;
        }

        visibleRows = visible;
        RebuildVisibleRows(force: true);
    }

    /// <summary>
    /// 列表虚拟化：只构建视口内的行（上下各多留 RowBuffer 行缓冲），
    /// 其余高度用上下占位元素撑起滚动条。行数上千时避免创建上千个 GUI 元素，
    /// 降低每帧 GUI 遍历与重建开销。
    /// </summary>
    private static void RebuildVisibleRows(bool force)
    {
        if (activeList == null || visibleRows == null) { return; }

        int rowCount = visibleRows.Count;
        if (rowCount == 0)
        {
            if (!force && builtRowCount == 0) { return; }
            activeList.ClearChildren();
            builtRowCount = 0;
            builtFirstRow = -1;
            builtLastRow = -1;
            new GUITextBlock(new RectTransform(new Vector2(1f, 0f), activeList.Content.RectTransform, minSize: new Point(0, (int)(30 * GUI.Scale))),
                TextManager.Get("deep-recycler.msg.listempty"), font: GUIStyle.SmallFont);
            return;
        }

        int viewport = activeList.Content.Rect.Height;
        if (viewport <= 0)
        {
            // 布局尚未计算（窗口刚创建），留到下一次 Update 重试。
            activeList.ClearChildren();
            builtRowCount = -1;
            return;
        }

        int rowHeight = RowHeight;
        int totalHeight = rowCount * rowHeight;
        float scroll = Math.Clamp(activeList.BarScroll, 0f, 1f);
        int topPixels = (int)Math.Round((totalHeight - viewport) * scroll);
        int first = Math.Max(0, topPixels / rowHeight - RowBuffer);
        int drawCount = viewport / rowHeight + RowBuffer * 2 + 2;
        int last = Math.Min(rowCount - 1, first + drawCount - 1);

        if (!force && builtRowCount == rowCount && first == builtFirstRow && last == builtLastRow) { return; }

        activeList.ClearChildren();
        builtRowCount = rowCount;
        builtFirstRow = first;
        builtLastRow = last;

        // 重建发生在 GUI 更新之后，新行要等下一帧 GUIListBox 才会被排布。
        // 这里按与 RepositionChildren 相同的公式立即手算每个子元素的偏移，
        // 保证新行在本帧绘制前就位，快速拖动滚动条时不再出现错位/空白的一帧。
        int rowOffset = -(int)Math.Round((totalHeight - viewport) * scroll);
        if (first > 0)
        {
            var topSpacer = new GUIFrame(new RectTransform(new Vector2(1f, 0f), activeList.Content.RectTransform, minSize: new Point(0, first * rowHeight)), style: null)
            {
                CanBeFocused = false
            };
            topSpacer.RectTransform.AbsoluteOffset = new Point(0, rowOffset);
            rowOffset += first * rowHeight;
        }
        for (int i = first; i <= last; i++)
        {
            (int Index, ItemPrefab Prefab, int Count, int Price) row = visibleRows[i];
            GUIButton rowButton = AddRow(activeList, row.Index, row.Prefab, row.Count, row.Price);
            rowButton.RectTransform.AbsoluteOffset = new Point(0, rowOffset);
            rowOffset += rowHeight;
        }
        int bottomRows = rowCount - 1 - last;
        if (bottomRows > 0)
        {
            var bottomSpacer = new GUIFrame(new RectTransform(new Vector2(1f, 0f), activeList.Content.RectTransform, minSize: new Point(0, bottomRows * rowHeight)), style: null)
            {
                CanBeFocused = false
            };
            bottomSpacer.RectTransform.AbsoluteOffset = new Point(0, rowOffset);
        }

        // 立即刷新滚动条尺寸，避免滑块在这一帧里仍按旧的内容高度计算而跳动。
        activeList.UpdateScrollBarSize();
    }

    /// <summary>滚动位置变化时才重建视口内的行；布局未就绪时逐帧重试。</summary>
    private static void UpdateVirtualList()
    {
        if (activeList == null || visibleRows == null) { return; }
        if (builtRowCount >= 0 && !float.IsNaN(lastScrollValue) && Math.Abs(activeList.BarScroll - lastScrollValue) < 0.0005f) { return; }
        lastScrollValue = activeList.BarScroll;
        RebuildVisibleRows(force: false);
    }

    /// <summary>
    /// 去掉原版富文本标记（‖color:xxx‖...‖end‖ 等），只保留纯文字。
    /// 金条等物品的名称本身就带颜色标记，必须先过滤再显示。
    /// </summary>
    private static string StripMarkup(string text)
    {
        if (string.IsNullOrEmpty(text) || text.IndexOf('‖') < 0) { return text ?? string.Empty; }

        List<string> kept = new List<string>();
        foreach (string part in text.Split('‖'))
        {
            if (part.Length == 0) { continue; }
            if (part.Equals("end", StringComparison.OrdinalIgnoreCase)) { continue; }
            // 标记段形如 color:gui.itemqualitycolorxxx，全部丢弃。
            if (part.Contains(':')) { continue; }
            kept.Add(part);
        }
        return string.Concat(kept).Trim();
    }

    /// <summary>
    /// 品质文字：取原版品质名称并去掉富文本标记，
    /// 列表与标题只显示纯文字（如“（优质）”“（大师质量）”）。
    /// </summary>
    private static string GetQualityText(int quality)
    {
        if (quality <= 0) { return string.Empty; }
        return StripMarkup(TextManager.GetWithVariable("itemname.quality" + quality, "[itemname]", "").Value);
    }

    private static string GetWeaponModifyText(int level)
    {
        if (level == 0) { return string.Empty; }
        return StripMarkup(TextManager.Get("WeaponModify.level." + level).Fallback("WeaponModify").Value);
    }

    /// <summary>当前界面可见的行：按模式/归属玩家/分类/搜索过滤，未排序。</summary>
    private static List<(int Index, ItemPrefab Prefab, int Count, int Price)> GetVisibleRows()
    {
        List<(int Index, ItemPrefab Prefab, int Count, int Price)> visible = new List<(int Index, ItemPrefab Prefab, int Count, int Price)>();
        for (int i = 0; i < prefabIds.Length; i++)
        {
            if (prefabIds[i] == null) { continue; }
            if (!TryGetPrefab(prefabIds[i], out ItemPrefab prefab)) { continue; }
            string owner = i < owners.Length ? owners[i] ?? string.Empty : string.Empty;
            if (playerMode)
            {
                if (owner.Length == 0) { continue; }
                if (!owner.Equals(selectedOwner, StringComparison.OrdinalIgnoreCase)) { continue; }
            }
            else if (owner.Length > 0) { continue; }
            if (category != RecyclerCategory.All && RecyclerShared.GetCategory(prefab) != category) { continue; }
            if (searchText.Length > 0 && !prefab.Name.Value.Contains(searchText, StringComparison.OrdinalIgnoreCase)) { continue; }
            int count = i < counts.Length ? counts[i] : 0;
            int price = i < prices.Length ? prices[i] : 0;
            visible.Add((i, prefab, count, price));
        }
        return visible;
    }

    /// <summary>全选：把当前界面（模式/归属/分类/搜索过滤后）的所有物品按最大数量加入购物车。</summary>
    private static void SelectAllVisible()
    {
        if (activeList == null) { return; }
        foreach ((int Index, ItemPrefab Prefab, int Count, int Price) row in GetVisibleRows())
        {
            if (row.Count <= 0) { continue; }
            cart[CartKey(row.Index)] = row.Count;
        }
        // 只重建列表行与购物车计数，保持滚动位置。
        PopulateList();
        RefreshCart();
    }

    private static GUIButton AddRow(GUIListBox listBox, int rowIndex, ItemPrefab prefab, int count, int price)
    {
        var row = new GUIButton(new RectTransform(new Vector2(1f, 0f), listBox.Content.RectTransform,
            minSize: new Point(0, RowHeight)), "", style: "GUIButtonSmallFreeScale")
        {
            OnClicked = (_, _) => { OpenTakeDialog(rowIndex); return true; }
        };

        // 已加入购物车：行背景直接铺一层亮橙色。按钮贴图本身偏暗，染色只会更暗，
        // 因此用自定义绘制覆盖整行（先于图标与文字添加，保证内容画在橙色之上）。
        if (cart.ContainsKey(CartKey(rowIndex)))
        {
            new GUICustomComponent(new RectTransform(Vector2.One, row.RectTransform),
                (spriteBatch, _) =>
                {
                    var rect = row.Rect;
                    rect.Inflate(-1, -1);
                    GUI.DrawRectangle(spriteBatch, rect, cartRowTint, isFilled: true);
                }) { CanBeFocused = false };
        }

        Sprite? icon = prefab.InventoryIcon ?? prefab.Sprite;
        icon?.EnsureLazyLoaded();
        if (icon != null)
        {
            new GUIImage(new RectTransform(new Vector2(0.06f, 0.85f), row.RectTransform, Anchor.CenterLeft) { RelativeOffset = new Vector2(0.01f, 0f) },
                icon, scaleToFit: true) { CanBeFocused = false };
        }

        new GUITextBlock(new RectTransform(new Vector2(0.45f, 1f), row.RectTransform, Anchor.CenterLeft) { RelativeOffset = new Vector2(0.08f, 0f) },
            StripMarkup(prefab.Name.Value), textAlignment: Alignment.CenterLeft, color: Color.Transparent) { CanBeFocused = false, HoverColor = Color.Transparent, SelectedColor = Color.Transparent, PressedColor = Color.Transparent };

        // 右侧信息：数量 xN、品质（大于 0 才显示）、平均耐久百分比（服务端按物品实际百分比记录）、有价格的显示单价。
        // 已加入购物车的物品在行尾显示游戏自带的购物车图标。
        string info = "x" + count;
        int quality = rowIndex >= 0 && rowIndex < qualities.Length ? qualities[rowIndex] : 0;
        if (quality > 0)
        {
            // 只显示品质文字（如“（优质）”），不显示颜色标记。
            info += "   " + GetQualityText(quality);
        }
        int weaponModifyLevel = rowIndex >= 0 && rowIndex < weaponModifyLevels.Length ? weaponModifyLevels[rowIndex] : 0;
        if (weaponModifyLevel != 0)
        {
            info += "   " + GetWeaponModifyText(weaponModifyLevel);
        }
        float condition = rowIndex >= 0 && rowIndex < conditions.Length ? conditions[rowIndex] : 0f;
        if (prefab.Health > 0f)
        {
            // 耐久而物品提示一致：游戏用 (int) 截断显示百分比，这里同样取整截断。
            int percent = (int)System.Math.Min(System.Math.Max(condition, 0f), 100f);
            info += "   " + TextManager.GetWithVariables("deep-recycler.row.condition", ("[value]", percent.ToString())).ToString();
        }
        // 玩家装备与无价格物品不显示价格（禁止贩卖）。
        if (price > 0)
        {
            info += "   " + TextManager.FormatCurrency(price).ToString();
        }

        new GUITextBlock(new RectTransform(new Vector2(0.46f, 1f), row.RectTransform, Anchor.CenterRight) { RelativeOffset = new Vector2(-0.01f, 0f) },
            info, textAlignment: Alignment.CenterRight, color: Color.Transparent) { CanBeFocused = false, HoverColor = Color.Transparent, SelectedColor = Color.Transparent, PressedColor = Color.Transparent };

        return row;
    }

    private static void OpenTakeDialog(int rowIndex)
    {
        if (window == null || rowIndex < 0 || rowIndex >= prefabIds.Length) { return; }
        if (!TryGetPrefab(prefabIds[rowIndex], out ItemPrefab prefab)) { return; }

        CloseTakeDialog();

        int count = rowIndex < counts.Length ? counts[rowIndex] : 1;
        if (count < 1) { count = 1; }
        int maxCount = count;

        var dialog = new GUIFrame(new RectTransform(new Vector2(0.44f, 0.40f), window.RectTransform, Anchor.Center), style: "GUIFrame");
        takeDialog = dialog;

        int quality = rowIndex < qualities.Length ? qualities[rowIndex] : 0;
        int weaponModifyLevel = rowIndex < weaponModifyLevels.Length ? weaponModifyLevels[rowIndex] : 0;
        string itemName = StripMarkup(prefab.Name.Value) + GetQualityText(quality) + GetWeaponModifyText(weaponModifyLevel);
        new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.11f), dialog.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.015f) },
            TextManager.GetWithVariables("deep-recycler.take.header",
                ("[item]", itemName), ("[count]", maxCount.ToString())),
            textAlignment: Alignment.Center, wrap: true);

        int unitPrice = rowIndex < prices.Length ? prices[rowIndex] : 0;

        var amountRow = new GUILayoutGroup(new RectTransform(new Vector2(0.9f, 0.12f), dialog.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.13f) },
            isHorizontal: true, childAnchor: Anchor.CenterLeft)
        {
            Stretch = true
        };

        new GUITextBlock(new RectTransform(new Vector2(0.24f, 1f), amountRow.RectTransform),
            TextManager.Get("deep-recycler.take.amount"), textAlignment: Alignment.CenterLeft);

        var numberInput = new GUINumberInput(new RectTransform(new Vector2(0.28f, 1f), amountRow.RectTransform), NumberType.Int)
        {
            MinValueInt = 1,
            MaxValueInt = maxCount
        };
        numberInput.IntValue = 1;

        var priceText = new GUITextBlock(new RectTransform(new Vector2(0.92f, 0.09f), dialog.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.26f) },
            BuildPriceText(unitPrice, 1), textAlignment: Alignment.Center, wrap: true);
        numberInput.OnValueChanged = input => priceText.Text = BuildPriceText(unitPrice, input.IntValue);

        new GUIButton(new RectTransform(new Vector2(0.24f, 1f), amountRow.RectTransform),
            TextManager.Get("deep-recycler.take.max"), style: "GUIButtonSmallFreeScale")
        {
            OnClicked = (_, _) =>
            {
                numberInput.IntValue = maxCount;
                priceText.Text = BuildPriceText(unitPrice, numberInput.IntValue);
                return true;
            }
        };

        // 按钮组紧贴价格行下方（TopCenter 定位），底部留出边距，避免“取消”贴边出界。
        var actions = new GUILayoutGroup(new RectTransform(new Vector2(0.9f, 0.48f), dialog.RectTransform, Anchor.TopCenter) { RelativeOffset = new Vector2(0f, 0.38f) },
            isHorizontal: false, childAnchor: Anchor.TopCenter)
        {
            RelativeSpacing = 0.012f,
            Stretch = true
        };

        new GUIButton(new RectTransform(new Vector2(1f, 0.22f), actions.RectTransform),
            TextManager.Get("deep-recycler.take.addcart"), style: "DeviceButton")
        {
            OnClicked = (_, _) =>
            {
                string key = CartKey(rowIndex);
                cart.TryGetValue(key, out int existing);
                int limit = rowIndex < counts.Length ? counts[rowIndex] : maxCount;
                cart[key] = Math.Min(existing + numberInput.IntValue, Math.Max(limit, 1));
                // 只重建列表行与购物车计数，不重建整个窗口，避免滚动位置被重置到顶部。
                PopulateList();
                RefreshCart();
                CloseTakeDialog();
                return true;
            }
        };

        var sellButton = new GUIButton(new RectTransform(new Vector2(1f, 0.22f), actions.RectTransform),
            TextManager.Get("deep-recycler.take.sell"), style: "DeviceButton")
        {
            OnClicked = (_, _) =>
            {
                Send(RecyclerRequestKind.SellRow, rowIndex, numberInput.IntValue);
                CloseTakeDialog();
                return true;
            }
        };
        // 贩卖按钮使用游戏自带的交易图标：高度按按钮高度约 68% 缩放，左侧留出边距。
        new GUIImage(new RectTransform(new Vector2(0.075f, 0.68f), sellButton.RectTransform, Anchor.CenterLeft) { RelativeOffset = new Vector2(0.05f, 0f) },
            "StoreTradingIcon", scaleToFit: true)
        {
            CanBeFocused = false,
            Color = iconTint,
            HoverColor = iconTint,
            SelectedColor = iconTint,
            PressedColor = iconTint,
            DisabledColor = iconTint
        };
        // 价格为 0 的物品不参与贩卖（白名单）。
        if (unitPrice <= 0)
        {
            sellButton.Enabled = false;
            sellButton.ToolTip = TextManager.Get("deep-recycler.msg.soldzero");
        }

        new GUIButton(new RectTransform(new Vector2(1f, 0.22f), actions.RectTransform),
            TextManager.Get("deep-recycler.take.cancel"), style: "DeviceButton")
        {
            OnClicked = (_, _) => { CloseTakeDialog(); return true; }
        };
    }

    private static string BuildPriceText(int unitPrice, int amount)
    {
        int total = unitPrice * amount;
        return TextManager.GetWithVariables("deep-recycler.take.price",
            ("[total]", total.ToString()), ("[count]", amount.ToString())).Value;
    }

    private static bool TryGetPrefab(string prefabId, out ItemPrefab prefab)
    {
        prefab = null!;
        if (prefabId.IsNullOrWhiteSpace()) { return false; }
        if (!ItemPrefab.Prefabs.TryGet(prefabId.ToIdentifier(), out ItemPrefab? found) || found == null) { return false; }
        prefab = found;
        return true;
    }
}

/// <summary>
/// 按 E 的调用链：Character.Update -> CampaignMode.NPCInteract -> NPCInteractProjSpecific -> ShowNPCMenuInteractionProjSpecific。
/// deep_outpost_fight 等战斗场景下回收专员的当前 AI 目标会是战斗/避险(AIObjectiveCombat 等)，
/// NPCInteract 中的 humanAi.AllowCampaignInteraction() 检查会直接 return，导致按 E 完全无反应。
/// 因此在 NPCInteract 阶段直接接管：保持原版对昏迷/敌对阵营的限制，仅跳过 AI 目标检查。
/// 快捷交互(Improved Quick Interactions)远程调用同一入口，超出本地交互距离时按远程会话打开。
/// 其他模组(如 QuickInteractions 的 PreventShopUIFromClosing)也以默认优先级前缀补丁
/// 替换 NPCInteract，需要 Priority.First 保证回收专员的接管先执行。
/// </summary>
[HarmonyPatch(typeof(CampaignMode), "NPCInteract")]
internal static class RecyclerInteractPatch
{
    [HarmonyPriority(Priority.First)]
    private static bool Prefix(Character npc)
    {
        if (npc == null || npc.Removed || !RecyclerShared.IsRecyclerNpc(npc)) { return true; }
        if (!npc.AllowCustomInteract) { return true; }
        RecyclerUI.Open(!IsRecyclerInLocalRange(npc));
        return false;
    }

    /// <summary>玩家与回收专员的距离是否仍在本地交互范围内(与服务端距离校验一致)。</summary>
    private static bool IsRecyclerInLocalRange(Character npc)
    {
        Character controlled = Character.Controlled;
        if (controlled == null) { return true; }
        return Vector2.DistanceSquared(npc.WorldPosition, controlled.WorldPosition)
            <= RecyclerShared.InteractRange * RecyclerShared.InteractRange;
    }
}

/// <summary>对话等其他途径打开商人菜单时同样替换为回收界面。</summary>
[HarmonyPatch(typeof(CampaignMode), "ShowNPCMenuInteractionProjSpecific")]
internal static class RecyclerInteractionPatch
{
    private static bool Prefix(Character npc)
    {
        if (npc == null || !RecyclerShared.IsRecyclerNpc(npc)) { return true; }
        Character controlled = Character.Controlled;
        bool remote = controlled != null && Vector2.DistanceSquared(npc.WorldPosition, controlled.WorldPosition)
            > RecyclerShared.InteractRange * RecyclerShared.InteractRange;
        RecyclerUI.Open(remote);
        return false;
    }
}
