namespace ClaymoreAutoArm;

/// <summary>
/// Authority-side proximity auto-arm/detonation for claymores and similar placed mines declared via
/// <c>deep_autoarmmode</c> in item XML.
///
/// Key optimizations over the retired Lua script:
///   - tracks mine instances incrementally via Item constructor / Item.Remove (plus a one-shot scan
///     on round start);
///   - short-circuits before touching Character.CharacterList whenever no tracked mine is actually
///     placed outside an inventory (ParentInventory == null);
///   - computes a broad-phase bounding box and required team mask across all placed mines first,
///     skipping far-away characters and non-matching teams before ever iterating character limbs;
///   - zero per-tick heap allocations via reused value-type scratch buffers, cleared on round end
///     and plugin unload to prevent ALC leaks.
/// </summary>
internal static class ClaymoreAutoArmPatch
{
    private const string LogPrefix = "[ClaymoreAutoArm] ";

    /// <summary>Broad-phase padding (world px) around all placed mines to safely include full limb reach.</summary>
    private const float BroadPhasePadding = 320f;

    private const float ConditionEpsilon = 0.01f;

    private static readonly object TrackedMinesLock = new();
    private static readonly HashSet<Item> TrackedMines = new();
    private static readonly List<Item> SnapshotMines = new();
    private static readonly List<Item> StaleMines = new();
    private static readonly List<PlacedMine> ActiveMines = new();
    private static readonly List<ThreatBounds> Threats = new();

    private static double _nextScanTime;

    private static bool IsAuthoritative =>
#if SERVER
        true;
#else
        !GameMain.IsMultiplayer;
#endif

    private readonly struct PlacedMine
    {
        internal readonly Item Item;
        internal readonly AutoArmRule Rule;
        internal readonly float X;
        internal readonly float Y;

        internal PlacedMine(Item item, AutoArmRule rule, float x, float y)
        {
            Item = item;
            Rule = rule;
            X = x;
            Y = y;
        }
    }

    private readonly struct ThreatBounds
    {
        internal readonly float X;
        internal readonly float Y;
        internal readonly float HalfW;
        internal readonly float HalfH;
        internal readonly bool IsTeam1;

        internal ThreatBounds(float x, float y, float halfW, float halfH, bool isTeam1)
        {
            X = x;
            Y = y;
            HalfW = halfW;
            HalfH = halfH;
            IsTeam1 = isTeam1;
        }
    }

    internal static void Install(Harmony harmony)
    {
        ConstructorInfo? itemCtor = AccessTools.DeclaredConstructor(typeof(Item),
            [typeof(Rectangle), typeof(ItemPrefab), typeof(Submarine), typeof(bool), typeof(ushort)]);
        MethodInfo? itemRemove = AccessTools.DeclaredMethod(typeof(Item), nameof(Item.Remove), Type.EmptyTypes);

        if (itemCtor is null || itemRemove is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Item constructor or Remove not found; auto-arming is disabled.");
            return;
        }

        harmony.Patch(itemCtor, postfix: new HarmonyMethod(typeof(ClaymoreAutoArmPatch), nameof(OnItemCreated)));
        harmony.Patch(itemRemove, postfix: new HarmonyMethod(typeof(ClaymoreAutoArmPatch), nameof(OnItemRemoved)));

        DebugConsole.NewMessage(LogPrefix + "proximity auto-arm is driven by item XML deep_autoarmmode attributes.");
    }

    internal static void OnRoundStarted()
    {
        ClearRuntime();
        if (!IsAuthoritative || !ClaymoreAutoArmRules.HasAny) { return; }

        lock (TrackedMinesLock)
        {
            foreach (Item item in Item.ItemList)
            {
                if (item is null || item.Removed) { continue; }
                if (ClaymoreAutoArmRules.TryGet(item.Prefab.UintIdentifier, out _))
                {
                    TrackedMines.Add(item);
                }
            }
        }
    }

    internal static void Update(float deltaTime)
    {
        if (!IsAuthoritative || !ClaymoreAutoArmRules.HasAny) { return; }
        if (GameMain.GameSession is not { IsRunning: true }) { return; }
        lock (TrackedMinesLock)
        {
            if (TrackedMines.Count == 0) { return; }
        }

        double now = Timing.TotalTime;
        if (now < _nextScanTime) { return; }
        _nextScanTime = now + ClaymoreAutoArmRules.MinScanInterval;

        Scan();
    }

    internal static void Clear()
    {
        ClearRuntime();
    }

    private static void ClearRuntime()
    {
        lock (TrackedMinesLock)
        {
            TrackedMines.Clear();
        }
        SnapshotMines.Clear();
        StaleMines.Clear();
        ActiveMines.Clear();
        Threats.Clear();
        _nextScanTime = 0.0;
    }

    private static void OnItemCreated(Item __instance)
    {
        if (!IsAuthoritative || !ClaymoreAutoArmRules.HasAny || __instance is null || __instance.Removed) { return; }
        if (!ClaymoreAutoArmRules.TryGet(__instance.Prefab.UintIdentifier, out _)) { return; }
        lock (TrackedMinesLock)
        {
            TrackedMines.Add(__instance);
        }
    }

    private static void OnItemRemoved(Item __instance)
    {
        if (__instance is null) { return; }
        lock (TrackedMinesLock)
        {
            if (TrackedMines.Count == 0) { return; }
            TrackedMines.Remove(__instance);
        }
    }

