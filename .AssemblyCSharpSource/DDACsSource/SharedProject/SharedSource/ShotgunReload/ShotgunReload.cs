using Barotrauma.Items.Components;
#if CLIENT
using Barotrauma.Sounds;
#endif

namespace ShotgunReload;

/// <summary>
/// 极简、零分配的霰弹枪真实装填与射后动作状态机（Idle / Cycling / Hanging / Inserting / Closing）。
/// 核心设计：
///   - 零协程、零每帧堆分配、零反射、零额外网络包：闲置时 <c>IsActive = false</c> 零 CPU 开销，
///     双端由原版 <c>Update(deltaTime)</c> 确定性同步推进，彻底淘汰 <c>Condition=0</c> 与 <c>ServerSync.lua</c>；
///   - 自动识别空仓挂机上膛（<c>Hanging</c>：空仓塞入首发时开膛抛入药室再拍合枪机）与战术补弹（<c>Inserting</c>）；
///   - 支持侧面弹药带快装（<c>deep_fastreloadtag="shotgun_ammo_bag"</c>，每次塞弹推进 <c>deep_fastreloadbatch=2</c> 发）；
///   - 支持塞弹中途按左键战术打断（<c>deep_interruptible="true"</c>），立即取消剩余队列并快速归位开火；
///   - 内置射后抽拉/拨杆/枪机循环（<c>Cycling</c>）与独立缓存开膛贴图（直接驱动 <c>item.activeSprite</c> 并重算 <c>size</c>/<c>RelativeOrigin</c>），
///     替代所有 XML 延迟姿态 <c>StatusEffect</c> 与 <c>*PumbInSprite/*PumbOutSprite</c> LuaHook。
/// </summary>
internal sealed class DeepShotgunReload : ItemComponent
{
    private enum ReloadPhase : byte
    {
        Idle = 0,
        Cycling = 1,
        Hanging = 2,
        Inserting = 3,
        Closing = 4,
    }

    private static readonly HashSet<DeepShotgunReload> ActiveInstances = new();

    private ShotgunReloadRule? _rule;
    private ItemContainer? _container;
    private ReloadPhase _phase;
    private float _phaseElapsed;
    private int _pendingShells;

#if CLIENT
    private struct PoseSnapshot
    {
        internal Vector2 HoldPos;
        internal Vector2 AimPos;
        internal Vector2 Handle1;
        internal Vector2 Handle2;
        internal float HoldAngle;
        internal float AimAngle;
    }

    // 按规范路径全局去重音频缓存（DisposeGraphics 释放防 ALC 泄漏）
    private static readonly Dictionary<string, Sound?> SoundCache = new(StringComparer.OrdinalIgnoreCase);

    // 按 Prefab UintIdentifier 缓存独立只读开膛/拉栓贴图（不污染 Prefab.Sprite，DisposeGraphics 释放防泄漏）
    private static readonly Dictionary<uint, Sprite?> OpenSpriteCache = new();

    private Holdable? _holdable;
    private bool _baseCaptured;
    private bool _isBoltOpen;
    private Sprite? _activeOpenSprite;
    private PoseSnapshot _basePose;
    private PoseSnapshot _closingStartPose;
#endif

    /// <summary>处于装填期（空仓挂机/塞弹/合仓归位）时为 true；射后抽拉循环（Cycling）不阻塞开火。</summary>
    internal bool IsReloading =>
        _phase == ReloadPhase.Hanging || _phase == ReloadPhase.Inserting || _phase == ReloadPhase.Closing;

    public DeepShotgunReload(Item item, ContentXElement element) : base(item, element)
    {
        IsActive = false;
        AutoActivateOnUse = false;
        UpdateWhenBroken = true;
        _rule = ResolveRule();
    }

    public override void OnItemLoaded()
    {
        _container = item?.GetComponent<ItemContainer>();
        _rule = ResolveRule();
#if CLIENT
        _holdable = item?.GetComponent<Holdable>();
        CaptureBaseVisuals();
#endif
    }

    private ShotgunReloadRule? ResolveRule()
    {
        if (_rule is not null) { return _rule; }
        if (item?.Prefab is { } prefab && ShotgunReloadRules.TryGet(prefab.UintIdentifier, out ShotgunReloadRule rule))
        {
            _rule = rule;
        }
        return _rule;
    }

