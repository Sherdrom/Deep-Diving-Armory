using Barotrauma.Items.Components;
using FarseerPhysics.Dynamics;
using Microsoft.Xna.Framework.Graphics;
using VCE_VirtualizedMagazine;

namespace DeepHitmarker;

/// <summary>
/// Tactical FPS hitmarker HUD replacing Lua/Scripts/PeachTechnology/DeepHitmarker.lua.
///
/// Visual language:
///   - Penetrating body hit (target alive): crisp white tapered 45° tactical cross at crosshair center;
///   - Penetrating headshot (target alive): vivid crimson cross + outer double-chevron flare at center;
///   - Armor non-penetration: electric blue ballistic shield icon beside the crosshair;
///   - Armor ricochet: bright yellow deflected-bullet icon with trajectory arrow beside the crosshair;
///   - Non-penetration + ricochet: renders both blue shield and yellow ricochet icons side-by-side;
///   - Enemy killed by this attack: renders ONLY the crimson skull icon beside the crosshair
///     (clears center cross, shield, and ricochet so lethal feedback is unmistakable).
///
/// Performance & robustness:
///   - Single unified GUI.Draw render pass with ZERO RangedWeapon.DrawHUD / Turret.DrawHUD hooks;
///   - Direct VirtualizedProjectile.ApplyImpact hook (zero Item.ApplyStatusEffect global overhead);
///   - 4x4 supersampled anti-aliased SDF textures baked once on GPU and disposed on ALC unload;
///   - Zero per-frame Update/think loop and zero heap allocations on hot paths.
/// </summary>
internal static class HitmarkerHud
{
    private const string LogPrefix = "[DeepHitmarker] ";
    private const string SettingName = "DeepHitmarker";

    private const float HitDuration = 0.25f;
    private const float ShieldDuration = 0.45f;
    private const float RicochetDuration = 0.50f;
    private const float KillDuration = 0.56f;
    private const double PendingVictimWindowSeconds = 0.85;
    private const double SettingsPollIntervalSeconds = 0.5;
    private const double RapidFireWindowSeconds = 0.16;
    private const double KillSuppressSameVictimSeconds = 0.20;
    private const float ScreenMarginPx = 120f;

    // Supersampled SDF texture dimensions.
    private const int CrossTexSize = 128;
    private const int IconTexSize = 128;

    // Tactical FPS palette
    private static readonly Color NormalHitColor = new(246, 250, 255);
    private static readonly Color HeadshotHitColor = new(255, 42, 60);
    private static readonly Color HeadshotFlashColor = new(255, 204, 208);
    private static readonly Color ShieldBlueColor = new(46, 196, 255);
    private static readonly Color RicochetYellowColor = new(255, 214, 38);
    private static readonly Color KillSkullRedColor = new(255, 40, 56);

    private enum CenterHitStyle : byte
    {
        None = 0,
        Normal = 1,
        Headshot = 2,
    }

    // Active visual state driven purely by Timing.TotalTime (zero Update hook needed).
    private static bool _hasActiveVisual;

    // Center penetrating hit cross
    private static CenterHitStyle _centerHitStyle;
    private static double _hitStartTime = -1e9;
    private static float _hitPunchBoost;

    // Side status icons (beside crosshair)
    private static bool _shieldActive;
    private static double _shieldStartTime = -1e9;
    private static bool _ricochetActive;
    private static double _ricochetStartTime = -1e9;
    private static bool _killActive;
    private static bool _killWasHeadshot;
    private static double _killStartTime = -1e9;
    private static ushort _lastKilledVictimId;
    private static double _killSuppressExpireTime;

    // Lightweight fixed-size ring of recently hit victims (WeakReference, immune to ushort ID reuse)
    // for local fallback kill detection on servers without the DDA C# server plugin.
    private struct RecentVictim
    {
        internal WeakReference<Character>? Ref;
        internal double ExpireTime;
        internal bool WasHeadshot;
    }

    private const int MaxRecentVictims = 8;
    private static readonly RecentVictim[] RecentVictims = new RecentVictim[MaxRecentVictims];
    private static int _recentVictimCursor;

    // 1-to-1 suppression for MP VCE VirtualShotImpact arriving right after server armor-block packet.
    private static ushort _blockedSuppressTargetId;
    private static int _blockedSuppressCount;
    private static double _blockedSuppressExpireTime;

    // Cached setting & session reset guard
    internal static bool IsEnabledCached { get; private set; } = true;
    private static double _lastSettingsPollTime;
    private static GameSession? _lastSession;

