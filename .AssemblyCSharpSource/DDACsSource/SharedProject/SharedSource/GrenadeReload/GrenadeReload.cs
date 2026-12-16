using Barotrauma.Items.Components;
#if CLIENT
using Barotrauma.Sounds;
#endif

namespace GrenadeReload;

/// <summary>
/// 极简、零分配的榴弹发射器真实装填状态机（Idle -> Opening -> Inserting -> Closing -> Idle）。
/// 核心设计：
///   - 零协程、零每帧堆分配、零反射：空闲时 <c>IsActive = false</c> 零 CPU 开销，装填期由原版 <c>Update(deltaTime)</c> 确定性推进；
///   - 彻底废弃 <c>Condition = 0</c> Hack：由 <see cref="GrenadeReloadPatch"/> 在 <c>RangedWeapon.Use</c>/<c>SwitchableRangedWeapon.Use</c>
///     拦截装填期开火，不污染物品耐久、不误触 <c>OnBroken</c>、双端确定性同步且零额外网络包；
///   - 自动快照武器本体的 <c>Holdable</c> 基线（含 <c>FlippedX</c> 正确处理），并为每个 Prefab 缓存独立开仓 <c>Sprite</c>
///     直接驱动 <c>item.activeSprite</c>（含尺寸与 <c>RelativeOrigin</c> 重算，避免共享 Prefab 污染与 SpritePatch 未激活问题）；
///   - 采用高速爆发曲线（EaseOutQuart / EaseOutBack / 机械撞击脉冲）驱动 <c>revolver</c> 与 <c>breakaction</c> 程序化动作，
///     节奏干脆有力、装完 100% 精准归位；
///   - 追踪真实已发射空壳计数（<c>_spentShells</c>），开仓时仅按实射数量抛壳/冒烟/播壳落音；
///   - 支持多发转轮中途按左键战术打断（<c>deep_interruptible="true"</c>），立即取消剩余队列并关仓反击。
/// </summary>
internal sealed class DeepGrenadeReload : ItemComponent
{
    private enum ReloadPhase : byte
    {
        Idle = 0,
        Opening = 1,
        Inserting = 2,
        Closing = 3,
    }

    private static readonly HashSet<DeepGrenadeReload> ActiveInstances = new();

    private GrenadeReloadRule? _rule;
    private ItemContainer? _container;
    private ReloadPhase _phase;
    private float _phaseElapsed;
    private int _pendingShells;
    private int _spentShells;
    private bool _ejectedThisOpen;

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

    // 按规范路径全局去重音频缓存（多把武器共享同一音效只加载一份 OpenAL 缓冲，DisposeGraphics 释放防 ALC 泄漏）
    private static readonly Dictionary<string, Sound?> SoundCache = new(StringComparer.OrdinalIgnoreCase);

    // 按 Prefab UintIdentifier 缓存独立开仓贴图（所有实例共享只读开仓 Sprite，不污染 Prefab.Sprite，DisposeGraphics 释放防泄漏）
    private static readonly Dictionary<uint, Sprite?> OpenSpriteCache = new();

    private Holdable? _holdable;
    private bool _baseCaptured;
    private bool _isChamberOpen;
    private Sprite? _activeOpenSprite;
    private PoseSnapshot _basePose;
    private PoseSnapshot _closingStartPose;
#endif

    internal bool IsReloading => _phase != ReloadPhase.Idle;

    public DeepGrenadeReload(Item item, ContentXElement element) : base(item, element)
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

    private GrenadeReloadRule? ResolveRule()
    {
        if (_rule is not null) { return _rule; }
        if (item?.Prefab is { } prefab && GrenadeReloadRules.TryGet(prefab.UintIdentifier, out GrenadeReloadRule rule))
        {
            _rule = rule;
        }
        return _rule;
    }

    private ItemContainer? ResolveContainer() =>
        _container ??= item?.GetComponent<ItemContainer>();