    private ItemContainer? ResolveContainer() =>
        _container ??= item?.GetComponent<ItemContainer>();

    internal void HandleItemInserted(Item? containedItem)
    {
        ShotgunReloadRule? rule = ResolveRule();
        if (rule is null || containedItem is null || item is null || item.Removed) { return; }
        if (!rule.MatchesAmmo(containedItem)) { return; }

        ItemContainer? container = ResolveContainer();
        if (container is null) { return; }
        int mainCapacity = container.MainContainerCapacity;
        if (mainCapacity <= 0) { return; }

        // 仅主弹仓槽位触发装填，忽略手电/瞄具/弹药带/芯片等子容器槽位
        int slotIndex = item.OwnInventory?.FindIndex(containedItem) ?? -1;
        if (slotIndex < 0 || slotIndex >= mainCapacity) { return; }

        int maxStack = GetMainMaxStack(container);
        int currentAmmo = GetMainAmmoCount(mainCapacity);
        if (currentAmmo <= 0) { return; }

#if CLIENT
        CaptureBaseVisuals();
#endif

        switch (_phase)
        {
            case ReloadPhase.Idle:
            case ReloadPhase.Cycling:
                if (currentAmmo == 1 && rule.HangTime > 0f)
                {
                    // 空仓塞入第 1 发：进入空仓挂机上膛（本发直接入药室，不计入后续底部塞弹队列）
                    _pendingShells = 0;
                    EnterHanging(rule);
                }
                else
                {
                    _pendingShells = 1;
                    EnterInserting(rule);
                }
                break;

            case ReloadPhase.Hanging:
                // 空仓挂机期间继续塞入的后续弹药进入底部弹仓队列
                if (_pendingShells < Math.Max(0, maxStack - 1)) { _pendingShells++; }
                break;

            case ReloadPhase.Inserting:
                if (_pendingShells < maxStack) { _pendingShells++; }
                break;

            case ReloadPhase.Closing:
                // 归位途中又塞入新弹：立即顺滑续接装填
                if (currentAmmo == 1 && rule.HangTime > 0f)
                {
                    _pendingShells = 0;
                    EnterHanging(rule);
                }
                else
                {
                    _pendingShells = 1;
                    EnterInserting(rule);
                }
                break;
        }
    }

    internal void HandleItemRemoved(Item? containedItem)
    {
        if (!IsReloading || containedItem is null) { return; }
        ShotgunReloadRule? rule = ResolveRule();
        if (rule is null || !rule.MatchesAmmo(containedItem)) { return; }

        int mainCapacity = ResolveContainer()?.MainContainerCapacity ?? 1;
        int remainingAmmo = GetMainAmmoCount(mainCapacity);
        if (remainingAmmo <= 0)
        {
            // 弹仓被完全清空：立即终止装填并归位
            _pendingShells = 0;
            EnterClosing(rule);
            return;
        }

        if (_phase == ReloadPhase.Hanging)
        {
            if (_pendingShells > 0) { _pendingShells--; }
        }
        else if (_phase == ReloadPhase.Inserting)
        {
            if (_pendingShells > 0) { _pendingShells--; }
            if (_pendingShells == 0)
            {
                EnterClosing(rule);
            }
        }
    }

    /// <summary>
    /// 供 <see cref="ShotgunReloadPatch"/> 在开火 Prefix 调用。
    /// 返回 <c>true</c> 拦截本次开火；若在 <see cref="ReloadPhase.Inserting"/> 期间且允许战术打断，
    /// 则立即取消剩余塞弹队列并进入快速归位，归位结束即可反击。
    /// </summary>
    internal bool TryBlockOrInterruptFire()
    {
        if (!IsReloading) { return false; }

        ShotgunReloadRule? rule = ResolveRule();
        if (rule is { Interruptible: true } &&
            _phase == ReloadPhase.Inserting &&
            GetMainAmmoCount(ResolveContainer()?.MainContainerCapacity ?? 1) > 0)
        {
            _pendingShells = 0;
            EnterClosing(rule);
        }
        return true;
    }

