namespace DeepDivingArmory.ReinforcementPool;

/// <summary>
/// 客户端轻量贴图预热：扫描当前关卡可达增援事件用到的 ItemPrefab，
/// 分帧调用 <see cref="Sprite.EnsureLazyLoaded"/>，避免增援现身时因磁盘 I/O 与 GPU 上传卡帧。
/// </summary>
internal static class ReinforcementPreloader
{
    private const int SpritesPerTick = 3;
    private const float InitialDelaySeconds = 1.5f;

    private static readonly Queue<Sprite> PendingSprites = new();
    private static readonly HashSet<Sprite> QueuedSprites = new();
    private static bool plannedThisRound;
    private static float delayRemaining;

    internal static void OnRoundStarted()
    {
        ClearRound();
        delayRemaining = InitialDelaySeconds;
    }

    internal static void Update(float deltaTime)
    {
        if (GameMain.GameSession is not { IsRunning: true, EventManager: { } manager }) { return; }

        if (!plannedThisRound)
        {
            delayRemaining -= deltaTime;
            if (delayRemaining > 0f) { return; }
            plannedThisRound = true;
            CollectSprites(manager);
        }

        for (int i = 0; i < SpritesPerTick && PendingSprites.Count > 0; i++)
        {
            Sprite sprite = PendingSprites.Dequeue();
            sprite.EnsureLazyLoaded();
        }
    }

    private static void CollectSprites(EventManager manager)
    {
        var plan = ReinforcementPoolPlanner.BuildPlan(manager);
        foreach (var entry in plan)
        {
            if (entry.Prefab.ItemSets == null) { continue; }
            foreach (var itemSet in entry.Prefab.ItemSets)
            {
                if (itemSet.element == null) { continue; }
                foreach (var child in itemSet.element.Descendants())
                {
                    if (!child.Name.LocalName.Equals("item", StringComparison.OrdinalIgnoreCase)) { continue; }
                    string id = string.Empty;
                    foreach (var attr in child.Attributes())
                    {
                        if (attr.Name.LocalName.Equals("identifier", StringComparison.OrdinalIgnoreCase))
                        {
                            id = attr.Value;
                            break;
                        }
                    }
                    if (id.Length == 0) { continue; }
                    if (MapEntityPrefab.FindByIdentifier(id.ToIdentifier()) is not ItemPrefab itemPrefab) { continue; }
                    EnqueueSprite(itemPrefab.Sprite);
                    EnqueueSprite(itemPrefab.InventoryIcon);
                }
            }
        }

        // 预热事件脚本直接生成的物品贴图（如 deep_white_keycard / deep_reinforce_transmitter，共用 2048x2048 SpecialItem.png 图集）。
        foreach (Identifier itemId in ReinforcementPoolPlanner.CollectEventSpawnItemIds(manager))
        {
            if (MapEntityPrefab.FindByIdentifier(itemId) is not ItemPrefab itemPrefab) { continue; }
            EnqueueSprite(itemPrefab.Sprite);
            EnqueueSprite(itemPrefab.InventoryIcon);
        }
    }

    private static void EnqueueSprite(Sprite? sprite)
    {
        if (sprite == null || sprite.Texture != null) { return; }
        if (QueuedSprites.Add(sprite))
        {
            PendingSprites.Enqueue(sprite);
        }
    }

    internal static void ClearRound()
    {
        plannedThisRound = false;
        delayRemaining = 0f;
        PendingSprites.Clear();
        QueuedSprites.Clear();
    }
}