    internal void HandleItemInserted(Item? containedItem)
    {
        GrenadeReloadRule? rule = ResolveRule();
        if (rule is null || containedItem is null || item is null || item.Removed) { return; }
        if (!rule.MatchesAmmo(containedItem)) { return; }

        ItemContainer? container = ResolveContainer();
        if (container is null) { return; }
        int capacity = container.MainContainerCapacity;
        if (capacity <= 0) { return; }

        // 仅主弹仓槽位触发装填，忽略瞄具/手电/芯片等子容器槽位
        int slotIndex = item.OwnInventory?.FindIndex(containedItem) ?? -1;
        if (slotIndex < 0 || slotIndex >= capacity) { return; }

#if CLIENT
        CaptureBaseVisuals();
#endif

        switch (_phase)
        {
            case ReloadPhase.Idle:
                _pendingShells = 1;
                EnterOpening(rule);
                break;

            case ReloadPhase.Opening:
            case ReloadPhase.Inserting:
                if (_pendingShells < capacity) { _pendingShells++; }
                break;

            case ReloadPhase.Closing:
                // 关仓过程中又塞入新弹：立即顺滑重新进入开仓/塞弹流程
                _pendingShells = 1;
                EnterOpening(rule);
                break;
        }
    }

    internal void HandleItemRemoved(Item? containedItem)
    {
        if (_phase == ReloadPhase.Idle || containedItem is null) { return; }
        GrenadeReloadRule? rule = ResolveRule();
        if (rule is null || !rule.MatchesAmmo(containedItem)) { return; }

        if (_phase == ReloadPhase.Opening || _phase == ReloadPhase.Inserting)
        {
            if (_pendingShells > 0) { _pendingShells--; }
            if (_pendingShells == 0)
            {
                EnterClosing(rule);
            }
        }
    }

    /// <summary>
    /// 供 <see cref="GrenadeReloadPatch"/> 在开火 Prefix 调用。
    /// 返回 <c>true</c> 表示当前正在装填应拦截本次开火；若允许战术打断且弹仓内已有弹，则提前转入关仓阶段。
    /// </summary>
    internal bool TryBlockOrInterruptFire()
    {
        if (_phase == ReloadPhase.Idle) { return false; }

        GrenadeReloadRule? rule = ResolveRule();
        if (rule is { Interruptible: true } &&
            _phase == ReloadPhase.Inserting &&
            HasAnyMainAmmo())
        {
            _pendingShells = 0;
            EnterClosing(rule);
        }
        return true;
    }