    /// <summary>成功击发后启动射后抽拉/拨杆/枪机循环表现（客户端）。</summary>
    internal void NotifyWeaponFired()
    {
#if CLIENT
        ShotgunReloadRule? rule = ResolveRule();
        if (rule is null || rule.CycleTime <= 0f || item is null || item.Removed) { return; }
        if (IsReloading) { return; }

        CaptureBaseVisuals();
        _phase = ReloadPhase.Cycling;
        _phaseElapsed = 0f;
        IsActive = true;
        ActiveInstances.Add(this);
        if (rule.CycleDelay <= 0f)
        {
            ApplyOpenSprite(rule);
        }
        else
        {
            RestoreClosedSprite();
        }
#endif
    }

    public override void Update(float deltaTime, Camera cam)
    {
        if (_phase == ReloadPhase.Idle)
        {
            IsActive = false;
            return;
        }
        if (item is null || item.Removed)
        {
            ForceReset(restoreVisual: false);
            return;
        }

        ShotgunReloadRule? rule = ResolveRule();
        if (rule is null)
        {
            ForceReset(restoreVisual: true);
            return;
        }

        _phaseElapsed += deltaTime;

#if CLIENT
        EnsureOpenSpriteActive();
#endif

        switch (_phase)
        {
            case ReloadPhase.Cycling:
                UpdateCycling(rule);
                break;
            case ReloadPhase.Hanging:
                UpdateHanging(rule);
                break;
            case ReloadPhase.Inserting:
                UpdateInserting(rule);
                break;
            case ReloadPhase.Closing:
                UpdateClosing(rule);
                break;
        }
    }

    private void UpdateCycling(ShotgunReloadRule rule)
    {
#if CLIENT
        float delay = rule.CycleDelay;
        float duration = rule.CycleTime;
        if (duration <= 0f || _phaseElapsed >= delay + duration)
        {
            FinishReload();
            return;
        }
        if (_phaseElapsed < delay) { return; }

        float t = Math.Clamp((_phaseElapsed - delay) / duration, 0f, 1f);
        float closeThreshold = rule.Style == ShotgunReloadStyle.SemiAuto ? 0.55f : 0.62f;
        if (t < closeThreshold)
        {
            if (!_isBoltOpen) { ApplyOpenSprite(rule); }
        }
        else if (_isBoltOpen)
        {
            RestoreClosedSprite();
        }

        ApplyCyclePose(rule.Style, t);
#else
        FinishReload();
#endif
    }

    private void EnterHanging(ShotgunReloadRule rule)
    {
        _phase = ReloadPhase.Hanging;
        _phaseElapsed = 0f;
        IsActive = true;
        ActiveInstances.Add(this);

#if CLIENT
        PlaySound(rule, rule.HangSound);
        ApplyOpenSprite(rule);
        ApplyHangPose(rule.Style, 0f);
#endif

        if (rule.HangTime <= 0f)
        {
            if (_pendingShells > 0) { EnterInserting(rule); }
            else { EnterClosing(rule); }
        }
    }

    private void UpdateHanging(ShotgunReloadRule rule)
    {
        float t = rule.HangTime > 0f ? Math.Clamp(_phaseElapsed / rule.HangTime, 0f, 1f) : 1f;
#if CLIENT
        // 0.68 处（约 0.85s）对应 m870Hang.ogg 枪机释放闭锁脆响，瞬时切回合膛贴图
        if (_isBoltOpen && t >= 0.68f)
        {
            RestoreClosedSprite();
        }
        ApplyHangPose(rule.Style, t);
#endif

        if (_phaseElapsed >= rule.HangTime)
        {
            float overflow = Math.Max(0f, _phaseElapsed - rule.HangTime);
#if CLIENT
            RestoreClosedSprite();
#endif
            if (_pendingShells > 0)
            {
                EnterInserting(rule, overflow);
            }
            else
            {
                EnterClosing(rule, overflow);
            }
        }
    }