    private static void Scan()
    {
        try
        {
            SnapshotMines.Clear();
            ActiveMines.Clear();
            StaleMines.Clear();
            Threats.Clear();

            lock (TrackedMinesLock)
            {
                if (TrackedMines.Count == 0) { return; }
                foreach (Item item in TrackedMines)
                {
                    SnapshotMines.Add(item);
                }
            }

            bool needTeam1 = false;
            bool needNonTeam1 = false;
            float broadMinX = float.PositiveInfinity;
            float broadMaxX = float.NegativeInfinity;
            float broadMinY = float.PositiveInfinity;
            float broadMaxY = float.NegativeInfinity;

            for (int i = 0; i < SnapshotMines.Count; i++)
            {
                Item item = SnapshotMines[i];
                if (item.Removed)
                {
                    StaleMines.Add(item);
                    continue;
                }
                // Only placed (OnNotContained) mines that have not already reached target condition
                // participate; mines inside inventories/crates skip all character scans.
                if (item.ParentInventory is not null) { continue; }
                if (!ClaymoreAutoArmRules.TryGet(item.Prefab.UintIdentifier, out AutoArmRule rule)) { continue; }
                if (MathF.Abs(item.Condition - rule.TargetCondition) <= ConditionEpsilon) { continue; }

                Vector2 pos = item.WorldPosition;
                ActiveMines.Add(new PlacedMine(item, rule, pos.X, pos.Y));

                if (rule.Mode is AutoArmMode.Team1 or AutoArmMode.Any) { needTeam1 = true; }
                if (rule.Mode is AutoArmMode.NonTeam1 or AutoArmMode.Any) { needNonTeam1 = true; }

                float padX = rule.HalfWidth + BroadPhasePadding;
                float padY = rule.HalfHeight + BroadPhasePadding;
                if (pos.X - padX < broadMinX) { broadMinX = pos.X - padX; }
                if (pos.X + padX > broadMaxX) { broadMaxX = pos.X + padX; }
                if (pos.Y - padY < broadMinY) { broadMinY = pos.Y - padY; }
                if (pos.Y + padY > broadMaxY) { broadMaxY = pos.Y + padY; }
            }

            if (StaleMines.Count > 0)
            {
                lock (TrackedMinesLock)
                {
                    for (int i = 0; i < StaleMines.Count; i++)
                    {
                        TrackedMines.Remove(StaleMines[i]);
                    }
                }
            }

            if (ActiveMines.Count == 0) { return; }

            // Build limb AABB snapshot only for alive, non-incapacitated characters matching needed
            // teams and inside the broad-phase bounding box of placed mines.
            foreach (Character character in Character.CharacterList)
            {
                if (character.Removed || character.IsDead || character.IsIncapacitated) { continue; }
                bool isTeam1 = character.TeamID == CharacterTeamType.Team1;
                if (isTeam1 ? !needTeam1 : !needNonTeam1) { continue; }

                Vector2 charPos = character.WorldPosition;
                if (charPos.X < broadMinX || charPos.X > broadMaxX ||
                    charPos.Y < broadMinY || charPos.Y > broadMaxY)
                {
                    continue;
                }

                float minX = float.PositiveInfinity;
                float maxX = float.NegativeInfinity;
                float minY = float.PositiveInfinity;
                float maxY = float.NegativeInfinity;
                bool hasLimb = false;

                Limb[]? limbs = character.AnimController?.Limbs;
                if (limbs is not null)
                {
                    for (int l = 0; l < limbs.Length; l++)
                    {
                        Limb limb = limbs[l];
                        if (limb is null || limb.IsSevered) { continue; }
                        Vector2 lp = limb.WorldPosition;
                        if (lp.X < minX) { minX = lp.X; }
                        if (lp.X > maxX) { maxX = lp.X; }
                        if (lp.Y < minY) { minY = lp.Y; }
                        if (lp.Y > maxY) { maxY = lp.Y; }
                        hasLimb = true;
                    }
                }

                if (hasLimb)
                {
                    Threats.Add(new ThreatBounds(
                        (minX + maxX) * 0.5f,
                        (minY + maxY) * 0.5f,
                        (maxX - minX) * 0.5f,
                        (maxY - minY) * 0.5f,
                        isTeam1));
                }
                else
                {
                    Threats.Add(new ThreatBounds(charPos.X, charPos.Y, 0f, 0f, isTeam1));
                }
            }

            if (Threats.Count == 0) { return; }

            for (int m = 0; m < ActiveMines.Count; m++)
            {
                PlacedMine mine = ActiveMines[m];
                AutoArmMode mode = mine.Rule.Mode;
                float halfW = mine.Rule.HalfWidth;
                float halfH = mine.Rule.HalfHeight;

                for (int t = 0; t < Threats.Count; t++)
                {
                    ThreatBounds threat = Threats[t];
                    bool teamMatches = mode switch
                    {
                        AutoArmMode.Any => true,
                        AutoArmMode.Team1 => threat.IsTeam1,
                        AutoArmMode.NonTeam1 => !threat.IsTeam1,
                        _ => false,
                    };
                    if (!teamMatches) { continue; }

                    float dx = mine.X - threat.X;
                    float reachW = halfW + threat.HalfW;
                    if (dx > reachW || dx < -reachW) { continue; }

                    float dy = mine.Y - threat.Y;
                    float reachH = halfH + threat.HalfH;
                    if (dy > reachH || dy < -reachH) { continue; }

                    ArmItem(mine.Item, mine.Rule.TargetCondition);
                    break;
                }
            }
        }
        finally
        {
            SnapshotMines.Clear();
            ActiveMines.Clear();
            StaleMines.Clear();
            Threats.Clear();
        }
    }

    private static void ArmItem(Item item, float targetCondition)
    {
        if (item.Removed || item.ParentInventory is not null) { return; }
        if (MathF.Abs(item.Condition - targetCondition) <= ConditionEpsilon) { return; }
        item.Condition = targetCondition;
    }
}