    /// <summary>开火成功后累计 1 发待退空壳（下次开仓时真实抛壳）。</summary>
    internal void NotifyWeaponFired()
    {
        int capacity = ResolveContainer()?.MainContainerCapacity ?? 1;
        if (capacity < 1) { capacity = 1; }
        if (_spentShells < capacity) { _spentShells++; }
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

        GrenadeReloadRule? rule = ResolveRule();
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
            case ReloadPhase.Opening:
                UpdateOpening(rule);
                break;
            case ReloadPhase.Inserting:
                UpdateInserting(rule);
                break;
            case ReloadPhase.Closing:
                UpdateClosing(rule);
                break;
        }
    }

    private void EnterOpening(GrenadeReloadRule rule)
    {
        _phase = ReloadPhase.Opening;
        _phaseElapsed = 0f;
        _ejectedThisOpen = false;
        IsActive = true;
        ActiveInstances.Add(this);

#if CLIENT
        PlaySound(rule, rule.OpenSound);
        ApplyOpenSprite(rule);
        ApplyOpeningPose(rule.Style, 0f);
#endif

        if (rule.OpenTime <= 0f)
        {
            TryEjectSpentShells(rule);
            if (_pendingShells > 0) { EnterInserting(rule); }
            else { EnterClosing(rule); }
        }
    }

    private void UpdateOpening(GrenadeReloadRule rule)
    {
        if (!_ejectedThisOpen && _phaseElapsed >= rule.EjectDelay)
        {
            TryEjectSpentShells(rule);
        }

        float t = rule.OpenTime > 0f ? Math.Clamp(_phaseElapsed / rule.OpenTime, 0f, 1f) : 1f;
#if CLIENT
        ApplyOpeningPose(rule.Style, t);
#endif

        if (_phaseElapsed >= rule.OpenTime)
        {
            float overflow = Math.Max(0f, _phaseElapsed - rule.OpenTime);
            if (!_ejectedThisOpen) { TryEjectSpentShells(rule); }
            if (_pendingShells > 0) { EnterInserting(rule, overflow); }
            else { EnterClosing(rule, overflow); }
        }
    }

    private void EnterInserting(GrenadeReloadRule rule, float initialElapsed = 0f)
    {
        _phase = ReloadPhase.Inserting;
        _phaseElapsed = initialElapsed;

#if CLIENT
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

    private void UpdateInserting(GrenadeReloadRule rule)
    {
        float t = rule.InsertTime > 0f ? Math.Clamp(_phaseElapsed / rule.InsertTime, 0f, 1f) : 1f;
#if CLIENT
        ApplyInsertPose(rule.Style, t);
#endif

        while (_phaseElapsed >= rule.InsertTime)
        {
            _phaseElapsed -= rule.InsertTime;
            if (_pendingShells > 0) { _pendingShells--; }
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

    private void EnterClosing(GrenadeReloadRule rule, float initialElapsed = 0f)
    {
        _phase = ReloadPhase.Closing;
        _phaseElapsed = initialElapsed;

#if CLIENT
        _closingStartPose = ReadCurrentUnflippedPose();
        PlaySound(rule, rule.CloseSound);
        if (rule.CloseTime > 0f)
        {
            float initialT = Math.Clamp(_phaseElapsed / rule.CloseTime, 0f, 1f);
            if (initialT >= 0.2f) { RestoreClosedSprite(); }
            ApplyClosingPose(rule.Style, initialT);
        }
#endif

        if (rule.CloseTime <= 0f || _phaseElapsed >= rule.CloseTime)
        {
            FinishReload();
        }
    }

    private void UpdateClosing(GrenadeReloadRule rule)
    {
        float t = rule.CloseTime > 0f ? Math.Clamp(_phaseElapsed / rule.CloseTime, 0f, 1f) : 1f;
#if CLIENT
        if (_isChamberOpen && t >= 0.2f)
        {
            RestoreClosedSprite();
        }
        ApplyClosingPose(rule.Style, t);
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
        _ejectedThisOpen = false;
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
        _ejectedThisOpen = false;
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
            _isChamberOpen = false;
            _activeOpenSprite = null;
        }
#endif
    }

    private void TryEjectSpentShells(GrenadeReloadRule rule)
    {
        _ejectedThisOpen = true;
        int ejectCount = _spentShells;
        _spentShells = 0;
        if (ejectCount <= 0) { return; }

#if CLIENT
        SpawnEjectEffects(rule, ejectCount);
#endif
    }

    private bool HasAnyMainAmmo()
    {
        ItemInventory? inv = item?.OwnInventory;
        ItemContainer? container = ResolveContainer();
        if (inv is null || container is null) { return false; }
        int cap = Math.Min(container.MainContainerCapacity, inv.Capacity);
        for (int i = 0; i < cap; i++)
        {
            if (inv.GetItemAt(i) is not null) { return true; }
        }
        return false;
    }

    internal static void ClearRound()
    {
        if (ActiveInstances.Count == 0) { return; }
        DeepGrenadeReload[] snapshot = ActiveInstances.ToArray();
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

    private void ApplyOpenSprite(GrenadeReloadRule rule)
    {
        Sprite? openSprite = GetOrCreateOpenSprite(rule);
        if (openSprite is null || item is null)
        {
            _isChamberOpen = false;
            _activeOpenSprite = null;
            return;
        }

        _activeOpenSprite = openSprite;
        _isChamberOpen = true;
        if (item.Container is null)
        {
            item.activeSprite = openSprite;
        }
    }

    /// <summary>
    /// 在开仓期间保持 <c>item.activeSprite</c> 指向开仓贴图，防止原版 <c>Item.SetActiveSprite</c>
    /// 或外部贴图补丁在装填中途将其覆盖回合仓贴图。
    /// </summary>
    internal void EnsureOpenSpriteActive()
    {
        if (!_isChamberOpen || _activeOpenSprite is null || item is null || item.Removed || item.Container is not null)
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
        bool wasOpen = _isChamberOpen;
        _isChamberOpen = false;
        _activeOpenSprite = null;
        if (wasOpen && item is { Removed: false })
        {
            // 调用原版 SetActiveSprite 自动恢复为 SpritePatch 独立贴图 / Prefab 贴图 / ContainedSprite
            item.SetActiveSprite();
        }
    }

    private Sprite? GetOrCreateOpenSprite(GrenadeReloadRule rule)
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

        // 构造独立只读开仓 Sprite，按新 SourceRect 重算 size 与 RelativeOrigin（避免 M79/GL40 尺寸不同导致拉伸或偏移）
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

    /// <summary>归一化区间 [start, end] -> [0, 1]。</summary>
    private static float Seg(float t, float start, float end)
    {
        if (t <= start) { return 0f; }
        if (t >= end) { return 1f; }
        return (t - start) / (end - start);
    }

    /// <summary>高速爆发急停曲线：起步干脆、末段利落锁止，消除漂浮平移感。</summary>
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

    /// <summary>带轻微机械过冲回弹的快速甩动曲线（适用于甩开弹巢、扣合枪管等有力动作）。</summary>
    private static float EaseOutBack(float x, float overshoot = 1.9f)
    {
        float u = Math.Clamp(x, 0f, 1f) - 1f;
        return 1f + (overshoot + 1f) * u * u * u + overshoot * u * u;
    }

    /// <summary>机械撞击/顿挫脉冲：快速顶出峰值后干脆回稳，赋予上弹入膛与闭锁打击感。</summary>
    private static float ImpactPulse(float t, float hitTime, float duration)
    {
        float u = Seg(t, hitTime, hitTime + duration);
        if (u <= 0f || u >= 1f) { return 0f; }
        return u < 0.22f
            ? EaseOutQuart(u / 0.22f)
            : 1f - EaseOutCubic((u - 0.22f) / 0.78f);
    }

    private void ApplyOpeningPose(GrenadeReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }
        PoseSnapshot p = _basePose;

        if (style == GrenadeReloadStyle.Revolver)
        {
            // 拍1（0.00..0.18）：急速抬枪甩开转轮（带过冲）
            // 拍2（0.28..0.48）：手腕有力一抖甩出空弹壳（与 deep_ejectdelay 同步）
            // 拍3（0.62..0.80）：利落压回胸前装弹托举位并稳住
            float snapOpen = EaseOutBack(Seg(t, 0.00f, 0.18f), 1.8f);
            float dumpJerk = ImpactPulse(t, 0.28f, 0.22f);
            float toCradle = EaseOutQuart(Seg(t, 0.62f, 0.80f));

            Vector2 holdOpen = new Vector2(-6f, 4f) * snapOpen + new Vector2(-6f, -9f) * dumpJerk;
            Vector2 aimOpen = new Vector2(-22f, -6f) * snapOpen + new Vector2(-6f, -6f) * dumpJerk;
            float holdAngOpen = 66f * snapOpen + 18f * dumpJerk;
            float aimAngOpen = 30f * snapOpen + 10f * dumpJerk;
            Vector2 h1Open = new Vector2(26f, 12f) * ImpactPulse(t, 0.00f, 0.24f) + new Vector2(24f, 10f) * dumpJerk;
            Vector2 h2Open = new Vector2(-42f, 16f) * snapOpen + new Vector2(-12f, -8f) * dumpJerk;

            p.HoldPos += Vector2.Lerp(holdOpen, new Vector2(-14f, 10f), toCradle);
            p.AimPos += Vector2.Lerp(aimOpen, new Vector2(-34f, -10f), toCradle);
            p.HoldAngle += MathHelper.Lerp(holdAngOpen, 6f, toCradle);
            p.AimAngle += MathHelper.Lerp(aimAngOpen, -10f, toCradle);
            p.Handle1 += Vector2.Lerp(h1Open, new Vector2(-10f, -6f), toCradle);
            p.Handle2 += Vector2.Lerp(h2Open, new Vector2(-14f, 16f), toCradle);
        }
        else
        {
            // BreakAction（折管）：瞬间甩折枪管（0.00..0.30）+ 副手猛拉后甩退壳顿挫（0.12..0.52）
            float crack = EaseOutBack(Seg(t, 0.00f, 0.30f), 2.0f);
            float whip = ImpactPulse(t, 0.12f, 0.40f);
            float pullBack = EaseOutQuart(Seg(t, 0.04f, 0.34f));

            p.HoldPos += new Vector2(-20f, -8f) * crack + new Vector2(-6f, -7f) * whip;
            p.AimPos += new Vector2(-30f, 2f) * crack + new Vector2(-5f, -4f) * whip;
            p.HoldAngle += 74f * crack + 14f * whip;
            p.AimAngle += 26f * crack + 8f * whip;
            p.Handle1 += new Vector2(10f, 6f) * whip;
            p.Handle2 += new Vector2(-128f, 8f) * pullBack + new Vector2(-14f, -10f) * whip;
        }

        WritePose(p);
    }

    private void ApplyInsertPose(GrenadeReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }
        PoseSnapshot p = _basePose;

        if (style == GrenadeReloadStyle.Revolver)
        {
            // 拍1（0.00..0.22）：副手迅速下探腰包抓弹
            // 拍2（0.26..0.44）：猛力上推入弹巢 + 枪身受撞击微震（0.40..0.64）
            // 拍3（0.68..0.86）：干脆收手归预备位，准备下一发或拍合
            float grab = EaseOutQuart(Seg(t, 0.00f, 0.22f));
            float ram = EaseOutQuart(Seg(t, 0.26f, 0.44f));
            float retract = EaseOutCubic(Seg(t, 0.68f, 0.86f));
            float seatKick = ImpactPulse(t, 0.40f, 0.26f);

            Vector2 readyHand = new Vector2(-14f, 16f);
            Vector2 pouchHand = new Vector2(-46f, -48f);
            Vector2 chamberHand = new Vector2(-72f, 10f);

            Vector2 handOffset;
            if (t < 0.26f)
            {
                handOffset = Vector2.Lerp(readyHand, pouchHand, grab);
            }
            else if (t < 0.68f)
            {
                handOffset = Vector2.Lerp(pouchHand, chamberHand, ram);
            }
            else
            {
                handOffset = Vector2.Lerp(chamberHand, readyHand, retract);
            }

            p.HoldPos += new Vector2(-14f, 10f) + new Vector2(5f, 7f) * seatKick;
            p.AimPos += new Vector2(-34f, -10f) + new Vector2(6f, 5f) * seatKick;
            p.HoldAngle += 6f - 8f * seatKick;
            p.AimAngle += -10f - 5f * seatKick;
            p.Handle1 += new Vector2(-10f, -6f) + new Vector2(-4f, 3f) * seatKick;
            p.Handle2 += handOffset;
        }
        else
        {
            // BreakAction：迅速探包取弹（0.00..0.24）-> 用力推弹入膛 + 入膛冲击（0.30..0.54）-> 扣住护木准备甩合（0.76..0.94）
            float grab = EaseOutQuart(Seg(t, 0.00f, 0.24f));
            float ram = EaseOutQuart(Seg(t, 0.30f, 0.54f));
            float forend = EaseOutCubic(Seg(t, 0.76f, 0.94f));
            float seatKick = ImpactPulse(t, 0.50f, 0.30f);

            Vector2 startHand = new Vector2(-128f, 8f);
            Vector2 pouchHand = new Vector2(-132f, -38f);
            Vector2 breechHand = new Vector2(-60f, 14f);
            Vector2 grabForend = new Vector2(-28f, 12f);

            Vector2 handOffset;
            if (t < 0.30f)
            {
                handOffset = Vector2.Lerp(startHand, pouchHand, grab);
            }
            else if (t < 0.76f)
            {
                handOffset = Vector2.Lerp(pouchHand, breechHand, ram);
            }
            else
            {
                handOffset = Vector2.Lerp(breechHand, grabForend, forend);
            }

            p.HoldPos += new Vector2(-26f, -4f) + new Vector2(7f, 5f) * seatKick;
            p.AimPos += new Vector2(-34f, 0f) + new Vector2(6f, 4f) * seatKick;
            p.HoldAngle += 64f - 10f * seatKick;
            p.AimAngle += 22f - 5f * seatKick;
            p.Handle2 += handOffset;
        }

        WritePose(p);
    }

    private void ApplyClosingPose(GrenadeReloadStyle style, float t)
    {
        if (!_baseCaptured) { return; }

        // 前 45% 时长即高速甩合归位（带过冲锁定感），叠加闭锁瞬间枪身顿挫脉冲，后半段迅即稳固到战斗持枪位
        float snap = EaseOutBack(Seg(t, 0.00f, 0.45f), style == GrenadeReloadStyle.Revolver ? 2.1f : 2.2f);
        float lockKick = ImpactPulse(t, 0.18f, 0.32f);
        float kickAngle = style == GrenadeReloadStyle.Revolver ? -10f : -13f;
        Vector2 kickPos = style == GrenadeReloadStyle.Revolver ? new Vector2(4f, -4f) : new Vector2(5f, -6f);

        var p = new PoseSnapshot
        {
            HoldPos = Vector2.Lerp(_closingStartPose.HoldPos, _basePose.HoldPos, snap) + kickPos * lockKick,
            AimPos = Vector2.Lerp(_closingStartPose.AimPos, _basePose.AimPos, snap) + kickPos * 0.7f * lockKick,
            Handle1 = Vector2.Lerp(_closingStartPose.Handle1, _basePose.Handle1, snap),
            Handle2 = Vector2.Lerp(_closingStartPose.Handle2, _basePose.Handle2, snap),
            HoldAngle = MathHelper.Lerp(_closingStartPose.HoldAngle, _basePose.HoldAngle, snap) + kickAngle * lockKick,
            AimAngle = MathHelper.Lerp(_closingStartPose.AimAngle, _basePose.AimAngle, snap) + kickAngle * 0.5f * lockKick,
        };
        WritePose(p);
    }

    private void SpawnEjectEffects(GrenadeReloadRule rule, int count)
    {
        if (item is null) { return; }
        if (!string.IsNullOrEmpty(rule.EjectSound))
        {
            PlaySound(rule, rule.EjectSound);
        }

        if (GameMain.ParticleManager is not { } pm) { return; }
        Vector2 pos = item.WorldPosition;
        float baseRot = item.body?.Rotation ?? 0f;
        Hull? hull = item.CurrentHull;

        if (!string.IsNullOrEmpty(rule.EjectParticle))
        {
            for (int i = 0; i < count; i++)
            {
                float angleDeg = Rand.Range(90f, 150f);
                float angleRad = MathHelper.ToRadians(angleDeg) + baseRot;
                float speed = Rand.Range(50f, 220f);
                pm.CreateParticle(rule.EjectParticle, pos, angleRad, speed, hull);
            }
        }

        if (rule.EjectSmoke)
        {
            int puffs = Math.Min(count, 3);
            for (int i = 0; i < puffs; i++)
            {
                float angleRad = MathHelper.ToRadians(Rand.Range(60f, 120f));
                pm.CreateParticle("fleshsmoke", pos, angleRad, Rand.Range(15f, 45f), hull);
            }
        }
    }

    private void PlaySound(GrenadeReloadRule rule, string? path)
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
        foreach (GrenadeReloadRule rule in GrenadeReloadRules.AllRules)
        {
            PreloadPath(rule.OpenSound);
            PreloadPath(rule.InsertSound);
            PreloadPath(rule.CloseSound);
            PreloadPath(rule.EjectSound);
        }
    }

    private static void PreloadPath(string? path)
    {
        if (!string.IsNullOrEmpty(path))
        {
            _ = GetOrLoadSound(path);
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