    private void EnterInserting(ShotgunReloadRule rule, float initialElapsed = 0f)
    {
        _phase = ReloadPhase.Inserting;
        _phaseElapsed = initialElapsed;
        IsActive = true;
        ActiveInstances.Add(this);

#if CLIENT
        RestoreClosedSprite();
        PlaySound(rule, rule.InsertSound);
        ApplyInsertPose(rule.Style, rule.InsertTime > 0f ? Math.Clamp(_phaseElapsed / rule.InsertTime, 0f, 1f) : 1f);
#endif

        if (rule.InsertTime <= 0f)
        {
            _pendingShells = 0;
            EnterClosing(rule, initialElapsed);
        }
        else if (_phaseElapsed >= rule.InsertTime)
        {
            UpdateInserting(rule);
        }
    }

    private void UpdateInserting(ShotgunReloadRule rule)
    {
        float t = rule.InsertTime > 0f ? Math.Clamp(_phaseElapsed / rule.InsertTime, 0f, 1f) : 1f;
#if CLIENT
        ApplyInsertPose(rule.Style, t);
#endif

        while (_phaseElapsed >= rule.InsertTime)
        {
            _phaseElapsed -= rule.InsertTime;
            int consume = HasFastReloadAttachment(rule) ? rule.FastReloadBatch : 1;
            _pendingShells = Math.Max(0, _pendingShells - consume);

            if (_pendingShells > 0)
            {
#if CLIENT
                PlaySound(rule, rule.InsertSound);
                ApplyInsertPose(rule.Style, rule.InsertTime > 0f ? Math.Clamp(_phaseElapsed / rule.InsertTime, 0f, 1f) : 0f);
#endif
            }
            else
            {
                EnterClosing(rule, _phaseElapsed);
                return;
            }
        }
    }

    private void EnterClosing(ShotgunReloadRule rule, float initialElapsed = 0f)
    {
        _phase = ReloadPhase.Closing;
        _phaseElapsed = initialElapsed;

#if CLIENT
        RestoreClosedSprite();
        _closingStartPose = ReadCurrentUnflippedPose();
        if (rule.CloseTime > 0f)
        {
            ApplyClosingPose(Math.Clamp(_phaseElapsed / rule.CloseTime, 0f, 1f));
        }
#endif

        if (rule.CloseTime <= 0f || _phaseElapsed >= rule.CloseTime)
        {
            FinishReload();
        }
    }

    private void UpdateClosing(ShotgunReloadRule rule)
    {
        float t = rule.CloseTime > 0f ? Math.Clamp(_phaseElapsed / rule.CloseTime, 0f, 1f) : 1f;
#if CLIENT
        ApplyClosingPose(t);
#endif

        if (_phaseElapsed >= rule.CloseTime)
        {
            FinishReload();
        }
    }

    private void FinishReload()
    {
        _phase = ReloadPhase.Idle;
        _phaseElapsed = 0f;
        _pendingShells = 0;
        IsActive = false;
        ActiveInstances.Remove(this);

#if CLIENT
        RestoreClosedSprite();
        if (_baseCaptured) { WritePose(_basePose); }
#endif
    }

    private void ForceReset(bool restoreVisual)
    {
        _phase = ReloadPhase.Idle;
        _phaseElapsed = 0f;
        _pendingShells = 0;
        IsActive = false;
        ActiveInstances.Remove(this);

#if CLIENT
        if (restoreVisual)
        {
            RestoreClosedSprite();
            if (_baseCaptured) { WritePose(_basePose); }
        }
        else
        {
            _isBoltOpen = false;
            _activeOpenSprite = null;
        }
#endif
    }

    private int GetMainAmmoCount(int mainCapacity)
    {
        ItemInventory? inv = item?.OwnInventory;
        if (inv is null || mainCapacity <= 0) { return 0; }
        int cap = Math.Min(mainCapacity, inv.slots.Length);
        int count = 0;
        for (int i = 0; i < cap; i++)
        {
            count += inv.slots[i].Items.Count;
        }
        return count;
    }

    private static int GetMainMaxStack(ItemContainer container)
    {
        int cap = container.MainContainerCapacity;
        int maxStack = container.MaxStackSize;
        if (cap > 1) { return cap * Math.Max(1, maxStack); }
        return Math.Max(1, maxStack);
    }