    // Procedural anti-aliased SDF textures (baked lazily once per graphics device lifecycle).
    private static Texture2D? _crossShadowTex;
    private static Texture2D? _crossCoreTex;
    private static Texture2D? _headshotShadowTex;
    private static Texture2D? _headshotCoreTex;
    private static Texture2D? _shieldShadowTex;
    private static Texture2D? _shieldCoreTex;
    private static Texture2D? _ricochetShadowTex;
    private static Texture2D? _ricochetCoreTex;
    private static Texture2D? _skullShadowTex;
    private static Texture2D? _skullCoreTex;
    private static bool _texturesBaked;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.ApplyAttack),
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2), typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is not null)
        {
            harmony.Patch(applyAttack,
                prefix: new HarmonyMethod(typeof(HitmarkerHud), nameof(OnApplyAttackPrefix)),
                postfix: new HarmonyMethod(typeof(HitmarkerHud), nameof(OnApplyAttackPostfix)));
        }

        MethodInfo? handleProj = AccessTools.DeclaredMethod(typeof(Projectile), "HandleProjectileCollision",
            [typeof(Fixture), typeof(Vector2), typeof(Vector2)]);
        if (handleProj is not null)
        {
            harmony.Patch(handleProj,
                prefix: new HarmonyMethod(typeof(HitmarkerHud), nameof(OnHandleProjectileCollisionPrefix)),
                postfix: new HarmonyMethod(typeof(HitmarkerHud), nameof(OnHandleProjectileCollisionPostfix)));
        }

        if (!VceEvents.Available)
        {
            MethodInfo? vceApplyImpact = AccessTools.DeclaredMethod(typeof(VirtualizedProjectile), "ApplyImpact");
            if (vceApplyImpact is not null)
            {
                harmony.Patch(vceApplyImpact,
                    postfix: new HarmonyMethod(typeof(HitmarkerHud), nameof(OnVceApplyImpactPostfix)));
            }
            else
            {
                DebugConsole.AddWarning(LogPrefix + "VirtualizedProjectile.ApplyImpact not found; MP VCE hitmarker fallback inactive.");
            }

        }
        DebugConsole.NewMessage(LogPrefix + "tactical hitmarker HUD installed.");
    }

    internal static void ClearRound()
    {
        _hasActiveVisual = false;
        _centerHitStyle = CenterHitStyle.None;
        _hitStartTime = -1e9;
        _hitPunchBoost = 0f;
        _shieldActive = false;
        _shieldStartTime = -1e9;
        _ricochetActive = false;
        _ricochetStartTime = -1e9;
        _killActive = false;
        _killWasHeadshot = false;
        _killStartTime = -1e9;
        _lastKilledVictimId = Entity.NullEntityID;
        _killSuppressExpireTime = 0.0;
        Array.Clear(RecentVictims);
        _recentVictimCursor = 0;
        _blockedSuppressTargetId = Entity.NullEntityID;
        _blockedSuppressCount = 0;
        _blockedSuppressExpireTime = 0.0;
    }

    internal static void DisposeGraphics()
    {
        ClearRound();
        DisposeTex(ref _crossShadowTex);
        DisposeTex(ref _crossCoreTex);
        DisposeTex(ref _headshotShadowTex);
        DisposeTex(ref _headshotCoreTex);
        DisposeTex(ref _shieldShadowTex);
        DisposeTex(ref _shieldCoreTex);
        DisposeTex(ref _ricochetShadowTex);
        DisposeTex(ref _ricochetCoreTex);
        DisposeTex(ref _skullShadowTex);
        DisposeTex(ref _skullCoreTex);
        _texturesBaked = false;
        _lastSession = null;
        _lastSettingsPollTime = 0.0;
        IsEnabledCached = true;
    }

    private static void DisposeTex(ref Texture2D? tex)
    {
        tex?.Dispose();
        tex = null;
    }

    private static bool IsEnabled()
    {
        double now = Timing.TotalTime;
        if (now - _lastSettingsPollTime >= SettingsPollIntervalSeconds || now < _lastSettingsPollTime)
        {
            _lastSettingsPollTime = now;
            IsEnabledCached = DeepDivingArmory.PluginSettings.GetBool(SettingName, true);
        }
        return IsEnabledCached;
    }

    private static void SyncSession()
    {
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, _lastSession))
        {
            _lastSession = session;
            ClearRound();
        }
    }

    internal static void OnAuthoritativePacket(HitmarkerPacket packet)
    {
        if (!IsEnabled()) { return; }
        SyncSession();

        switch ((HitmarkerEventKind)packet.EventKind)
        {
            case HitmarkerEventKind.ArmorBlocked:
                OnArmorOutcome(packet.TargetId, hasBlocked: true, hasRicochet: false, fromServer: true);
                break;
            case HitmarkerEventKind.ArmorRicochet:
                OnArmorOutcome(packet.TargetId, hasBlocked: false, hasRicochet: true, fromServer: true);
                break;
            case HitmarkerEventKind.ArmorBlockedAndRicochet:
                OnArmorOutcome(packet.TargetId, hasBlocked: true, hasRicochet: true, fromServer: true);
                break;
            case HitmarkerEventKind.Kill:
                TriggerKill(packet.TargetId, packet.IsHeadshot);
                break;
        }
    }

    internal static void OnArmorOutcome(ushort targetId, bool hasBlocked, bool hasRicochet, bool fromServer)
    {
        if (!hasBlocked && !hasRicochet) { return; }
        if (!IsEnabled()) { return; }
        SyncSession();

        double now = Timing.TotalTime;

        // If this exact target was just killed, keep ONLY the red skull icon.
        if (targetId != Entity.NullEntityID && targetId == _lastKilledVictimId && now < _killSuppressExpireTime)
        {
            return;
        }

        // Cancel a fresh predicted center hit cross from this same blocked/ricocheted bullet in MP.
        if (fromServer && (now - _hitStartTime) <= 0.14)
        {
            _centerHitStyle = CenterHitStyle.None;
            _hitStartTime = -1e9;
        }

        // A new living-target non-lethal armor outcome replaces any faded/old kill skull.
        _killActive = false;

        if (hasBlocked)
        {
            _shieldActive = true;
            _shieldStartTime = now;
        }
        if (hasRicochet)
        {
            _ricochetActive = true;
            _ricochetStartTime = now;
        }
        _hasActiveVisual = true;

        // In MP, VCE sends VirtualShotImpact AFTER DamageLimb; suppress the paired impact packet 1-to-1
        // so it cannot flash a penetrating cross on top of our blue shield / yellow ricochet icons.
        if (fromServer && targetId != Entity.NullEntityID)
        {
            if (_blockedSuppressTargetId == targetId && now < _blockedSuppressExpireTime)
            {
                _blockedSuppressCount = Math.Min(_blockedSuppressCount + 1, 8);
            }
            else
            {
                _blockedSuppressTargetId = targetId;
                _blockedSuppressCount = 1;
            }
            _blockedSuppressExpireTime = now + 0.15;
        }
    }

    internal static void OnLocalKill(Character victim, Character? killer, bool isHeadshot)
    {
        if (!IsEnabled()) { return; }
        Character? controlled = Character.Controlled;
        if (controlled is null || ReferenceEquals(victim, controlled)) { return; }

        if (ReferenceEquals(killer, controlled))
        {
            if (!GameMain.IsMultiplayer || WasRecentlyHitByLocal(victim, out _))
            {
                TriggerKill(victim.ID, isHeadshot);
            }
            return;
        }

        // Fallback for servers without DDA C# plugin where killer wasn't synced to client Character.Kill.
        if (GameMain.IsMultiplayer && killer is null && WasRecentlyHitByLocal(victim, out bool recentHead))
        {
            TriggerKill(victim.ID, isHeadshot || recentHead);
        }
    }

    private static void TriggerHit(Character victim, bool isHeadshot)
    {
        if (!IsEnabled()) { return; }
        SyncSession();

        double now = Timing.TotalTime;

        // If this hit killed the victim synchronously (e.g. singleplayer ApplyAttack -> DamageLimb -> Kill),
        // or the victim was just confirmed killed by this shot, show ONLY the red skull icon.
        if (victim.IsDead || (victim.ID == _lastKilledVictimId && now < _killSuppressExpireTime))
        {
            return;
        }

        _hitPunchBoost = ComputePunchBoost(now);
        _centerHitStyle = isHeadshot ? CenterHitStyle.Headshot : CenterHitStyle.Normal;
        _hitStartTime = now;
        _hasActiveVisual = true;

        RecordRecentVictim(victim, isHeadshot, now);
    }

    private static void TriggerKill(ushort victimId, bool isHeadshot)
    {
        if (!IsEnabled()) { return; }
        SyncSession();

        double now = Timing.TotalTime;

        // Strict rule: when the attack kills the enemy, display ONLY the red skull icon.
        _centerHitStyle = CenterHitStyle.None;
        _hitStartTime = -1e9;
        _shieldActive = false;
        _shieldStartTime = -1e9;
        _ricochetActive = false;
        _ricochetStartTime = -1e9;

        _killActive = true;
        _killWasHeadshot = isHeadshot;
        _killStartTime = now;
        _lastKilledVictimId = victimId;
        _killSuppressExpireTime = now + KillSuppressSameVictimSeconds;
        _hasActiveVisual = true;
    }

    private static float ComputePunchBoost(double now)
    {
        double elapsed = now - _hitStartTime;
        return elapsed > 0.0 && elapsed < RapidFireWindowSeconds ? 0.14f : 0f;
    }

    private static void RecordRecentVictim(Character victim, bool isHeadshot, double now)
    {
        double expire = now + PendingVictimWindowSeconds;
        for (int i = 0; i < MaxRecentVictims; i++)
        {
            if (RecentVictims[i].Ref is { } wr && wr.TryGetTarget(out Character? existing) && ReferenceEquals(existing, victim))
            {
                RecentVictims[i].ExpireTime = expire;
                RecentVictims[i].WasHeadshot = isHeadshot;
                return;
            }
        }

        RecentVictims[_recentVictimCursor] = new RecentVictim
        {
            Ref = new WeakReference<Character>(victim),
            ExpireTime = expire,
            WasHeadshot = isHeadshot,
        };
        _recentVictimCursor = (_recentVictimCursor + 1) % MaxRecentVictims;
    }

    private static bool WasRecentlyHitByLocal(Character victim, out bool wasHeadshot)
    {
        double now = Timing.TotalTime;
        for (int i = 0; i < MaxRecentVictims; i++)
        {
            if (RecentVictims[i].ExpireTime <= now)
            {
                RecentVictims[i].Ref = null;
                continue;
            }
            if (RecentVictims[i].Ref is { } wr && wr.TryGetTarget(out Character? existing) && ReferenceEquals(existing, victim))
            {
                wasHeadshot = RecentVictims[i].WasHeadshot;
                RecentVictims[i].Ref = null;
                RecentVictims[i].ExpireTime = 0.0;
                return true;
            }
        }
        wasHeadshot = false;
        return false;
    }

    // -------------------------------------------------------------------------
    // Hit Detection Hooks
    // -------------------------------------------------------------------------

    private static void OnApplyAttackPrefix(Character __instance, out bool __state)
    {
        __state = __instance is not null && !__instance.IsDead && !__instance.Removed;
    }

    private static void OnApplyAttackPostfix(
        Character __instance,
        Character? attacker,
        Limb? targetLimb,
        AttackResult __result,
        bool __state)
    {
        // Ignore corpses already dead before this hit, self-damage, or non-local attackers.
        if (!__state || __instance is null || attacker is null) { return; }
        if (!ReferenceEquals(attacker, Character.Controlled) || ReferenceEquals(__instance, attacker)) { return; }
        if (IsEmptyAttackResult(__result)) { return; }
        if (!IsEnabled()) { return; }
        if (IsOutOfScreen(__instance.WorldPosition)) { return; }

        Limb? hitLimb = __result.HitLimb ?? targetLimb;
        bool isHeadshot = hitLimb is { type: LimbType.Head };
        TriggerHit(__instance, isHeadshot);
    }

    private static bool IsEmptyAttackResult(in AttackResult result)
    {
        if (result.Damage > 0f) { return false; }
        if (result.Afflictions is { Count: > 0 })
        {
            for (int i = 0; i < result.Afflictions.Count; i++)
            {
                if (result.Afflictions[i].Strength > 0f) { return false; }
            }
        }
        return true;
    }

    private static void OnHandleProjectileCollisionPrefix(Fixture? target, out bool __state)
    {
        // In singleplayer, ApplyAttack already handles every projectile with full armor-block awareness.
        if (GameMain.NetworkMember is not { IsClient: true })
        {
            __state = false;
            return;
        }
        __state = target?.Body?.UserData is Limb { IsSevered: false, character: { IsDead: false, Removed: false } };
    }

    private static void OnHandleProjectileCollisionPostfix(
        Projectile __instance,
        Fixture? target,
        bool __result,
        bool __state)
    {
        if (!__state || !__result) { return; }
        // VCE VirtualizedProjectile hits are delivered authoritatively via ApplyImpact below.
        if (__instance is VirtualizedProjectile) { return; }

        Character? controlled = Character.Controlled;
        if (controlled is null || !ReferenceEquals(__instance.User, controlled)) { return; }
        if (target?.Body?.UserData is not Limb { IsSevered: false } limb) { return; }

        Character? victim = limb.character;
        if (victim is null || victim.Removed || ReferenceEquals(victim, controlled)) { return; }
        if (!__instance.FriendlyFire && victim.IsFriendly(controlled)) { return; }
        if (!IsEnabled()) { return; }
        if (IsOutOfScreen(victim.WorldPosition)) { return; }

        TriggerHit(victim, limb.type == LimbType.Head);
    }

    private static void OnVceApplyImpactPostfix(VirtualizedProjectile __instance, object? __0)
    {
        if (__0 != null && TryReadVirtualImpact(__0, out ushort targetId, out int limbIndex))
        {
            OnVirtualImpact(__instance, targetId, limbIndex);
        }
    }

    internal static void OnVirtualImpact(VirtualizedProjectile projectile, ushort targetId, int limbIndex)
    {
        if (GameMain.NetworkMember is not { IsClient: true } || limbIndex < 0 || !IsEnabled()) { return; }
        Character? controlled = Character.Controlled;
        if (controlled is null || !IsLocalPlayerVirtualProjectile(projectile, controlled)) { return; }

        if (_blockedSuppressCount > 0 && targetId == _blockedSuppressTargetId)
        {
            double now = Timing.TotalTime;
            if (now < _blockedSuppressExpireTime)
            {
                _blockedSuppressCount--;
                return;
            }
            _blockedSuppressCount = 0;
        }

        if (Entity.FindEntityByID(targetId) is not Character victim || victim.Removed || ReferenceEquals(victim, controlled))
        {
            return;
        }
        if (victim.IsDead) { return; }

        Limb[]? limbs = victim.AnimController?.Limbs;
        if (limbs is null || limbIndex >= limbs.Length) { return; }
        Limb limb = limbs[limbIndex];
        if (limb is null || limb.IsSevered) { return; }
        if (IsOutOfScreen(victim.WorldPosition)) { return; }

        TriggerHit(victim, limb.type == LimbType.Head);
    }

    // Cached accessors for VCE's internal VirtualShotImpact struct.
    private static Type? _cachedImpactType;
    private static FieldInfo? _impactTargetIdField;
    private static FieldInfo? _impactLimbIndexField;
    private static PropertyInfo? _impactTargetIdProp;
    private static PropertyInfo? _impactLimbIndexProp;

    private static bool TryReadVirtualImpact(object impact, out ushort targetId, out int limbIndex)
    {
        Type t = impact.GetType();
        if (!ReferenceEquals(t, _cachedImpactType))
        {
            _cachedImpactType = t;
            _impactTargetIdField = AccessTools.Field(t, "TargetId");
            _impactLimbIndexField = AccessTools.Field(t, "LimbIndex");
            _impactTargetIdProp = _impactTargetIdField is null ? AccessTools.Property(t, "TargetId") : null;
            _impactLimbIndexProp = _impactLimbIndexField is null ? AccessTools.Property(t, "LimbIndex") : null;
        }

        object? rawTarget = _impactTargetIdField?.GetValue(impact) ?? _impactTargetIdProp?.GetValue(impact);
        object? rawLimb = _impactLimbIndexField?.GetValue(impact) ?? _impactLimbIndexProp?.GetValue(impact);
        if (rawTarget is ushort tid && rawLimb is int lidx)
        {
            targetId = tid;
            limbIndex = lidx;
            return true;
        }

        targetId = Entity.NullEntityID;
        limbIndex = -1;
        return false;
    }

    private static bool IsLocalPlayerVirtualProjectile(VirtualizedProjectile proj, Character controlled)
    {
        if (proj.Launcher is { } launcher && IsWeaponControlledBy(launcher, controlled))
        {
            return true;
        }

        Item? mag = proj.Item?.ParentInventory?.Owner as Item;
        Item? weapon = mag?.ParentInventory?.Owner as Item;
        return weapon is not null && IsWeaponControlledBy(weapon, controlled);
    }

    private static bool IsWeaponControlledBy(Item weapon, Character controlled)
    {
        if (ReferenceEquals(weapon.ParentInventory?.Owner, controlled)) { return true; }
        if (ReferenceEquals(controlled.SelectedItem, weapon)) { return true; }
        if (ReferenceEquals(controlled.ViewTarget, weapon)) { return true; }
        return false;
    }

    private static bool IsOutOfScreen(Vector2 worldPosition)
    {
        Camera? cam = Screen.Selected?.Cam;
        if (cam is null) { return true; }
        Rectangle view = cam.WorldView;
        return worldPosition.X < view.X - ScreenMarginPx
            || worldPosition.X > view.Right + ScreenMarginPx
            || worldPosition.Y > view.Y + ScreenMarginPx
            || worldPosition.Y < view.Y - view.Height - ScreenMarginPx;
    }

    // -------------------------------------------------------------------------
    // Crosshair Anchor Resolution (Zero RangedWeapon/Turret DrawHUD Patches!)
    // -------------------------------------------------------------------------

    private static Vector2 ResolveAnchorPosition(Camera? cam)
    {
        Character? controlled = Character.Controlled;
        if (controlled is null) { return PlayerInput.MousePosition; }

        // 1. Turret / periscope priority (never double-draws with held weapons).
        Turret? activeTurret = (controlled.ViewTarget as Item)?.GetComponent<Turret>()
                            ?? controlled.SelectedItem?.GetComponent<Turret>();
        if (activeTurret is not null)
        {
            if (activeTurret.crosshairSprite is not null)
            {
                return activeTurret.crosshairPos;
            }
            if (cam is not null && activeTurret.Item is { } turretItem)
            {
                Vector2 itemPos = cam.WorldToScreen(turretItem.WorldPosition);
                (float sinR, float cosR) = MathF.SinCos(activeTurret.BarrelRotation);
                float mouseDist = Vector2.Distance(itemPos, PlayerInput.MousePosition);
                return ClampToViewport(new Vector2(itemPos.X + cosR * mouseDist, itemPos.Y + sinR * mouseDist));
            }
            return PlayerInput.MousePosition;
        }

        // 2. Held RangedWeapon / SwitchableRangedWeapon while actively aiming.
        if (controlled.IsKeyDown(InputType.Aim) &&
            controlled.CanAim &&
            controlled.ViewTarget is not Item { Prefab.FocusOnSelected: true })
        {
            foreach (Item held in controlled.HeldItems)
            {
                if (held is null || held.Removed) { continue; }
                RangedWeapon? rw = held.GetComponent<RangedWeapon>();
                if (rw is null) { continue; }

                if (rw.crosshairSprite is not null)
                {
                    return rw.crossHairPosDirtyTimer <= 0f
                        ? rw.crosshairPos
                        : PlayerInput.MousePosition;
                }

                if (cam is not null && held.body is not null)
                {
                    Vector2 barrelScreenPos = rw.BarrelScreenPos;
                    (float sinR, float cosR) = MathF.SinCos(held.body.TransformedRotation);
                    float mouseDist = Vector2.Distance(barrelScreenPos, PlayerInput.MousePosition);
                    return ClampToViewport(new Vector2(
                        barrelScreenPos.X + cosR * mouseDist,
                        barrelScreenPos.Y - sinR * mouseDist));
                }
            }
        }

        // 3. Melee, grenades, claymores, hipfire, or released aim key -> exact mouse position.
        return PlayerInput.MousePosition;
    }

    private static Vector2 ClampToViewport(Vector2 pos) => new(
        Math.Clamp(pos.X, 0f, GameMain.GraphicsWidth),
        Math.Clamp(pos.Y, 0f, GameMain.GraphicsHeight));

    // -------------------------------------------------------------------------
    // Unified Render Pass (Called Once Per Frame from GUI.Draw Postfix)
    // -------------------------------------------------------------------------

    internal static void Draw(Camera? cam, SpriteBatch spriteBatch)
    {
        if (!_hasActiveVisual || spriteBatch is null) { return; }
        if (GUI.DisableHUD || Screen.Selected != GameMain.GameScreen || !IsEnabledCached) { return; }

        SyncSession();
        if (!_hasActiveVisual) { return; }

        double now = Timing.TotalTime;
        float hitElapsed = (float)(now - _hitStartTime);
        float shieldElapsed = (float)(now - _shieldStartTime);
        float ricochetElapsed = (float)(now - _ricochetStartTime);
        float killElapsed = (float)(now - _killStartTime);

        bool drawKill = _killActive && killElapsed >= 0f && killElapsed < KillDuration;
        // TriggerKill already clears center cross / shield / ricochet for the killing blow so that
        // lethal hits show ONLY the red skull, while a fresh shot on a DIFFERENT living enemy still
        // shows immediate hit feedback without being blocked by the previous kill's fade-out.
        bool drawHit = _centerHitStyle != CenterHitStyle.None && hitElapsed >= 0f && hitElapsed < HitDuration;
        bool drawShield = !drawKill && _shieldActive && shieldElapsed >= 0f && shieldElapsed < ShieldDuration;
        bool drawRicochet = !drawKill && _ricochetActive && ricochetElapsed >= 0f && ricochetElapsed < RicochetDuration;

        if (!drawHit && !drawShield && !drawRicochet && !drawKill)
        {
            _hasActiveVisual = false;
            _centerHitStyle = CenterHitStyle.None;
            _shieldActive = false;
            _ricochetActive = false;
            _killActive = false;
            return;
        }

        EnsureTextures(spriteBatch.GraphicsDevice);
        if (_crossCoreTex is not { IsDisposed: false } ||
            _shieldCoreTex is not { IsDisposed: false } ||
            _ricochetCoreTex is not { IsDisposed: false } ||
            _skullCoreTex is not { IsDisposed: false })
        {
            return;
        }

        Vector2 anchor = ResolveAnchorPosition(cam);
        float uiScale = Math.Clamp(GUI.Scale > 0f ? GUI.Scale : 1f, 0.8f, 1.5f);

        // Compute side-badge anchor beside the crosshair (bottom-right by default; auto-flips near viewport edges).
        float sideDirX = anchor.X > GameMain.GraphicsWidth - 104f * uiScale ? -1f : 1f;
        float sideDirY = anchor.Y > GameMain.GraphicsHeight - 54f * uiScale ? -1f : 1f;
        Vector2 firstSlot = new(
            anchor.X + sideDirX * 34f * uiScale,
            anchor.Y + sideDirY * 18f * uiScale);
        float slotPitchX = sideDirX * 32f * uiScale;

        // 1. Kill Confirm -> ONLY Red Skull beside the crosshair (no shield/ricochet).
        if (drawKill)
        {
            float p = killElapsed / KillDuration;
            float fade = p < 0.56f ? 1f : 1f - EaseInQuad((p - 0.56f) / 0.44f);
            float scaleAnim = p < 0.20f
                ? MathHelper.Lerp(0.62f, 1.12f, EaseOutBack(p / 0.20f))
                : MathHelper.Lerp(1.12f, 1.0f, Math.Clamp((p - 0.20f) / 0.25f, 0f, 1f));
            float floatY = p > 0.56f ? -6f * uiScale * EaseInQuad((p - 0.56f) / 0.44f) : 0f;

            Color skullColor = (_killWasHeadshot && p < 0.16f)
                ? Color.Lerp(HeadshotFlashColor, KillSkullRedColor, p / 0.16f)
                : KillSkullRedColor;

            float drawScale = (30f / IconTexSize) * uiScale * scaleAnim;
            DrawLayeredSprite(spriteBatch, _skullShadowTex, _skullCoreTex,
                new Vector2(firstSlot.X, firstSlot.Y + floatY), skullColor, fade, drawScale);
        }

        // 2. Penetrating Hit Cross at crosshair center (body = white, headshot = crimson double-chevron).
        if (drawHit)
        {
            float p = hitElapsed / HitDuration;
            float fade = p < 0.54f ? 1f : 1f - EaseInQuad((p - 0.54f) / 0.46f);
            float snapT = Math.Clamp(p / 0.26f, 0f, 1f);
            float scaleAnim = MathHelper.Lerp(1.36f + _hitPunchBoost, 1.0f, EaseOutCubic(snapT));

            bool isHead = _centerHitStyle == CenterHitStyle.Headshot;
            Color tint = isHead
                ? (p < 0.16f ? Color.Lerp(HeadshotFlashColor, HeadshotHitColor, p / 0.16f) : HeadshotHitColor)
                : NormalHitColor;
            float styleScale = isHead ? 1.18f : 1.0f;
            float drawScale = (46f / CrossTexSize) * uiScale * scaleAnim * styleScale;

            DrawLayeredSprite(spriteBatch, _crossShadowTex, _crossCoreTex, anchor, tint, fade, drawScale);
            if (isHead && _headshotCoreTex is { IsDisposed: false })
            {
                float accentScale = drawScale * MathHelper.Lerp(1.16f, 1.0f, EaseOutCubic(snapT));
                DrawLayeredSprite(spriteBatch, _headshotShadowTex, _headshotCoreTex, anchor,
                    HeadshotHitColor, fade * 0.95f, accentScale);
            }
        }

        // 3. Side Armor Icons beside crosshair:
        //    - Non-penetration only -> Blue Shield at slot 0;
        //    - Ricochet only -> Yellow Bullet-Deflect + Arrow at slot 0;
        //    - Non-penetration + Ricochet -> Blue Shield at slot 0 AND Yellow Ricochet at slot 1.
        int nextSlot = 0;

        if (drawShield)
        {
            float p = shieldElapsed / ShieldDuration;
            float fade = p < 0.52f ? 1f : 1f - EaseInQuad((p - 0.52f) / 0.48f);
            float scaleAnim = p < 0.18f
                ? MathHelper.Lerp(0.72f, 1.08f, EaseOutBack(p / 0.18f))
                : MathHelper.Lerp(1.08f, 1.0f, Math.Clamp((p - 0.18f) / 0.24f, 0f, 1f));

            Vector2 pos = new(firstSlot.X + nextSlot * slotPitchX, firstSlot.Y);
            float drawScale = (28f / IconTexSize) * uiScale * scaleAnim;
            DrawLayeredSprite(spriteBatch, _shieldShadowTex, _shieldCoreTex, pos, ShieldBlueColor, fade, drawScale);
            nextSlot++;
        }

        if (drawRicochet)
        {
            float p = ricochetElapsed / RicochetDuration;
            float fade = p < 0.52f ? 1f : 1f - EaseInQuad((p - 0.52f) / 0.48f);
            float scaleAnim = p < 0.20f
                ? MathHelper.Lerp(0.74f, 1.10f, EaseOutBack(p / 0.20f))
                : MathHelper.Lerp(1.10f, 1.0f, Math.Clamp((p - 0.20f) / 0.24f, 0f, 1f));

            Vector2 pos = new(firstSlot.X + nextSlot * slotPitchX, firstSlot.Y);
            float drawScale = (30f / IconTexSize) * uiScale * scaleAnim;
            DrawLayeredSprite(spriteBatch, _ricochetShadowTex, _ricochetCoreTex, pos, RicochetYellowColor, fade, drawScale);
        }
    }

    private static void DrawLayeredSprite(
        SpriteBatch spriteBatch,
        Texture2D? shadowTex,
        Texture2D coreTex,
        Vector2 center,
        Color tint,
        float alpha,
        float scale)
    {
        Vector2 origin = new(coreTex.Width * 0.5f, coreTex.Height * 0.5f);
        if (shadowTex is { IsDisposed: false })
        {
            spriteBatch.Draw(shadowTex, center, null, new Color(8, 12, 18) * (alpha * 0.88f),
                0f, origin, scale, SpriteEffects.None, 0f);
        }
        spriteBatch.Draw(coreTex, center, null, tint * alpha,
            0f, origin, scale, SpriteEffects.None, 0f);
    }

    private static float EaseOutCubic(float t)
    {
        float inv = 1f - t;
        return 1f - inv * inv * inv;
    }

    private static float EaseInQuad(float t) => t * t;

    private static float EaseOutBack(float t)
    {
        const float c1 = 1.70158f;
        const float c3 = c1 + 1f;
        float x = t - 1f;
        return 1f + c3 * x * x * x + c1 * x * x;
    }

    // -------------------------------------------------------------------------
    // Procedural 4x4 Supersampled Anti-Aliased SDF Texture Baking
    // -------------------------------------------------------------------------

    private static void EnsureTextures(GraphicsDevice device)
    {
        if (_texturesBaked &&
            _crossCoreTex is { IsDisposed: false } &&
            _shieldCoreTex is { IsDisposed: false } &&
            _ricochetCoreTex is { IsDisposed: false } &&
            _skullCoreTex is { IsDisposed: false })
        {
            return;
        }

        DisposeTex(ref _crossShadowTex);
        DisposeTex(ref _crossCoreTex);
        DisposeTex(ref _headshotShadowTex);
        DisposeTex(ref _headshotCoreTex);
        DisposeTex(ref _shieldShadowTex);
        DisposeTex(ref _shieldCoreTex);
        DisposeTex(ref _ricochetShadowTex);
        DisposeTex(ref _ricochetCoreTex);
        DisposeTex(ref _skullShadowTex);
        DisposeTex(ref _skullCoreTex);

        // 1. Primary 45-degree tapered tactical hit cross.
        BakeSdfPair(device, CrossTexSize, shadowExpand: 3.4f, out _crossShadowTex, out _crossCoreTex,
            static (x, y) =>
            {
                float ax = MathF.Abs(x);
                float ay = MathF.Abs(y);
                const float invSqrt2 = 0.70710678f;
                float u = (ax + ay) * invSqrt2;
                float v = MathF.Abs(ax - ay) * invSqrt2;

                float uClamped = Math.Clamp(u, 18f, 49f);
                float t = (uClamped - 18f) / 31f;
                float halfW = MathHelper.Lerp(3.6f, 2.1f, t);
                float du = u - uClamped;
                float dv = v - halfW;
                return du == 0f && dv < 0f
                    ? dv
                    : MathF.Sqrt(du * du + MathF.Max(0f, dv) * MathF.Max(0f, dv));
            });

        // 2. Headshot outer double-chevron accent ticks.
        BakeSdfPair(device, CrossTexSize, shadowExpand: 3.0f, out _headshotShadowTex, out _headshotCoreTex,
            static (x, y) =>
            {
                float ax = MathF.Abs(x);
                float ay = MathF.Abs(y);
                const float invSqrt2 = 0.70710678f;
                float u = (ax + ay) * invSqrt2;
                float v = MathF.Abs(ax - ay) * invSqrt2;

                float uClamped = Math.Clamp(u, 53.5f, 60.5f);
                const float halfW = 1.9f;
                float du = u - uClamped;
                float dv = v - halfW;
                return du == 0f && dv < 0f
                    ? dv
                    : MathF.Sqrt(du * du + MathF.Max(0f, dv) * MathF.Max(0f, dv));
            });

        // 3. Tactical Ballistic Shield Icon (Armor Non-Penetration -> Electric Blue).
        //    Crested heater shield silhouette with crisp carved inner armor bevel groove.
        BakeSdfPair(device, IconTexSize, shadowExpand: 4.5f, out _shieldShadowTex, out _shieldCoreTex,
            static (x, y) =>
            {
                float ax = MathF.Abs(x);
                float topEdge = -47f + 0.18f * ax;
                float dTop = topEdge - y;
                float dBottom = y - 48f;

                float halfW;
                if (y <= 0f)
                {
                    halfW = 39f - Math.Clamp((y + 40f) / 40f, 0f, 1f) * 3.5f;
                }
                else
                {
                    float t = Math.Clamp(y / 48f, 0f, 1f);
                    halfW = 35.5f * (1f - MathF.Pow(t, 1.62f));
                }

                float dSide = (ax - halfW) * 0.85f;
                float outer = MathF.Max(MathF.Max(dTop, dBottom), dSide);

                // Crisp recessed inner contour ring (carves a clean 6-texel groove inside the shield).
                float groove = 3.0f - MathF.Abs(outer + 12.0f);
                return MathF.Max(outer, groove);
            });

        // 4. Bullet Ricochet + Deflected Trajectory Arrow Icon (Ricochet -> Tactical Gold Yellow).
        //    Shows: armor surface bar + angled incoming dashes + impact spark + deflected pointed
        //    bullet body flying up-right + bold trajectory arrowhead showing final bullet path.
        BakeSdfPair(device, IconTexSize, shadowExpand: 4.5f, out _ricochetShadowTex, out _ricochetCoreTex,
            static (x, y) =>
            {
                // A. Bottom horizontal armor deflection plate bar.
                float dPlate = CapsuleSdf(x, y, -48f, 40f, 44f, 40f, 4.4f);

                // B. Incoming angled trajectory dashes from upper-left to impact vertex (-6, 30).
                float dIn1 = CapsuleSdf(x, y, -47f, -24f, -33f, -5.5f, 3.2f);
                float dIn2 = CapsuleSdf(x, y, -24f, 6.5f, -10f, 25f, 3.2f);

                // C. Impact spark diamond at bounce point (-6, 30).
                float dSpark = (MathF.Abs(x + 6f) + MathF.Abs(y - 30f)) * 0.70710678f - 6.0f;

                // D. Reflected trajectory frame starting at (-6, 30) along unit dir D = (0.613, -0.790).
                const float dx = 0.613f;
                const float dy = -0.790f;
                float rx = x + 6f;
                float ry = y - 30f;
                float s = rx * dx + ry * dy;           // distance along reflected ray
                float p = MathF.Abs(rx * dy - ry * dx); // perpendicular distance from reflected ray

                // D1. Bounce exit trail behind deflected bullet (s in [2, 22]).
                float sTrail = Math.Clamp(s, 2f, 22f);
                float dTrail = MathF.Sqrt((s - sTrail) * (s - sTrail) + MathF.Max(0f, p - 3.4f) * MathF.Max(0f, p - 3.4f))
                             - (s == sTrail && p < 3.4f ? (3.4f - p) : 0f);

                // D2. Pointed bullet silhouette flying along D (s in [24, 54], flat base + ogive nose).
                float dBullet;
                {
                    const float bStart = 24f;
                    const float bShoulder = 40f;
                    const float bTip = 54.5f;
                    float sc = Math.Clamp(s, bStart, bTip);
                    float hw;
                    if (sc <= bShoulder)
                    {
                        hw = 7.4f;
                    }
                    else
                    {
                        float nt = (sc - bShoulder) / (bTip - bShoulder);
                        hw = 7.4f * MathF.Sqrt(MathF.Max(0f, 1f - nt * nt));
                    }
                    float ds = s < bStart ? bStart - s : (s > bTip ? s - bTip : 0f);
                    float dp = p - hw;
                    dBullet = ds == 0f && dp < 0f
                        ? dp
                        : MathF.Sqrt(ds * ds + MathF.Max(0f, dp) * MathF.Max(0f, dp));
                }

                // D3. Final trajectory arrow ahead of bullet (shaft s in [59, 73] + bold triangle head s in [68, 88]).
                float sShaft = Math.Clamp(s, 59f, 74f);
                float dShaft = MathF.Sqrt((s - sShaft) * (s - sShaft) + MathF.Max(0f, p - 3.8f) * MathF.Max(0f, p - 3.8f))
                             - (s == sShaft && p < 3.8f ? (3.8f - p) : 0f);

                float dHead;
                {
                    const float hBase = 67.5f;
                    const float hTip = 88.5f;
                    float ht = Math.Clamp((s - hBase) / (hTip - hBase), 0f, 1f);
                    float hw = (1f - ht) * 14.5f;
                    float dBack = hBase - s;
                    float dFront = s - hTip;
                    float dEdge = (p - hw) * 0.82f;
                    dHead = MathF.Max(MathF.Max(dBack, dFront), dEdge);
                }

                float d = MathF.Min(dPlate, MathF.Min(dIn1, dIn2));
                d = MathF.Min(d, dSpark);
                d = MathF.Min(d, dTrail);
                d = MathF.Min(d, dBullet);
                d = MathF.Min(d, MathF.Min(dShaft, dHead));
                return d;
            });

        // 5. Tactical Kill Skull Icon (Kill Confirm -> Vivid Crimson Red).
        //    Bold cranium, fierce angled eye sockets, triangular nasal cavity, and crisp jaw teeth.
        BakeSdfPair(device, IconTexSize, shadowExpand: 4.5f, out _skullShadowTex, out _skullCoreTex,
            static (x, y) =>
            {
                float ax = MathF.Abs(x);

                // Cranium dome: slightly wide ellipse at (0, -13).
                float dCranium = EllipseSdf(x, y + 13f, 37.5f, 33.5f);

                // Cheekbone swell at (±23, +5).
                float dCheek = MathF.Sqrt((ax - 22.5f) * (ax - 22.5f) + (y - 5.5f) * (y - 5.5f)) - 13.5f;

                // Jaw / teeth block: rounded rectangle covering x in [-20, 20], y in [8, 44].
                float dJaw = RoundedBoxSdf(x, y - 26f, 20.5f, 18.5f, 6.5f);

                // Smooth union of cranium, cheeks, and jaw.
                float skull = SmoothMin(dCranium, dCheek, 6.0f);
                skull = SmoothMin(skull, dJaw, 5.0f);

                // Cutout 1: Fierce angled eye sockets (tilted slightly inward toward nose bridge).
                float ex = ax - 15.0f;
                float ey = y + 5.0f;
                // Rotate by ~14 deg so inner brow angles downward menacingly.
                const float c = 0.970f;
                const float s = 0.242f;
                float erx = ex * c - ey * s;
                float ery = ex * s + ey * c;
                float dEye = EllipseSdf(erx, ery, 10.6f, 8.4f);

                // Cutout 2: Inverted triangle nasal cavity centered at (0, +11).
                float nT = Math.Clamp((y - 3.5f) / 14.5f, 0f, 1f);
                float dNose = MathF.Max(MathF.Max(3.5f - y, y - 18.0f), (ax - nT * 6.8f) * 0.88f);

                // Cutout 3: Three vertical jaw teeth slits at x = -9.5, 0, +9.5 (y in [27, 46]).
                float dToothCenter = RoundedBoxSdf(x, y - 37f, 2.4f, 10.5f, 1.5f);
                float dToothSide = RoundedBoxSdf(ax - 10.0f, y - 37f, 2.4f, 10.5f, 1.5f);
                float dTeeth = MathF.Min(dToothCenter, dToothSide);

                float cutouts = MathF.Min(MathF.Min(dEye, dNose), dTeeth);
                return MathF.Max(skull, -cutouts);
            });

        _texturesBaked = true;
    }

    private static float CapsuleSdf(float px, float py, float ax, float ay, float bx, float by, float r)
    {
        float pax = px - ax;
        float pay = py - ay;
        float bax = bx - ax;
        float bay = by - ay;
        float denom = bax * bax + bay * bay;
        float h = denom > 1e-6f ? Math.Clamp((pax * bax + pay * bay) / denom, 0f, 1f) : 0f;
        float dx = pax - bax * h;
        float dy = pay - bay * h;
        return MathF.Sqrt(dx * dx + dy * dy) - r;
    }

    private static float EllipseSdf(float x, float y, float rx, float ry)
    {
        float nx = x / rx;
        float ny = y / ry;
        float k0 = MathF.Sqrt(nx * nx + ny * ny);
        if (k0 < 1e-6f) { return -MathF.Min(rx, ry); }
        float k1 = MathF.Sqrt((nx / rx) * (nx / rx) + (ny / ry) * (ny / ry));
        return k0 * (k0 - 1.0f) / k1;
    }

    private static float RoundedBoxSdf(float x, float y, float halfW, float halfH, float r)
    {
        float qx = MathF.Abs(x) - (halfW - r);
        float qy = MathF.Abs(y) - (halfH - r);
        float ox = MathF.Max(qx, 0f);
        float oy = MathF.Max(qy, 0f);
        return MathF.Sqrt(ox * ox + oy * oy) + MathF.Min(MathF.Max(qx, qy), 0f) - r;
    }

    private static float SmoothMin(float a, float b, float k)
    {
        float h = MathF.Max(k - MathF.Abs(a - b), 0f) / k;
        return MathF.Min(a, b) - h * h * k * 0.25f;
    }

    private static void BakeSdfPair(
        GraphicsDevice device,
        int size,
        float shadowExpand,
        out Texture2D shadowTex,
        out Texture2D coreTex,
        Func<float, float, float> sdf)
    {
        Color[] shadowPixels = new Color[size * size];
        Color[] corePixels = new Color[size * size];
        float half = size * 0.5f;

        // 4x4 stratified supersampling per texel for silk-smooth anti-aliased edges.
        const int ss = 4;
        const float invSs = 1f / ss;
        const float invSamples = 1f / (ss * ss);

        for (int py = 0; py < size; py++)
        {
            int row = py * size;
            for (int px = 0; px < size; px++)
            {
                float coreCov = 0f;
                float shadowCov = 0f;

                for (int sy = 0; sy < ss; sy++)
                {
                    float y = (py + (sy + 0.5f) * invSs) - half;
                    for (int sx = 0; sx < ss; sx++)
                    {
                        float x = (px + (sx + 0.5f) * invSs) - half;
                        float d = sdf(x, y);
                        if (d <= 0f)
                        {
                            coreCov += 1f;
                            shadowCov += 1f;
                        }
                        else if (d < shadowExpand)
                        {
                            float t = 1f - d / shadowExpand;
                            shadowCov += t * t;
                        }
                    }
                }

                coreCov *= invSamples;
                shadowCov *= invSamples;

                byte cA = (byte)Math.Clamp((int)MathF.Round(coreCov * 255f), 0, 255);
                byte sA = (byte)Math.Clamp((int)MathF.Round(shadowCov * 255f), 0, 255);

                // Premultiplied white texels so Color tint * alpha renders cleanly under MonoGame AlphaBlend.
                corePixels[row + px] = new Color(cA, cA, cA, cA);
                shadowPixels[row + px] = new Color(sA, sA, sA, sA);
            }
        }

        shadowTex = new Texture2D(device, size, size, mipmap: false, SurfaceFormat.Color);
        shadowTex.SetData(shadowPixels);

        coreTex = new Texture2D(device, size, size, mipmap: false, SurfaceFormat.Color);
        coreTex.SetData(corePixels);
    }
}

[HarmonyPatch(typeof(GUI), nameof(GUI.Draw), [typeof(Camera), typeof(SpriteBatch)])]
internal static class DeepHitmarkerGuiPatch
{
    private static void Postfix(Camera cam, SpriteBatch spriteBatch) => HitmarkerHud.Draw(cam, spriteBatch);
}