    private bool HasFastReloadAttachment(ShotgunReloadRule rule)
    {
        if (rule.FastReloadBatch <= 1 || rule.FastReloadTag.IsEmpty) { return false; }
        ItemInventory? inv = item?.OwnInventory;
        if (inv is null) { return false; }
        for (int i = 0; i < inv.slots.Length; i++)
        {
            var items = inv.slots[i].Items;
            for (int j = 0; j < items.Count; j++)
            {
                Item sub = items[j];
                if (sub is not null && !sub.Removed && sub.HasIdentifierOrTag(rule.FastReloadTag))
                {
                    return true;
                }
            }
        }
        return false;
    }

    internal static void ClearRound()
    {
        if (ActiveInstances.Count == 0) { return; }
        DeepShotgunReload[] snapshot = ActiveInstances.ToArray();
        ActiveInstances.Clear();
        for (int i = 0; i < snapshot.Length; i++)
        {
            snapshot[i].ForceReset(restoreVisual: false);
        }
    }

#if CLIENT
    private void CaptureBaseVisuals()
    {
        if (!_baseCaptured)
        {
            _holdable ??= item?.GetComponent<Holdable>();
            if (_holdable is not null)
            {
                _basePose = ReadCurrentUnflippedPose();
                _baseCaptured = true;
            }
        }
    }

    private PoseSnapshot ReadCurrentUnflippedPose()
    {
        Holdable? h = _holdable ??= item?.GetComponent<Holdable>();
        if (h is null) { return _basePose; }
        Vector2 h1 = h.Handle1;
        Vector2 h2 = h.Handle2;
        if (item is { FlippedX: true })
        {
            h1.X = -h1.X;
            h2.X = -h2.X;
        }
        return new PoseSnapshot
        {
            HoldPos = h.HoldPos,
            AimPos = h.AimPos,
            Handle1 = h1,
            Handle2 = h2,
            HoldAngle = h.HoldAngle,
            AimAngle = h.AimAngle,
        };
    }

    private void WritePose(in PoseSnapshot pose)
    {
        Holdable? h = _holdable ??= item?.GetComponent<Holdable>();
        if (h is null) { return; }
        h.HoldPos = pose.HoldPos;
        h.AimPos = pose.AimPos;
        h.Handle1 = pose.Handle1;
        h.Handle2 = pose.Handle2;
        h.HoldAngle = pose.HoldAngle;
        h.AimAngle = pose.AimAngle;
    }

    private void ApplyOpenSprite(ShotgunReloadRule rule)
    {
        Sprite? openSprite = GetOrCreateOpenSprite(rule);
        if (openSprite is null || item is null)
        {
            _isBoltOpen = false;
            _activeOpenSprite = null;
            return;
        }

        _activeOpenSprite = openSprite;
        _isBoltOpen = true;
        if (item.Container is null)
        {
            item.activeSprite = openSprite;
        }
    }

    internal void EnsureOpenSpriteActive()
    {
        if (!_isBoltOpen || _activeOpenSprite is null || item is null || item.Removed || item.Container is not null)
        {
            return;
        }
        if (!ReferenceEquals(item.activeSprite, _activeOpenSprite))
        {
            item.activeSprite = _activeOpenSprite;
        }
    }

    private void RestoreClosedSprite()
    {
        bool wasOpen = _isBoltOpen;
        _isBoltOpen = false;
        _activeOpenSprite = null;
        if (wasOpen && item is { Removed: false })
        {
            item.SetActiveSprite();
        }
    }

    private Sprite? GetOrCreateOpenSprite(ShotgunReloadRule rule)
    {
        if (rule.OpenSourceRect is not { } openRect || item?.Prefab is not { } prefab)
        {
            return null;
        }

        uint prefabId = prefab.UintIdentifier;
        if (OpenSpriteCache.TryGetValue(prefabId, out Sprite? cached))
        {
            if (cached is null) { return null; }
            if (cached.Texture is { IsDisposed: false }) { return cached; }
            cached.Remove();
            OpenSpriteCache.Remove(prefabId);
        }

        Sprite? baseSprite = prefab.Sprite;
        if (baseSprite is null)
        {
            OpenSpriteCache[prefabId] = null;
            return null;
        }

        baseSprite.EnsureLazyLoaded();
        if (baseSprite.Texture is null or { IsDisposed: true })
        {
            return null;
        }

        // 构造独立只读开膛贴图，按新 SourceRect 重算 size 与 RelativeOrigin（适配 M1887/M590/Supernova 的 0.5,0.25 锚点）
        var openSprite = new Sprite(baseSprite)
        {
            SourceRect = openRect,
            Depth = baseSprite.Depth,
            RelativeSize = baseSprite.RelativeSize,
            SourceElement = baseSprite.SourceElement,
            EntityIdentifier = baseSprite.EntityIdentifier,
            FilePath = baseSprite.FilePath,
        };
        openSprite.size = new Vector2(
            openRect.Width * baseSprite.RelativeSize.X,
            openRect.Height * baseSprite.RelativeSize.Y);
        openSprite.RelativeOrigin = baseSprite.RelativeOrigin;

        OpenSpriteCache[prefabId] = openSprite;
        return openSprite;
    }

    private static float Seg(float t, float start, float end)
    {
        if (t <= start) { return 0f; }
        if (t >= end) { return 1f; }
        return (t - start) / (end - start);
    }

    private static float EaseOutQuart(float x)
    {
        float inv = 1f - Math.Clamp(x, 0f, 1f);
        float inv2 = inv * inv;
        return 1f - inv2 * inv2;
    }

    private static float EaseOutCubic(float x)
    {
        float inv = 1f - Math.Clamp(x, 0f, 1f);
        return 1f - inv * inv * inv;
    }

    private static float EaseOutBack(float x, float overshoot = 1.9f)
    {
        float u = Math.Clamp(x, 0f, 1f) - 1f;
        return 1f + (overshoot + 1f) * u * u * u + overshoot * u * u;
    }

    private static float ImpactPulse(float t, float hitTime, float duration)
    {
        float u = Seg(t, hitTime, hitTime + duration);
        if (u <= 0f || u >= 1f) { return 0f; }
        return u < 0.22f
            ? EaseOutQuart(u / 0.22f)
            : 1f - EaseOutCubic((u - 0.22f) / 0.78f);
    }

    private void ApplyCyclePose(ShotgunReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }
        PoseSnapshot p = _basePose;

        if (style == ShotgunReloadStyle.SemiAuto)
        {
            // 半自动（M4 Super 90）：干脆的枪机后坐与瞬间复进，不打断快射节奏
            float blowback = ImpactPulse(t, 0.00f, 0.75f);
            p.HoldPos += new Vector2(-8f, 3f) * blowback;
            p.AimPos += new Vector2(-10f, 2f) * blowback;
            p.HoldAngle += 9f * blowback;
            p.AimAngle += 5f * blowback;
            p.Handle2 += new Vector2(-14f, -4f) * blowback;
        }
        else if (style == ShotgunReloadStyle.Lever)
        {
            // 杠杆式（M1887）：右手猛压杠杆下摆抛壳（0.00..0.38）-> 迅捷回扣闭锁（0.50..0.88）
            float openK = EaseOutBack(Seg(t, 0.00f, 0.36f), 1.8f);
            float closeK = EaseOutBack(Seg(t, 0.50f, 0.88f), 2.0f);
            float factor = openK * (1f - closeK);
            float lockKick = ImpactPulse(t, 0.62f, 0.28f);

            p.HoldPos += new Vector2(-5f, 3f) * factor + new Vector2(4f, -3f) * lockKick;
            p.AimPos += new Vector2(-10f, -4f) * factor;
            p.HoldAngle += 36f * factor - 7f * lockKick;
            p.AimAngle += 18f * factor - 4f * lockKick;
            p.Handle1 += new Vector2(44f, -26f) * factor;
            p.Handle2 += new Vector2(-10f, 6f) * factor;
        }
        else
        {
            // 泵动式（M870 / M590 / Supernova）：副手猛力后拉护木退壳（0.00..0.36）-> 用力前推上膛闭锁（0.50..0.88）
            float pullK = EaseOutQuart(Seg(t, 0.00f, 0.36f));
            float pushK = EaseOutBack(Seg(t, 0.50f, 0.88f), 2.0f);
            float factor = pullK * (1f - pushK);
            float rackKick = ImpactPulse(t, 0.62f, 0.28f);

            p.HoldPos += new Vector2(-6f, 2f) * factor + new Vector2(5f, -3f) * rackKick;
            p.AimPos += new Vector2(-12f, -6f) * factor + new Vector2(4f, -2f) * rackKick;
            p.HoldAngle += 30f * factor - 8f * rackKick;
            p.AimAngle += 18f * factor - 4f * rackKick;
            p.Handle1 += new Vector2(10f, 5f) * factor;
            p.Handle2 += new Vector2(-64f, -12f) * factor + new Vector2(8f, 0f) * rackKick;
        }

        WritePose(p);
    }

    private void ApplyHangPose(ShotgunReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }
        PoseSnapshot p = _basePose;

        // 拍1（0.00..0.16）：急速抬枪露出抛壳窗
        // 拍2（0.18..0.34）：右手探向侧袋抓首发弹 -> （0.36..0.52）猛力塞入药室 + 入膛微震
        // 拍3（0.54..0.68）：右手回握并拍击释放钮，0.68 处枪机闭锁冲击
        // 拍4（0.70..0.92）：利落转入胸前补弹位（若有后续队列）或直接回正战斗位
        float tiltUp = EaseOutBack(Seg(t, 0.00f, 0.16f), 1.8f);
        float grab = EaseOutQuart(Seg(t, 0.18f, 0.34f));
        float dropIn = EaseOutQuart(Seg(t, 0.36f, 0.52f));
        float handBack = EaseOutQuart(Seg(t, 0.54f, 0.68f));
        float levelOut = EaseOutQuart(Seg(t, 0.70f, 0.90f));
        float dropKick = ImpactPulse(t, 0.48f, 0.20f);
        float boltSlam = ImpactPulse(t, 0.68f, 0.24f);

        Vector2 h1Pouch = new Vector2(12f, -28f);
        Vector2 h1Port = new Vector2(84f, 24f);
        Vector2 h1Offset;
        if (t < 0.36f)
        {
            h1Offset = Vector2.Lerp(Vector2.Zero, h1Pouch, grab);
        }
        else if (t < 0.54f)
        {
            h1Offset = Vector2.Lerp(h1Pouch, h1Port, dropIn);
        }
        else
        {
            h1Offset = Vector2.Lerp(h1Port, Vector2.Zero, handBack);
        }

        bool hasMore = _pendingShells > 0;
        Vector2 endHold = hasMore ? new Vector2(-10f, 8f) : Vector2.Zero;
        Vector2 endAim = hasMore ? new Vector2(-18f, -8f) : Vector2.Zero;
        float endHoldAngle = hasMore ? 12f : 0f;
        float endAimAngle = hasMore ? -10f : 0f;

        Vector2 openHold = new Vector2(-4f, 2f) * tiltUp;
        Vector2 openAim = new Vector2(-18f, -8f) * tiltUp;
        float openHoldAngle = 64f * tiltUp;
        float openAimAngle = 28f * tiltUp;

        p.HoldPos += Vector2.Lerp(openHold, endHold, levelOut) + new Vector2(4f, 5f) * dropKick + new Vector2(6f, -5f) * boltSlam;
        p.AimPos += Vector2.Lerp(openAim, endAim, levelOut) + new Vector2(5f, -3f) * boltSlam;
        p.HoldAngle += MathHelper.Lerp(openHoldAngle, endHoldAngle, levelOut) - 6f * dropKick - 11f * boltSlam;
        p.AimAngle += MathHelper.Lerp(openAimAngle, endAimAngle, levelOut) - 5f * boltSlam;
        p.Handle1 += h1Offset;
        p.Handle2 += Vector2.Lerp(new Vector2(-24f, -10f) * tiltUp, Vector2.Zero, levelOut);

        WritePose(p);
    }

    private void ApplyInsertPose(ShotgunReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }
        PoseSnapshot p = _basePose;

        // 快速有力的循环塞弹：0.00..0.30 迅速下探腰包/弹药带抓弹 -> 0.34..0.64 猛推入装弹口 + 枪身受撞微震 -> 0.74..0.96 干脆回弹准备下一发
        float grab = EaseOutQuart(Seg(t, 0.00f, 0.30f));
        float ram = EaseOutQuart(Seg(t, 0.34f, 0.64f));
        float retract = EaseOutCubic(Seg(t, 0.74f, 0.96f));
        float seatKick = ImpactPulse(t, 0.56f, 0.32f);

        Vector2 readyHand;
        Vector2 pouchHand;
        Vector2 gateHand;
        if (style == ShotgunReloadStyle.Lever)
        {
            // M1887 顶部装弹口：副手快速拉向机匣上方推入
            readyHand = new Vector2(-24f, -14f);
            pouchHand = new Vector2(-64f, -56f);
            gateHand = new Vector2(-120f, 6f);
        }
        else
        {
            // 底部管状弹仓装弹口（M870 / M590 / M4 Super 90 / Supernova）
            readyHand = new Vector2(-12f, -8f);
            pouchHand = new Vector2(-46f, -54f);
            gateHand = new Vector2(-64f, -6f);
        }

        Vector2 handOffset;
        if (t < 0.34f)
        {
            handOffset = Vector2.Lerp(readyHand, pouchHand, grab);
        }
        else if (t < 0.74f)
        {
            handOffset = Vector2.Lerp(pouchHand, gateHand, ram);
        }
        else
        {
            handOffset = Vector2.Lerp(gateHand, readyHand, retract);
        }

        p.HoldPos += new Vector2(-10f, 8f) + new Vector2(4f, 6f) * seatKick;
        p.AimPos += new Vector2(-18f, -8f) + new Vector2(5f, 4f) * seatKick;
        p.HoldAngle += 12f - 7f * seatKick;
        p.AimAngle += -10f - 4f * seatKick;
        p.Handle2 += handOffset;

        WritePose(p);
    }

    private void ApplyClosingPose(float t)
    {
        if (!_baseCaptured) { return; }

        // 急速甩回战斗持枪位（带轻微回正过冲）
        float snap = EaseOutBack(Seg(t, 0.00f, 0.70f), 1.9f);
        var p = new PoseSnapshot
        {
            HoldPos = Vector2.Lerp(_closingStartPose.HoldPos, _basePose.HoldPos, snap),
            AimPos = Vector2.Lerp(_closingStartPose.AimPos, _basePose.AimPos, snap),
            Handle1 = Vector2.Lerp(_closingStartPose.Handle1, _basePose.Handle1, snap),
            Handle2 = Vector2.Lerp(_closingStartPose.Handle2, _basePose.Handle2, snap),
            HoldAngle = MathHelper.Lerp(_closingStartPose.HoldAngle, _basePose.HoldAngle, snap),
            AimAngle = MathHelper.Lerp(_closingStartPose.AimAngle, _basePose.AimAngle, snap),
        };
        WritePose(p);
    }

    private void PlaySound(ShotgunReloadRule rule, string? path)
    {
        if (string.IsNullOrEmpty(path) || item is null) { return; }
        Sound? sound = GetOrLoadSound(path);
        if (sound is { Disposed: false, Loading: false })
        {
            SoundPlayer.PlaySound(
                sound, item.WorldPosition,
                volume: rule.Volume, range: rule.Range, freqMult: rule.FrequencyMultiplier);
        }
    }

    internal static void PreloadSounds()
    {
        foreach (ShotgunReloadRule rule in ShotgunReloadRules.AllRules)
        {
            if (!string.IsNullOrEmpty(rule.HangSound)) { _ = GetOrLoadSound(rule.HangSound); }
            if (!string.IsNullOrEmpty(rule.InsertSound)) { _ = GetOrLoadSound(rule.InsertSound); }
        }
    }

    private static Sound? GetOrLoadSound(string path)
    {
        if (SoundCache.TryGetValue(path, out Sound? existing) && existing is not { Disposed: true })
        {
            return existing;
        }
        Sound? loaded = GameMain.SoundManager is not null && File.Exists(path)
            ? GameMain.SoundManager.LoadSound(path)
            : null;
        SoundCache[path] = loaded;
        return loaded;
    }

    internal static void DisposeGraphics()
    {
        foreach (Sound? snd in SoundCache.Values)
        {
            if (snd is { Disposed: false }) { snd.Dispose(); }
        }
        SoundCache.Clear();

        foreach (Sprite? spr in OpenSpriteCache.Values)
        {
            spr?.Remove();
        }
        OpenSpriteCache.Clear();
    }
#endif
}
