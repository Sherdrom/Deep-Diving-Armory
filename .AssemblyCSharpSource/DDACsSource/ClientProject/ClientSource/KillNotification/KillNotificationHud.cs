using Barotrauma.Items.Components;
using Microsoft.Xna.Framework.Graphics;

namespace KillNotification;

/// <summary>
/// Minimalist, borderless FPS-style kill feed HUD drawn in the upper-right viewport corner:
///   - zero box borders or background panels; crisp dark drop-shadow for legibility on any backdrop;
///   - renders each weapon's side-profile Sprite baked into a supersampled crisp white silhouette;
///   - appends a vivid red headshot crosshair-skull emblem immediately after the weapon icon on headshots;
///   - smooth EaseOutCubic slide-in, spring-damped vertical reflow, and EaseInQuad fade-out;
///   - preserves original deep_player_death / deep_player_kill sound effects and the
///     PluginSettings "KillNotification" toggle.
/// </summary>
internal static class KillNotificationHud
{
    private const float NotificationDuration = 4.6f;
    private const float SlideInDuration = 0.22f;
    private const float FadeOutDuration = 0.55f;
    private const float StreakWindowSeconds = 8.0f;
    private const double TeamDeathSoundCooldownSeconds = 1.0;
    private const int MaxVisibleEntries = 7;
    private const int MaxTextCacheSize = 256;
    private const int MaxWeaponIconCacheSize = 128;

    // Supersampled bake dimensions for crisp white weapon silhouettes (no mipmap shimmer).
    private const int WeaponBakeMaxW = 192;
    private const int WeaponBakeMaxH = 56;
    private const int TurretBakeMaxDim = 128;
    private const int HeadshotIconTexSize = 64;

    // Typography & accent colors (clean borderless FPS palette)
    private static readonly Color NameSelfColor = new(96, 248, 192);
    private static readonly Color NameTeamColor = new(126, 232, 152);
    private static readonly Color NameVictimAlert = new(255, 86, 96);
    private static readonly Color NameNeutralBright = new(238, 244, 250);
    private static readonly Color NameVictimNormal = new(236, 242, 248);
    private static readonly Color ChevronColor = new(230, 236, 242);

    private static readonly Color Streak2Color = new(255, 212, 102);
    private static readonly Color Streak3Color = new(255, 159, 67);
    private static readonly Color Streak4PlusColor = new(255, 78, 88);

    // Pre-allocated common streak labels to guarantee zero string allocation per Draw frame.
    private static readonly string[] CachedStreakLabels = ["", "", "×2", "×3", "×4", "×5", "×6", "×7", "×8", "×9"];

    private sealed class CachedWeaponIcon
    {
        internal Texture2D? WhiteTexture;
        internal int Width;
        internal int Height;
        internal bool BakedAttempted;
    }

    private enum IconSourceKind : byte
    {
        Standard,
        Affliction,
        Turret,
        WearableRegion,
    }

    private readonly record struct PrefabIconMeta(IconSourceKind Kind, string TexturePath, Rectangle SourceRect);

    private sealed class KillEntry
    {
        internal ushort VictimId;
        internal WeakReference<Character>? VictimRef;
        internal string KillerName = string.Empty;
        internal string VictimName = string.Empty;
        internal Identifier IconCacheId;
        internal Sprite? IconSprite;
        internal CachedWeaponIcon? ResolvedIcon;
        internal IconSourceKind IconKind;
        internal string CauseLabel = string.Empty;
        internal KillFeedCategory Category;
        internal bool IsHeadshot;
        internal bool HasKiller;
        internal int StreakCount;
        internal string StreakText = string.Empty;

        internal float Age;
        internal float Duration = NotificationDuration;
        internal float CurrentY;
        internal bool HasY;
        internal double CreatedTime;
        internal bool SoundPlayed;

        internal bool MatchesVictim(ushort victimId, Character? victim)
        {
            if (VictimId != victimId) { return false; }
            if (victim is not null && VictimRef is not null && VictimRef.TryGetTarget(out Character? prev))
            {
                return ReferenceEquals(prev, victim);
            }
            return true;
        }
    }

    private static readonly List<KillEntry> Entries = new();
    private static readonly Dictionary<string, Vector2> TextSizeCache = new(StringComparer.Ordinal);
    private static readonly Dictionary<string, Vector2> SmallTextSizeCache = new(StringComparer.Ordinal);
    private static readonly Dictionary<Identifier, CachedWeaponIcon> WeaponIconCache = new();
    private static readonly FieldInfo? GuiUpdateListField = AccessTools.Field(typeof(GUI), "updateList");

    private static List<GUIComponent>? _cachedGuiUpdateList;
    private static bool _guiUpdateListResolved;
    private static Texture2D? _headshotIconTex;
    private static GameSession? _lastSession;
    private static int _selfStreak;
    private static double _lastSelfKillTime;
    private static double _lastTeamDeathSoundTime = -TeamDeathSoundCooldownSeconds;

    // Cached settings & dynamic top-right button offset to keep Update/Draw hot paths near-zero cost.
    internal static bool IsEnabledCached { get; private set; } = true;
    private static double _lastSettingsPollTime;
    private static double _lastTopStartScanTime;
    private static int _lastTopStartScreenW;
    private static float _lastTopStartUiScale;
    private static bool _lastTopStartMp;
    private static float _cachedTopStart;

    internal static void ClearRound()
    {
        Entries.Clear();
        TextSizeCache.Clear();
        SmallTextSizeCache.Clear();
        _selfStreak = 0;
        _lastSelfKillTime = 0.0;
        _lastTeamDeathSoundTime = -TeamDeathSoundCooldownSeconds;
        _lastTopStartScanTime = 0.0;
    }

    internal static void DisposeGraphics()
    {
        ClearRound();
        DisposeWeaponIconCache();
        PrefabIconMetaCache.Clear();
        _headshotIconTex?.Dispose();
        _headshotIconTex = null;
        _lastSession = null;
        _cachedGuiUpdateList = null;
        _guiUpdateListResolved = false;
        _lastSettingsPollTime = 0.0;
        IsEnabledCached = true;
    }

    private static void DisposeWeaponIconCache()
    {
        foreach (CachedWeaponIcon cached in WeaponIconCache.Values)
        {
            cached.WhiteTexture?.Dispose();
            cached.WhiteTexture = null;
        }
        WeaponIconCache.Clear();
    }

    internal static void OnLocalDeath(Character victim, Character? killer, KillFeedPacket packet)
    {
        AddOrMergeEntry(victim, killer, packet, isAuthoritative: !GameMain.IsMultiplayer);
    }

    internal static void OnAuthoritativePacket(KillFeedPacket packet)
    {
        Character? victim = Entity.FindEntityByID(packet.VictimId) as Character;
        Character? killer = packet.KillerId != Entity.NullEntityID
            ? Entity.FindEntityByID(packet.KillerId) as Character
            : null;
        AddOrMergeEntry(victim, killer, packet, isAuthoritative: true);
    }

    private static void AddOrMergeEntry(Character? victim, Character? killer, KillFeedPacket packet, bool isAuthoritative)
    {
        if (victim is null && packet.VictimId == Entity.NullEntityID) { return; }

        // Synchronize session tracking before inserting so a death on frame 1 of a new session
        // is never wiped by the subsequent Update() session-change check.
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, _lastSession))
        {
            _lastSession = session;
            KillNotificationSync.ClearRound();
        }

        double now = Timing.TotalTime;
        KillFeedCategory category = ResolveCategory(victim, killer);
        bool hasKiller = killer is not null && !ReferenceEquals(killer, victim);
        string killerName = hasKiller ? Truncate(GetCharacterName(killer), 22) : string.Empty;
        string victimName = Truncate(GetCharacterName(victim), 22);

        ResolveWeaponOrCause(packet, out Identifier iconCacheId, out Sprite? iconSprite, out IconSourceKind iconKind, out string causeLabel);

        // Merge with an existing entry for the same victim within 1.5s (deduplicates local kill
        // + authoritative server packet in multiplayer while upgrading weapon/headshot details).
        // VictimRef ensures a newly spawned character reusing the same ushort ID is never swallowed.
        for (int i = Entries.Count - 1; i >= 0; i--)
        {
            KillEntry existing = Entries[i];
            if (existing.MatchesVictim(packet.VictimId, victim) && now - existing.CreatedTime <= 1.5)
            {
                if (isAuthoritative || (!existing.HasKiller && hasKiller))
                {
                    if (hasKiller)
                    {
                        existing.HasKiller = true;
                        existing.KillerName = killerName;
                    }
                    if (iconSprite is not null && (iconKind != IconSourceKind.Affliction || existing.IconSprite is null || existing.IconKind == IconSourceKind.Affliction))
                    {
                        existing.IconCacheId = iconCacheId;
                        existing.IconSprite = iconSprite;
                        existing.ResolvedIcon = null;
                        existing.IconKind = iconKind;
                    }
                    if (!string.IsNullOrEmpty(causeLabel))
                    {
                        existing.CauseLabel = causeLabel;
                    }
                    if (packet.IsHeadshot && existing.HasKiller) { existing.IsHeadshot = true; }

                    KillFeedCategory prevCat = existing.Category;
                    existing.Category = category;
                    if (!existing.SoundPlayed || (prevCat != KillFeedCategory.SelfKill && category == KillFeedCategory.SelfKill))
                    {
                        PlayCategorySound(category, existing.IsHeadshot);
                        existing.SoundPlayed = true;
                    }
                    if (category == KillFeedCategory.SelfKill && existing.StreakCount == 0)
                    {
                        existing.StreakCount = BumpSelfStreak(now);
                        existing.StreakText = FormatStreakText(existing.StreakCount);
                    }
                }
                return;
            }
        }

        int streak = category == KillFeedCategory.SelfKill ? BumpSelfStreak(now) : 0;

        var entry = new KillEntry
        {
            VictimId = packet.VictimId,
            VictimRef = victim is not null ? new WeakReference<Character>(victim) : null,
            KillerName = killerName,
            VictimName = victimName,
            IconCacheId = iconCacheId,
            IconSprite = iconSprite,
            IconKind = iconKind,
            CauseLabel = causeLabel,
            Category = category,
            IsHeadshot = packet.IsHeadshot && hasKiller,
            HasKiller = hasKiller,
            StreakCount = streak,
            StreakText = FormatStreakText(streak),
            Age = 0f,
            Duration = category is KillFeedCategory.SelfKill or KillFeedCategory.TeamDeath
                ? NotificationDuration + 0.6f
                : NotificationDuration,
            CreatedTime = now,
            SoundPlayed = true,
        };

        // Insert newest at the top of the feed and enforce visible cap immediately (no hidden overflow entries).
        Entries.Insert(0, entry);
        PlayCategorySound(category, entry.IsHeadshot);

        if (Entries.Count > MaxVisibleEntries)
        {
            Entries.RemoveRange(MaxVisibleEntries, Entries.Count - MaxVisibleEntries);
        }
    }

    private static string FormatStreakText(int streak)
    {
        if (streak < 2) { return string.Empty; }
        return streak < CachedStreakLabels.Length ? CachedStreakLabels[streak] : $"×{streak}";
    }

    private static int BumpSelfStreak(double now)
    {
        if (now - _lastSelfKillTime <= StreakWindowSeconds)
        {
            _selfStreak++;
        }
        else
        {
            _selfStreak = 1;
        }
        _lastSelfKillTime = now;
        return _selfStreak >= 2 ? _selfStreak : 0;
    }

    private static void PlayCategorySound(KillFeedCategory category, bool isHeadshot)
    {
        if (category == KillFeedCategory.TeamDeath)
        {
            double now = Timing.TotalTime;
            // 冷却时间 + IsPlaying 双重保护：防止多名玩家同时死亡时叠加播放，且不持有 SoundChannel 静态引用。
            if (now - _lastTeamDeathSoundTime < TeamDeathSoundCooldownSeconds) { return; }
            if (SoundPlayer.GetSound("deep_player_death") is { } deathSound && !deathSound.IsPlaying())
            {
                deathSound.Play();
                _lastTeamDeathSoundTime = now;
            }
        }
        else if (category == KillFeedCategory.SelfKill)
        {
            if (isHeadshot && SoundPlayer.GetSound("deep_player_kill_head") is { } headSound)
            {
                headSound.Play();
            }
            else
            {
                SoundPlayer.GetSound("deep_player_kill")?.Play();
            }
        }
    }

    internal static void Update(float deltaTime)
    {
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, _lastSession))
        {
            _lastSession = session;
            KillNotificationSync.ClearRound();
            return;
        }

        double now = Timing.TotalTime;
        if (now - _lastSettingsPollTime >= 0.25 || _lastSettingsPollTime == 0.0)
        {
            _lastSettingsPollTime = now;
            IsEnabledCached = DeepDivingArmory.PluginSettings.GetBool("KillNotification", true);
        }

        if (!IsEnabledCached)
        {
            if (Entries.Count > 0) { Entries.Clear(); }
            return;
        }

        if (Entries.Count == 0) { return; }

        float dt = Math.Clamp(deltaTime, 0f, 0.1f);
        for (int i = Entries.Count - 1; i >= 0; i--)
        {
            KillEntry entry = Entries[i];
            entry.Age += dt;
            if (entry.Age >= entry.Duration)
            {
                Entries.RemoveAt(i);
            }
        }
    }

    internal static void Draw(SpriteBatch spriteBatch)
    {
        if (spriteBatch is null || Entries.Count == 0 || !IsEnabledCached) { return; }
        if (GUI.DisableHUD || Screen.Selected != GameMain.GameScreen) { return; }

        int screenWidth = GameMain.GraphicsWidth;
        int screenHeight = GameMain.GraphicsHeight;
        if (screenWidth <= 0 || screenHeight <= 0) { return; }

        GraphicsDevice device = spriteBatch.GraphicsDevice;
        EnsureHeadshotTexture(device);

        ScalableFont? mainFont = GUIStyle.Font?.Value ?? GUIStyle.SmallFont?.Value;
        ScalableFont? smallFont = GUIStyle.SmallFont?.Value ?? mainFont;
        if (mainFont is null || smallFont is null) { return; }

        float uiScale = Math.Clamp(GUI.Scale > 0f ? GUI.Scale : 1f, 0.75f, 1.5f);
        float textScale = 0.96f * uiScale;
        float smallScale = 0.84f * uiScale;

        int uiWidth = GUI.UIWidth > 0 ? GUI.UIWidth : screenWidth;
        float rightAnchor = screenWidth - Math.Max(0, (screenWidth - uiWidth) * 0.5f) - 16f * uiScale;
        // Sit flush at the top edge by default; automatically shift below any visible top-right HUD buttons.
        float topStart = ComputeDynamicTopStart(screenWidth, uiScale);

        float rowHeight = MathF.Round(28f * uiScale);
        float rowGap = MathF.Round(5f * uiScale);
        float elemGap = MathF.Round(10f * uiScale);
        float weaponMaxH = MathF.Round(22f * uiScale);
        float weaponMaxW = MathF.Round(86f * uiScale);
        float turretMaxH = MathF.Round(30f * uiScale);
        float headshotSize = MathF.Round(24f * uiScale);

        float targetY = topStart;
        float lerpFactor = 1f - MathF.Exp(-18f * (float)Timing.Step);

        int drawCount = Math.Min(Entries.Count, MaxVisibleEntries);
        for (int i = 0; i < drawCount; i++)
        {
            KillEntry entry = Entries[i];
            if (!entry.HasY)
            {
                entry.CurrentY = targetY - 6f * uiScale;
                entry.HasY = true;
            }
            else
            {
                entry.CurrentY += (targetY - entry.CurrentY) * lerpFactor;
            }

            if (entry.CurrentY > screenHeight - 60f) { break; }

            // Entrance / exit animation curves.
            float slideInT = Math.Clamp(entry.Age / SlideInDuration, 0f, 1f);
            float easeIn = 1f - MathF.Pow(1f - slideInT, 3f); // EaseOutCubic

            float remaining = MathF.Max(0f, entry.Duration - entry.Age);
            float fadeOutT = remaining < FadeOutDuration ? Math.Clamp(remaining / FadeOutDuration, 0f, 1f) : 1f;
            float fadeAlpha = slideInT < 1f ? easeIn : fadeOutT * fadeOutT; // EaseInQuad on exit

            float slideOffsetX = (1f - easeIn) * 40f * uiScale + (1f - fadeOutT) * 16f * uiScale;

            // Measure row elements (zero string allocations per frame).
            string streakText = entry.StreakText;
            Vector2 streakSize = streakText.Length > 0 ? MeasureCached(smallFont, SmallTextSizeCache, streakText) * smallScale : Vector2.Zero;

            Vector2 killerSize = entry.HasKiller ? MeasureCached(mainFont, TextSizeCache, entry.KillerName) * textScale : Vector2.Zero;
            Vector2 victimSize = MeasureCached(mainFont, TextSizeCache, entry.VictimName) * textScale;

            // Resolve weapon white silhouette or affliction monochrome icon (or fallback sprite).
            Texture2D? bakedIconTex = null;
            Sprite? fallbackSprite = null;
            float iconDrawW = 0f;
            float iconDrawH = 0f;
            float fallbackSpriteScale = 1f;
            bool isAfflictionIcon = entry.IconKind == IconSourceKind.Affliction;
            float maxIconW = isAfflictionIcon ? weaponMaxH : weaponMaxW;
            float maxIconH = entry.IconKind == IconSourceKind.Turret ? turretMaxH : weaponMaxH;

            if (entry.IconSprite is { } spr)
            {
                CachedWeaponIcon? cached = entry.ResolvedIcon;
                if (cached is null || !cached.BakedAttempted || cached.WhiteTexture is { IsDisposed: true })
                {
                    cached = entry.IconKind switch
                    {
                        IconSourceKind.Turret => GetOrBakeTurretIcon(device, entry.IconCacheId, spr),
                        IconSourceKind.WearableRegion => GetOrBakeWearableIcon(device, entry.IconCacheId, spr),
                        IconSourceKind.Affliction => GetOrBakeMonochromeIcon(device, entry.IconCacheId, spr, preserveContrast: true),
                        _ => GetOrBakeMonochromeIcon(device, entry.IconCacheId, spr, preserveContrast: false),
                    };
                    entry.ResolvedIcon = cached;
                }
                if (cached?.WhiteTexture is { IsDisposed: false } wt && cached.Width > 0 && cached.Height > 0)
                {
                    bakedIconTex = wt;
                    float scale = MathF.Min(maxIconW / cached.Width, maxIconH / cached.Height);
                    iconDrawW = cached.Width * scale;
                    iconDrawH = cached.Height * scale;
                }
                else
                {
                    spr.EnsureLazyLoaded();
                    if (spr.Texture is { IsDisposed: false })
                    {
                        float rawW = spr.size.X > 1f ? spr.size.X : spr.SourceRect.Width;
                        float rawH = spr.size.Y > 1f ? spr.size.Y : spr.SourceRect.Height;
                        if (rawW > 1f && rawH > 1f)
                        {
                            fallbackSprite = spr;
                            fallbackSpriteScale = MathF.Min(maxIconW / rawW, maxIconH / rawH);
                            iconDrawW = rawW * fallbackSpriteScale;
                            iconDrawH = rawH * fallbackSpriteScale;
                        }
                    }
                }
            }

            bool hasMidIcon = iconDrawW > 0f;
            bool showCauseText = !hasMidIcon && !string.IsNullOrEmpty(entry.CauseLabel);
            Vector2 causeSize = showCauseText ? MeasureCached(smallFont, SmallTextSizeCache, entry.CauseLabel) * smallScale : Vector2.Zero;
            bool showFallbackChevron = !hasMidIcon && !showCauseText;
            float chevronW = showFallbackChevron ? 14f * uiScale : 0f;

            float midW = hasMidIcon ? iconDrawW : (showCauseText ? causeSize.X : chevronW);
            float hsGap = MathF.Round(6f * uiScale);

            float totalW = victimSize.X + midW + elemGap;
            if (streakSize.X > 0f) { totalW += streakSize.X + elemGap * 0.65f; }
            if (entry.HasKiller) { totalW += killerSize.X + elemGap; }
            if (entry.IsHeadshot) { totalW += hsGap + headshotSize; }

            float cursorX = MathF.Round(rightAnchor - totalW + slideOffsetX);
            float centerY = MathF.Round(entry.CurrentY + rowHeight * 0.5f);

            // 1. Optional floating multi-kill indicator (no border).
            if (streakSize.X > 0f)
            {
                Color streakCol = entry.StreakCount >= 4 ? Streak4PlusColor
                    : entry.StreakCount == 3 ? Streak3Color
                    : Streak2Color;
                DrawOutlinedString(spriteBatch, smallFont, streakText,
                    new Vector2(cursorX, centerY - streakSize.Y * 0.5f),
                    streakCol * fadeAlpha, smallScale, fadeAlpha);
                cursorX += streakSize.X + elemGap * 0.65f;
            }

            // 2. Killer name.
            if (entry.HasKiller)
            {
                Color killerCol = entry.Category switch
                {
                    KillFeedCategory.SelfKill => NameSelfColor,
                    KillFeedCategory.TeamKill => NameTeamColor,
                    _ => NameNeutralBright,
                };
                DrawOutlinedString(spriteBatch, mainFont, entry.KillerName,
                    new Vector2(cursorX, centerY - killerSize.Y * 0.5f),
                    killerCol * fadeAlpha, textScale, fadeAlpha);
                cursorX += killerSize.X + elemGap;
            }

            // Unified color for affliction icon / cause text so both always match the victim text color.
            Color causeCol = entry.Category == KillFeedCategory.TeamDeath ? NameVictimAlert : NameVictimNormal;
            Color iconTint = isAfflictionIcon ? causeCol : Color.White;

            // 3. White side-profile weapon silhouette, tinted affliction icon, or localized cause of death text.
            if (bakedIconTex is not null)
            {
                int drawX = (int)MathF.Round(cursorX);
                int drawY = (int)MathF.Round(centerY - iconDrawH * 0.5f);
                int drawW = Math.Max(1, (int)MathF.Round(iconDrawW));
                int drawH = Math.Max(1, (int)MathF.Round(iconDrawH));

                // Soft dark silhouette drop shadow for high legibility without any box border.
                spriteBatch.Draw(bakedIconTex, new Rectangle(drawX + 1, drawY + 2, drawW, drawH),
                    Color.Black * (0.72f * fadeAlpha));
                spriteBatch.Draw(bakedIconTex, new Rectangle(drawX, drawY, drawW, drawH),
                    iconTint * (0.98f * fadeAlpha));
                cursorX += iconDrawW;
            }
            else if (fallbackSprite is not null)
            {
                Vector2 iconCenter = new(cursorX + iconDrawW * 0.5f, centerY);
                Vector2 origin = fallbackSprite.size * 0.5f;
                fallbackSprite.Draw(spriteBatch, iconCenter + new Vector2(1f, 2f),
                    Color.Black * (0.72f * fadeAlpha), origin, 0f, fallbackSpriteScale);
                fallbackSprite.Draw(spriteBatch, iconCenter,
                    iconTint * (0.98f * fadeAlpha), origin, 0f, fallbackSpriteScale);
                cursorX += iconDrawW;
            }
            else if (showCauseText)
            {
                DrawOutlinedString(spriteBatch, smallFont, entry.CauseLabel,
                    new Vector2(cursorX, centerY - causeSize.Y * 0.5f),
                    causeCol * fadeAlpha, smallScale, fadeAlpha);
                cursorX += causeSize.X;
            }
            else
            {
                DrawChevron(spriteBatch, new Vector2(cursorX + chevronW * 0.5f, centerY),
                    4.5f * uiScale, ChevronColor * (0.9f * fadeAlpha), fadeAlpha);
                cursorX += chevronW;
            }

            // 4. Red headshot emblem immediately after the white weapon silhouette.
            if (entry.IsHeadshot)
            {
                cursorX += hsGap;
                if (_headshotIconTex is { IsDisposed: false })
                {
                    int hsX = (int)MathF.Round(cursorX);
                    int hsY = (int)MathF.Round(centerY - headshotSize * 0.5f);
                    int hsDim = Math.Max(1, (int)MathF.Round(headshotSize));
                    spriteBatch.Draw(_headshotIconTex, new Rectangle(hsX + 1, hsY + 1, hsDim, hsDim),
                        Color.Black * (0.55f * fadeAlpha));
                    spriteBatch.Draw(_headshotIconTex, new Rectangle(hsX, hsY, hsDim, hsDim),
                        Color.White * fadeAlpha);
                }
                cursorX += headshotSize;
            }

            cursorX += elemGap;

            // 5. Victim name.
            Color victimCol = entry.Category == KillFeedCategory.TeamDeath ? NameVictimAlert : NameVictimNormal;
            DrawOutlinedString(spriteBatch, mainFont, entry.VictimName,
                new Vector2(cursorX, centerY - victimSize.Y * 0.5f),
                victimCol * fadeAlpha, textScale, fadeAlpha);

            targetY += rowHeight + rowGap;
        }
    }

    private static float ComputeDynamicTopStart(int screenWidth, float uiScale)
    {
        double now = Timing.TotalTime;
        bool isMp = GameMain.IsMultiplayer;
        if (_lastTopStartScanTime > 0.0 &&
            now - _lastTopStartScanTime < 0.20 &&
            _lastTopStartScreenW == screenWidth &&
            MathF.Abs(_lastTopStartUiScale - uiScale) < 0.001f &&
            _lastTopStartMp == isMp)
        {
            return _cachedTopStart;
        }

        float baseTop = MathF.Round(6f * uiScale);
        float buttonGap = MathF.Round(6f * uiScale);
        float topStart = baseTop;
        int rightZoneLeft = (int)(screenWidth - MathF.Min(screenWidth * 0.45f, 520f * uiScale));
        int maxAvoidY = (int)(160f * uiScale);

        void ConsiderComponent(GUIComponent? comp)
        {
            if (comp is null || !IsHierarchyVisible(comp)) { return; }
            Rectangle rect = comp.Rect;
            if (rect.Width <= 4 || rect.Height <= 4) { return; }
            if (rect.Width >= screenWidth * 0.55f) { return; }
            if (rect.Right <= rightZoneLeft || rect.Top >= maxAvoidY || rect.Bottom <= 0) { return; }

            float below = rect.Bottom + buttonGap;
            if (below > topStart) { topStart = below; }
        }

        // 1. Multiplayer top-right button bar (Server Log, End Round vote, Follow Sub, etc.).
        if (GameMain.Client is { } client)
        {
            ConsiderComponent(client.EndVoteTickBox);
            ConsiderComponent(client.ShowLogButton);
            if (client.IsFollowSubTickBoxVisible)
            {
                ConsiderComponent(client.FollowSubTickBox);
            }
            if (client.EndVoteTickBox?.Parent?.RectTransform is { } buttonBarRt)
            {
                int childCount = buttonBarRt.CountChildren;
                for (int i = 0; i < childCount; i++)
                {
                    ConsiderComponent(buttonBarRt.GetChild(i)?.GUIComponent);
                }
            }
        }

        // 2. Campaign top buttons (only pushes down if positioned in the right-side kill feed zone).
        if (GameMain.GameSession?.Campaign is { } campaign)
        {
            ConsiderComponent(campaign.EndRoundButton);
            ConsiderComponent(campaign.ReadyCheckButton);
        }

        // 3. Any other visible top-right button/tickbox registered in GUI.updateList (e.g. mod buttons).
        if (!_guiUpdateListResolved)
        {
            _cachedGuiUpdateList = GuiUpdateListField?.GetValue(null) as List<GUIComponent>;
            _guiUpdateListResolved = true;
        }
        if (_cachedGuiUpdateList is { } updateList)
        {
            for (int i = 0; i < updateList.Count; i++)
            {
                GUIComponent c = updateList[i];
                if (c is GUIButton or GUITickBox)
                {
                    ConsiderComponent(c);
                }
            }
        }

        _lastTopStartScanTime = now;
        _lastTopStartScreenW = screenWidth;
        _lastTopStartUiScale = uiScale;
        _lastTopStartMp = isMp;
        _cachedTopStart = MathF.Round(topStart);
        return _cachedTopStart;
    }

    private static bool IsHierarchyVisible(GUIComponent component)
    {
        GUIComponent? cur = component;
        while (cur is not null)
        {
            if (!cur.Visible) { return false; }
            cur = cur.Parent;
        }
        return true;
    }

    private static void DrawOutlinedString(
        SpriteBatch sb, ScalableFont font, string text, Vector2 pos, Color color, float scale, float alpha)
    {
        Vector2 rounded = new(MathF.Round(pos.X), MathF.Round(pos.Y));
        // Clean 2-pass drop shadow (60% fewer DrawString calls than 5-pass outline, sharper on small CJK glyphs).
        font.DrawString(sb, text, rounded + new Vector2(1.4f, 1.4f), Color.Black * (0.88f * alpha),
            rotation: 0f, origin: Vector2.Zero, scale: scale, se: SpriteEffects.None, layerDepth: 0f);
        font.DrawString(sb, text, rounded, color,
            rotation: 0f, origin: Vector2.Zero, scale: scale, se: SpriteEffects.None, layerDepth: 0f);
    }

    private static void DrawChevron(SpriteBatch sb, Vector2 center, float size, Color color, float alpha)
    {
        Vector2 shadowOffset = new(1f, 1.5f);
        Vector2 top = new(center.X - size * 0.5f, center.Y - size);
        Vector2 tip = new(center.X + size * 0.6f, center.Y);
        Vector2 bot = new(center.X - size * 0.5f, center.Y + size);
        Color shadow = Color.Black * (0.72f * alpha);
        GUI.DrawLine(sb, top + shadowOffset, tip + shadowOffset, shadow, width: 1.8f);
        GUI.DrawLine(sb, bot + shadowOffset, tip + shadowOffset, shadow, width: 1.8f);
        GUI.DrawLine(sb, top, tip, color, width: 1.6f);
        GUI.DrawLine(sb, bot, tip, color, width: 1.6f);
    }

    /// <summary>
    /// Composites a turret's Base, Rail, and Barrel sprites in upright pose (matching in-game
    /// barrelpos/origin/depth layering) into a single white supersampled silhouette texture.
    /// </summary>
    private static CachedWeaponIcon? GetOrBakeTurretIcon(
        GraphicsDevice device, Identifier cacheId, Sprite fallbackBaseSprite)
    {
        if (cacheId.IsEmpty) { return null; }

        if (TryGetReadyCachedIcon(cacheId, out CachedWeaponIcon? cached))
        {
            return cached;
        }

        Turret? turret = FindLoadedTurret(cacheId);
        if (turret?.Item?.Sprite is not { } baseSprite)
        {
            return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
        }

        var layers = new List<(Sprite Sprite, float DrawX, float DrawY, float Depth)>(4)
        {
            (baseSprite, 0f, 0f, baseSprite.Depth),
        };
        Vector2 anchor = turret.BarrelPos;
        if (turret.RailSprite is { } rail)
        {
            layers.Add((rail, anchor.X - rail.Origin.X, anchor.Y - rail.Origin.Y, rail.Depth));
        }
        if (turret.BarrelSprite is { } barrel)
        {
            layers.Add((barrel, anchor.X - barrel.Origin.X, anchor.Y - barrel.Origin.Y, barrel.Depth));
        }
        else if (turret.SpinningBarrelSprites is { Count: > 0 } spinning && spinning[0] is { } firstBarrel)
        {
            layers.Add((firstBarrel, anchor.X - firstBarrel.Origin.X, anchor.Y - firstBarrel.Origin.Y, firstBarrel.Depth));
        }

        if (layers.Count <= 1)
        {
            return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
        }

        cached ??= CreateIconCacheEntry(cacheId);

        try
        {
            // Back-to-front painter order: larger Barotrauma depth draws first.
            layers.Sort(static (a, b) => b.Depth.CompareTo(a.Depth));

            var loadedLayers = new List<(Rectangle SrcRect, Color[] Pixels, int DrawX, int DrawY, int CropMinX, int CropMinY, int CropMaxX, int CropMaxY)>(layers.Count);
            int minX = int.MaxValue, minY = int.MaxValue, maxX = int.MinValue, maxY = int.MinValue;

            foreach (var layer in layers)
            {
                layer.Sprite.EnsureLazyLoaded();
                Texture2D? tex = layer.Sprite.Texture;
                if (tex is null || tex.IsDisposed || tex.Format != SurfaceFormat.Color) { continue; }
                Rectangle origRect = layer.Sprite.SourceRect;
                Rectangle srcRect = Rectangle.Intersect(origRect, tex.Bounds);
                if (srcRect.Width <= 0 || srcRect.Height <= 0) { continue; }

                Color[] pixels = new Color[srcRect.Width * srcRect.Height];
                tex.GetData(0, srcRect, pixels, 0, pixels.Length);

                // Find tight opaque bounds per layer directly, avoiding full-canvas intermediate buffers.
                int lx0 = srcRect.Width, ly0 = srcRect.Height, lx1 = -1, ly1 = -1;
                for (int y = 0; y < srcRect.Height; y++)
                {
                    int row = y * srcRect.Width;
                    for (int x = 0; x < srcRect.Width; x++)
                    {
                        if (pixels[row + x].A > 10)
                        {
                            if (x < lx0) { lx0 = x; }
                            if (x > lx1) { lx1 = x; }
                            if (y < ly0) { ly0 = y; }
                            if (y > ly1) { ly1 = y; }
                        }
                    }
                }
                if (lx1 < lx0 || ly1 < ly0) { continue; }

                int dx = (int)MathF.Round(layer.DrawX) + (srcRect.X - origRect.X);
                int dy = (int)MathF.Round(layer.DrawY) + (srcRect.Y - origRect.Y);
                loadedLayers.Add((srcRect, pixels, dx, dy, lx0, ly0, lx1, ly1));

                int worldMinX = dx + lx0;
                int worldMinY = dy + ly0;
                int worldMaxX = dx + lx1 + 1;
                int worldMaxY = dy + ly1 + 1;
                if (worldMinX < minX) { minX = worldMinX; }
                if (worldMinY < minY) { minY = worldMinY; }
                if (worldMaxX > maxX) { maxX = worldMaxX; }
                if (worldMaxY > maxY) { maxY = worldMaxY; }
            }

            if (loadedLayers.Count == 0 || maxX <= minX || maxY <= minY)
            {
                return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
            }

            int cropW = maxX - minX;
            int cropH = maxY - minY;
            if (cropW > 2048 || cropH > 2048)
            {
                return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
            }

            // Directly composite + area-downsample into the final target buffer (zero LOH float/Color canvas).
            float bakeScale = MathF.Min(1f, MathF.Min((float)TurretBakeMaxDim / cropW, (float)TurretBakeMaxDim / cropH));
            int dstW = Math.Max(1, (int)MathF.Round(cropW * bakeScale));
            int dstH = Math.Max(1, (int)MathF.Round(cropH * bakeScale));
            Color[] dstPixels = new Color[dstW * dstH];
            float invScaleX = (float)cropW / dstW;
            float invScaleY = (float)cropH / dstH;

            for (int dy = 0; dy < dstH; dy++)
            {
                int wy0 = minY + (int)MathF.Floor(dy * invScaleY);
                int wy1 = Math.Min(maxY, minY + Math.Max((int)MathF.Ceiling((dy + 1) * invScaleY), wy0 - minY + 1));

                for (int dx = 0; dx < dstW; dx++)
                {
                    int wx0 = minX + (int)MathF.Floor(dx * invScaleX);
                    int wx1 = Math.Min(maxX, minX + Math.Max((int)MathF.Ceiling((dx + 1) * invScaleX), wx0 - minX + 1));

                    float sumA = 0f;
                    float sumLumaWeighted = 0f;
                    int sampleCount = 0;

                    for (int wy = wy0; wy < wy1; wy++)
                    {
                        for (int wx = wx0; wx < wx1; wx++)
                        {
                            sampleCount++;
                            float cr = 0f, cg = 0f, cb = 0f, ca = 0f;
                            for (int li = 0; li < loadedLayers.Count; li++)
                            {
                                var layer = loadedLayers[li];
                                int sx = wx - layer.DrawX;
                                int sy = wy - layer.DrawY;
                                if (sx < layer.CropMinX || sx > layer.CropMaxX || sy < layer.CropMinY || sy > layer.CropMaxY) { continue; }
                                Color p = layer.Pixels[sy * layer.SrcRect.Width + sx];
                                if (p.A == 0) { continue; }
                                float sa = p.A / 255f;
                                float invSa = 1f - sa;
                                cr = p.R / 255f + cr * invSa;
                                cg = p.G / 255f + cg * invSa;
                                cb = p.B / 255f + cb * invSa;
                                ca = sa + ca * invSa;
                            }
                            if (ca > 0f)
                            {
                                float invCa = 1f / ca;
                                float luma = 0.299f * MathF.Min(1f, cr * invCa)
                                           + 0.587f * MathF.Min(1f, cg * invCa)
                                           + 0.114f * MathF.Min(1f, cb * invCa);
                                sumA += ca;
                                sumLumaWeighted += luma * ca;
                            }
                        }
                    }

                    if (sampleCount == 0 || sumA <= 0.001f)
                    {
                        dstPixels[dy * dstW + dx] = Color.Transparent;
                        continue;
                    }

                    float avgA = Math.Clamp(sumA / sampleCount, 0f, 1f);
                    float avgLuma = Math.Clamp(sumLumaWeighted / sumA, 0f, 1f);
                    float level = 0.84f + 0.16f * avgLuma;
                    byte aByte = (byte)MathF.Round(avgA * 255f);
                    byte rgbByte = (byte)MathF.Round(level * avgA * 255f);
                    dstPixels[dy * dstW + dx] = new Color(rgbByte, rgbByte, rgbByte, aByte);
                }
            }

            cached.BakedAttempted = true;
            var bakedTex = new Texture2D(device, dstW, dstH);
            bakedTex.SetData(dstPixels);
            cached.WhiteTexture = bakedTex;
            cached.Width = dstW;
            cached.Height = dstH;
        }
        catch
        {
            cached.WhiteTexture?.Dispose();
            cached.WhiteTexture = null;
        }

        return cached;
    }

    private static Turret? FindLoadedTurret(Identifier prefabId)
    {
        for (int i = 0; i < Item.ItemList.Count; i++)
        {
            Item item = Item.ItemList[i];
            if (item.Removed || item.Prefab.Identifier != prefabId) { continue; }
            if (item.GetComponent<Turret>() is { } turret &&
                (turret.RailSprite is not null || turret.BarrelSprite is not null || turret.SpinningBarrelSprites.Count > 0))
            {
                return turret;
            }
        }
        return null;
    }

    private static void BakePixelsToMonochrome(
        GraphicsDevice device, CachedWeaponIcon cached, Color[] srcPixels, int srcW, int srcH,
        int maxBakeW, int maxBakeH, bool preserveContrast)
    {
        // Trim transparent margins so every weapon/turret/affliction icon fills the box tightly.
        int minX = srcW, minY = srcH, maxX = -1, maxY = -1;
        for (int y = 0; y < srcH; y++)
        {
            int row = y * srcW;
            for (int x = 0; x < srcW; x++)
            {
                if (srcPixels[row + x].A > 10)
                {
                    if (x < minX) { minX = x; }
                    if (x > maxX) { maxX = x; }
                    if (y < minY) { minY = y; }
                    if (y > maxY) { maxY = y; }
                }
            }
        }

        if (maxX < minX || maxY < minY) { return; }

        int cropW = maxX - minX + 1;
        int cropH = maxY - minY + 1;

        float bakeScale = MathF.Min(1f, MathF.Min((float)maxBakeW / cropW, (float)maxBakeH / cropH));
        int dstW = Math.Max(1, (int)MathF.Round(cropW * bakeScale));
        int dstH = Math.Max(1, (int)MathF.Round(cropH * bakeScale));

        Color[] dstPixels = new Color[dstW * dstH];
        float invScaleX = (float)cropW / dstW;
        float invScaleY = (float)cropH / dstH;

        for (int dy = 0; dy < dstH; dy++)
        {
            int sy0 = minY + (int)MathF.Floor(dy * invScaleY);
            int sy1 = Math.Min(maxY + 1, minY + Math.Max((int)MathF.Ceiling((dy + 1) * invScaleY), sy0 - minY + 1));

            for (int dx = 0; dx < dstW; dx++)
            {
                int sx0 = minX + (int)MathF.Floor(dx * invScaleX);
                int sx1 = Math.Min(maxX + 1, minX + Math.Max((int)MathF.Ceiling((dx + 1) * invScaleX), sx0 - minX + 1));

                float sumA = 0f;
                float sumLumaWeighted = 0f;
                int sampleCount = 0;

                for (int sy = sy0; sy < sy1; sy++)
                {
                    int row = sy * srcW;
                    for (int sx = sx0; sx < sx1; sx++)
                    {
                        Color p = srcPixels[row + sx];
                        sampleCount++;
                        if (p.A > 0)
                        {
                            float aNorm = p.A / 255f;
                            sumA += aNorm;
                            float invA = 1f / p.A;
                            float r = MathF.Min(1f, p.R * invA);
                            float g = MathF.Min(1f, p.G * invA);
                            float b = MathF.Min(1f, p.B * invA);
                            float luma = 0.299f * r + 0.587f * g + 0.114f * b;
                            sumLumaWeighted += luma * aNorm;
                        }
                    }
                }

                if (sampleCount == 0 || sumA <= 0.001f)
                {
                    dstPixels[dy * dstW + dx] = Color.Transparent;
                    continue;
                }

                float avgA = Math.Clamp(sumA / sampleCount, 0f, 1f);
                float avgLuma = Math.Clamp(sumLumaWeighted / sumA, 0f, 1f);
                // Weapons & turrets: bright luminous white silhouette (0.84..1.0); Affliction icons: preserve full
                // internal dark/light contrast (e.g. pressure gauge dial) so tinting keeps symbols razor-sharp.
                float level = preserveContrast ? avgLuma : (0.84f + 0.16f * avgLuma);
                byte aByte = (byte)MathF.Round(avgA * 255f);
                byte rgbByte = (byte)MathF.Round(level * avgA * 255f); // premultiplied for AlphaBlend
                dstPixels[dy * dstW + dx] = new Color(rgbByte, rgbByte, rgbByte, aByte);
            }
        }

        var bakedTex = new Texture2D(device, dstW, dstH);
        bakedTex.SetData(dstPixels);
        cached.WhiteTexture = bakedTex;
        cached.Width = dstW;
        cached.Height = dstH;
    }

    /// <summary>
    /// Bakes a weapon's Wearable sprite region (e.g. deep_hs3000 with &lt;DeepSpinningBarrels&gt;,
    /// where the world &lt;Sprite&gt; omits the rotating barrels) into a white silhouette.
    /// Reuses the base sprite Texture directly when both share the same atlas (zero IO / zero Sprite alloc).
    /// </summary>
    private static CachedWeaponIcon? GetOrBakeWearableIcon(
        GraphicsDevice device, Identifier cacheId, Sprite fallbackBaseSprite)
    {
        if (cacheId.IsEmpty) { return null; }

        if (TryGetReadyCachedIcon(cacheId, out CachedWeaponIcon? cached))
        {
            return cached;
        }

        if (!ItemPrefab.Prefabs.TryGet(cacheId, out ItemPrefab? prefab) || prefab is null)
        {
            return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
        }

        PrefabIconMeta meta = ResolvePrefabIconMeta(prefab);
        if (meta.Kind != IconSourceKind.WearableRegion || string.IsNullOrEmpty(meta.TexturePath) ||
            meta.SourceRect.Width <= 0 || meta.SourceRect.Height <= 0)
        {
            return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
        }

        Texture2D? ownedTex = null;
        try
        {
            fallbackBaseSprite.EnsureLazyLoaded();
            Texture2D? srcTex = null;
            if (fallbackBaseSprite.Texture is { IsDisposed: false, Format: SurfaceFormat.Color } baseTex &&
                string.Equals(NormalizeSpritePath(fallbackBaseSprite.FullPath), meta.TexturePath, StringComparison.Ordinal))
            {
                srcTex = baseTex;
            }
            else if (Barotrauma.IO.File.Exists(meta.TexturePath))
            {
                ownedTex = TextureLoader.FromFile(meta.TexturePath, compress: false);
                srcTex = ownedTex;
            }

            if (srcTex is null || srcTex.IsDisposed || srcTex.Format != SurfaceFormat.Color)
            {
                return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
            }

            Rectangle srcRect = Rectangle.Intersect(meta.SourceRect, srcTex.Bounds);
            if (srcRect.Width <= 0 || srcRect.Height <= 0)
            {
                return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
            }

            cached ??= CreateIconCacheEntry(cacheId);
            cached.BakedAttempted = true;

            Color[] srcPixels = new Color[srcRect.Width * srcRect.Height];
            srcTex.GetData(0, srcRect, srcPixels, 0, srcPixels.Length);
            BakePixelsToMonochrome(device, cached, srcPixels, srcRect.Width, srcRect.Height,
                maxBakeW: WeaponBakeMaxW,
                maxBakeH: WeaponBakeMaxH,
                preserveContrast: false);

            if (cached.WhiteTexture is not { IsDisposed: false })
            {
                cached.BakedAttempted = false;
                return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
            }
            return cached;
        }
        catch
        {
            if (cached is not null)
            {
                cached.WhiteTexture?.Dispose();
                cached.WhiteTexture = null;
                cached.BakedAttempted = false;
            }
            return GetOrBakeMonochromeIcon(device, cacheId, fallbackBaseSprite, preserveContrast: false);
        }
        finally
        {
            ownedTex?.Dispose();
        }
    }

    private static bool TryGetReadyCachedIcon(Identifier cacheId, out CachedWeaponIcon? cached)
    {
        if (WeaponIconCache.TryGetValue(cacheId, out cached))
        {
            if (cached.WhiteTexture is { IsDisposed: true })
            {
                cached.WhiteTexture = null;
                cached.BakedAttempted = false;
            }
            if (cached.BakedAttempted)
            {
                return true;
            }
        }
        return false;
    }

    private static CachedWeaponIcon CreateIconCacheEntry(Identifier cacheId)
    {
        if (WeaponIconCache.Count >= MaxWeaponIconCacheSize)
        {
            DisposeWeaponIconCache();
        }
        var entry = new CachedWeaponIcon();
        WeaponIconCache[cacheId] = entry;
        return entry;
    }

    /// <summary>
    /// Converts a weapon Sprite (high-luminance white silhouette) or an Affliction Icon
    /// (contrast-preserving monochrome mask ready for color tinting) into a tightly-cropped,
    /// area-downsampled premultiplied Texture2D. Cached once per identifier and disposed on unload.
    /// </summary>
    private static CachedWeaponIcon? GetOrBakeMonochromeIcon(
        GraphicsDevice device, Identifier cacheId, Sprite sprite, bool preserveContrast)
    {
        if (cacheId.IsEmpty) { return null; }

        if (TryGetReadyCachedIcon(cacheId, out CachedWeaponIcon? cached))
        {
            return cached;
        }
        cached ??= CreateIconCacheEntry(cacheId);

        sprite.EnsureLazyLoaded();
        Texture2D? srcTex = sprite.Texture;
        if (srcTex is null || srcTex.IsDisposed) { return cached; }

        cached.BakedAttempted = true;
        if (srcTex.Format != SurfaceFormat.Color)
        {
            return cached;
        }

        Rectangle srcRect = Rectangle.Intersect(sprite.SourceRect, srcTex.Bounds);
        if (srcRect.Width <= 0 || srcRect.Height <= 0) { return cached; }

        try
        {
            Color[] srcPixels = new Color[srcRect.Width * srcRect.Height];
            srcTex.GetData(0, srcRect, srcPixels, 0, srcPixels.Length);
            BakePixelsToMonochrome(device, cached, srcPixels, srcRect.Width, srcRect.Height,
                maxBakeW: preserveContrast ? WeaponBakeMaxH : WeaponBakeMaxW,
                maxBakeH: WeaponBakeMaxH,
                preserveContrast: preserveContrast);
        }
        catch
        {
            // Fallback gracefully to drawing the original sprite if GetData fails on an unusual texture.
            cached.WhiteTexture?.Dispose();
            cached.WhiteTexture = null;
        }

        return cached;
    }

    /// <summary>
    /// Procedurally bakes a crisp 64x64 anti-aliased FPS headshot emblem:
    /// white side-profile head silhouette with dark outline + white impact burst sparks +
    /// vivid red circular sniper crosshair overlaid across the cranium.
    /// </summary>
    private static void EnsureHeadshotTexture(GraphicsDevice device)
    {
        if (_headshotIconTex is { IsDisposed: false }) { return; }

        const int size = HeadshotIconTexSize;
        Color[] pixels = new Color[size * size];

        // 4x4 supersampling for razor-sharp anti-aliased edges when scaled down to ~22px.
        const int ss = 4;
        const float invSamples = 1f / (ss * ss);

        for (int py = 0; py < size; py++)
        {
            for (int px = 0; px < size; px++)
            {
                float accR = 0f, accG = 0f, accB = 0f, accA = 0f;

                for (int sy = 0; sy < ss; sy++)
                {
                    float y = (py + (sy + 0.5f) / ss) / size;
                    for (int sx = 0; sx < ss; sx++)
                    {
                        float x = (px + (sx + 0.5f) / ss) / size;
                        SampleHeadshotEmblem(x, y, out float sr, out float sg, out float sb, out float sa);
                        // Premultiply sample before averaging.
                        accR += sr * sa;
                        accG += sg * sa;
                        accB += sb * sa;
                        accA += sa;
                    }
                }

                float a = Math.Clamp(accA * invSamples, 0f, 1f);
                if (a <= 0.002f)
                {
                    pixels[py * size + px] = Color.Transparent;
                }
                else
                {
                    byte rb = (byte)MathF.Round(Math.Clamp(accR * invSamples, 0f, 1f) * 255f);
                    byte gb = (byte)MathF.Round(Math.Clamp(accG * invSamples, 0f, 1f) * 255f);
                    byte bb = (byte)MathF.Round(Math.Clamp(accB * invSamples, 0f, 1f) * 255f);
                    byte ab = (byte)MathF.Round(a * 255f);
                    pixels[py * size + px] = new Color(rb, gb, bb, ab);
                }
            }
        }

        _headshotIconTex = new Texture2D(device, size, size);
        _headshotIconTex.SetData(pixels);
    }

    private static void SampleHeadshotEmblem(float x, float y, out float r, out float g, out float b, out float a)
    {
        r = 0f; g = 0f; b = 0f; a = 0f;

        // 1. Clean human head side-profile facing right (CS/FPS headshot icon style).
        float dCranium = SdfEllipse(x - 0.48f, y - 0.45f, 0.27f, 0.25f);
        float dFace = SdfEllipse(x - 0.63f, y - 0.52f, 0.14f, 0.14f);
        float dNose = SdfSegment(x, y, 0.68f, 0.50f, 0.77f, 0.56f) - 0.032f;
        float dJaw = SdfEllipse(x - 0.60f, y - 0.67f, 0.13f, 0.095f);
        float dNeck = SdfSegment(x, y, 0.45f, 0.63f, 0.41f, 0.84f) - 0.105f;

        float dHead = SdfSmoothMin(dCranium, dFace, 0.05f);
        dHead = SdfSmoothMin(dHead, dNose, 0.025f);
        dHead = SdfSmoothMin(dHead, dJaw, 0.04f);
        dHead = SdfSmoothMin(dHead, dNeck, 0.045f);
        dHead = MathF.Max(dHead, y - 0.86f);

        // 2. Crisp bullet-exit splatter shards and micro droplets on upper-right of skull.
        float dSparks = 1f;
        dSparks = MathF.Min(dSparks, SdfSegment(x, y, 0.71f, 0.30f, 0.80f, 0.21f) - 0.017f);
        dSparks = MathF.Min(dSparks, SdfEllipse(x - 0.86f, y - 0.16f, 0.026f, 0.022f));
        dSparks = MathF.Min(dSparks, SdfSegment(x, y, 0.76f, 0.40f, 0.87f, 0.36f) - 0.015f);
        dSparks = MathF.Min(dSparks, SdfEllipse(x - 0.93f, y - 0.35f, 0.022f, 0.018f));
        dSparks = MathF.Min(dSparks, SdfEllipse(x - 0.85f, y - 0.49f, 0.024f, 0.019f));
        dSparks = MathF.Min(dSparks, SdfEllipse(x - 0.69f, y - 0.18f, 0.020f, 0.024f));

        float dWhiteShape = MathF.Min(dHead, dSparks);

        // Crisp dark outline around the white head silhouette & exit splatter.
        if (dWhiteShape <= 0.030f)
        {
            r = 0.05f; g = 0.06f; b = 0.08f; a = 0.92f;
        }
        if (dWhiteShape <= 0f)
        {
            r = 0.97f; g = 0.98f; b = 1.0f; a = 1.0f;
        }

        // 3. Thin, razor-sharp RED circular sniper crosshair overlaid across the cranium.
        const float cx = 0.42f;
        const float cy = 0.43f;
        const float ringRadius = 0.205f;
        const float ringHalfThick = 0.017f;

        float distCenter = MathF.Sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy));
        float dRing = MathF.Abs(distCenter - ringRadius) - ringHalfThick;

        const float tickOuter = 0.305f;
        const float lineHalfThick = 0.014f;
        float dHoriz = SdfSegment(x, y, cx - tickOuter, cy, cx + tickOuter, cy) - lineHalfThick;
        float dVert = SdfSegment(x, y, cx, cy - tickOuter, cx, cy + tickOuter) - lineHalfThick;
        float dRed = MathF.Min(dRing, MathF.Min(dHoriz, dVert));

        if (dRed <= 0.011f && dRed > 0f && a > 0.1f)
        {
            r = 0.45f; g = 0.06f; b = 0.08f; a = 0.95f;
        }
        if (dRed <= 0f)
        {
            r = 1.0f; g = 0.16f; b = 0.20f; a = 1.0f;
        }
    }

    private static float SdfSmoothMin(float a, float b, float k)
    {
        float h = Math.Clamp(0.5f + 0.5f * (b - a) / k, 0f, 1f);
        return b * (1f - h) + a * h - k * h * (1f - h);
    }

    private static float SdfEllipse(float dx, float dy, float rx, float ry)
    {
        float nx = dx / rx;
        float ny = dy / ry;
        float len = MathF.Sqrt(nx * nx + ny * ny);
        return (len - 1f) * MathF.Min(rx, ry);
    }

    private static float SdfSegment(float px, float py, float ax, float ay, float bx, float by)
    {
        float pax = px - ax, pay = py - ay;
        float bax = bx - ax, bay = by - ay;
        float denom = bax * bax + bay * bay;
        float h = denom > 1e-6f ? Math.Clamp((pax * bax + pay * bay) / denom, 0f, 1f) : 0f;
        float dx = pax - bax * h;
        float dy = pay - bay * h;
        return MathF.Sqrt(dx * dx + dy * dy);
    }

    private static Vector2 MeasureCached(ScalableFont font, Dictionary<string, Vector2> cache, string text)
    {
        if (cache.TryGetValue(text, out Vector2 cached)) { return cached; }
        if (cache.Count >= MaxTextCacheSize) { cache.Clear(); }
        Vector2 measured = font.MeasureString(text);
        cache[text] = measured;
        return measured;
    }

    private static KillFeedCategory ResolveCategory(Character? victim, Character? killer)
    {
        if (victim is not null && (victim.IsOnPlayerTeam || victim.IsPet))
        {
            return KillFeedCategory.TeamDeath;
        }
        if (killer is not null && ReferenceEquals(killer, Character.Controlled))
        {
            return KillFeedCategory.SelfKill;
        }
        if (killer is not null && killer.IsOnPlayerTeam)
        {
            return KillFeedCategory.TeamKill;
        }
        return KillFeedCategory.Neutral;
    }

    private static readonly Identifier TurretTag = new("turret");
    private static readonly Dictionary<uint, PrefabIconMeta> PrefabIconMetaCache = new();

    private static string NormalizeSpritePath(string? path)
    {
        if (string.IsNullOrWhiteSpace(path)) { return string.Empty; }
        try
        {
            return Barotrauma.IO.Path.GetFullPath(path).CleanUpPathCrossPlatform(correctFilenameCase: false);
        }
        catch
        {
            return path.CleanUpPathCrossPlatform(correctFilenameCase: false);
        }
    }

    private static PrefabIconMeta ResolvePrefabIconMeta(ItemPrefab prefab)
    {
        uint key = prefab.UintIdentifier;
        if (PrefabIconMetaCache.TryGetValue(key, out PrefabIconMeta cached)) { return cached; }

        PrefabIconMeta meta;
        ContentXElement? config = prefab.ConfigElement;
        if (prefab.Tags.Contains(TurretTag) || config?.GetChildElement("Turret") is not null)
        {
            meta = new PrefabIconMeta(IconSourceKind.Turret, string.Empty, Rectangle.Empty);
        }
        else if (config?.GetChildElement("DeepSpinningBarrels") is not null &&
                 config.GetChildElement("Wearable")?.GetChildElement("sprite") is { } wearableSpriteElem)
        {
            Rectangle rect = wearableSpriteElem.GetAttributeRect("sourcerect", Rectangle.Empty);
            string resolvedPath = string.Empty;
            if (rect.Width > 0 && rect.Height > 0)
            {
                if (wearableSpriteElem.DoesAttributeReferenceFileNameAlone("texture"))
                {
                    ItemPrefab basePrefab = prefab.ParentPrefab ?? prefab;
                    string texName = wearableSpriteElem.GetAttributeString("texture", "");
                    if (!string.IsNullOrEmpty(texName))
                    {
                        string dir = Barotrauma.IO.Path.GetDirectoryName(basePrefab.FilePath) ?? string.Empty;
                        resolvedPath = ContentPath.FromRaw(wearableSpriteElem.ContentPackage, $"{dir}/{texName}").FullPath;
                    }
                }
                else
                {
                    resolvedPath = wearableSpriteElem.GetAttributeContentPath("texture")?.FullPath ?? string.Empty;
                }

                if (resolvedPath.Contains("[VARIANT]", StringComparison.Ordinal))
                {
                    resolvedPath = resolvedPath.Replace("[VARIANT]", "1", StringComparison.Ordinal);
                }
                resolvedPath = NormalizeSpritePath(resolvedPath);
            }

            meta = !string.IsNullOrEmpty(resolvedPath)
                ? new PrefabIconMeta(IconSourceKind.WearableRegion, resolvedPath, rect)
                : new PrefabIconMeta(IconSourceKind.Standard, string.Empty, Rectangle.Empty);
        }
        else
        {
            meta = new PrefabIconMeta(IconSourceKind.Standard, string.Empty, Rectangle.Empty);
        }

        PrefabIconMetaCache[key] = meta;
        return meta;
    }

    private static void ResolveWeaponOrCause(
        KillFeedPacket packet, out Identifier iconCacheId, out Sprite? sprite, out IconSourceKind iconKind, out string causeLabel)
    {
        iconCacheId = Identifier.Empty;
        sprite = null;
        iconKind = IconSourceKind.Standard;
        causeLabel = string.Empty;

        if (!string.IsNullOrEmpty(packet.WeaponPrefabId))
        {
            Identifier id = new(packet.WeaponPrefabId);
            if (ItemPrefab.Prefabs.TryGet(id, out ItemPrefab? itemPrefab) && itemPrefab is not null)
            {
                iconCacheId = id;
                iconKind = ResolvePrefabIconMeta(itemPrefab).Kind;
                // Prefer the horizontal side-profile world Sprite over diagonal InventoryIcon.
                sprite = itemPrefab.Sprite ?? itemPrefab.InventoryIcon;
                if (sprite is not null)
                {
                    return;
                }
                string name = itemPrefab.Name.Value;
                if (!string.IsNullOrWhiteSpace(name))
                {
                    causeLabel = Truncate(name, 16);
                    return;
                }
            }
        }

        CauseOfDeathType causeType = (CauseOfDeathType)packet.CauseType;
        AfflictionPrefab? aff = null;
        if (!string.IsNullOrEmpty(packet.CauseAfflictionId))
        {
            AfflictionPrefab.Prefabs.TryGet(new Identifier(packet.CauseAfflictionId), out aff);
        }
        if (aff is null)
        {
            aff = causeType switch
            {
                CauseOfDeathType.Pressure => AfflictionPrefab.Pressure,
                CauseOfDeathType.Suffocation or CauseOfDeathType.Drowning => AfflictionPrefab.OxygenLow,
                _ => null,
            };
        }

        if (aff is not null)
        {
            string affName = aff.Name.Value;
            if (!string.IsNullOrWhiteSpace(affName))
            {
                causeLabel = Truncate(affName, 14);
            }
            if (aff.Icon is { } affIcon)
            {
                iconCacheId = new Identifier("aff:" + aff.Identifier.Value);
                sprite = affIcon;
                iconKind = IconSourceKind.Affliction;
                return;
            }
            if (!string.IsNullOrEmpty(causeLabel))
            {
                return;
            }
        }

        causeLabel = causeType switch
        {
            CauseOfDeathType.Pressure => GetLocalizedOrFallback("CauseOfDeathDescription.Pressure", "水压"),
            CauseOfDeathType.Suffocation => GetLocalizedOrFallback("CauseOfDeathDescription.Suffocation", "窒息"),
            CauseOfDeathType.Drowning => GetLocalizedOrFallback("CauseOfDeathDescription.Drowning", "溺亡"),
            CauseOfDeathType.Disconnected => GetLocalizedOrFallback("CauseOfDeathDescription.Disconnected", "断开连接"),
            _ => string.Empty,
        };
    }

    private static string GetLocalizedOrFallback(string key, string fallback)
    {
        LocalizedString localized = TextManager.Get(key);
        if (!localized.IsNullOrEmpty() && !string.Equals(localized.Value, key, StringComparison.OrdinalIgnoreCase))
        {
            return Truncate(localized.Value, 14);
        }
        return fallback;
    }

    private static string GetCharacterName(Character? character)
    {
        if (character is null) { return "???"; }
        if (!string.IsNullOrWhiteSpace(character.DisplayName)) { return character.DisplayName; }
        if (!string.IsNullOrWhiteSpace(character.Name)) { return character.Name; }

        if (character.Prefab is { } prefab)
        {
            string id = prefab.Identifier.Value;
            if (!string.IsNullOrEmpty(id))
            {
                string key = "character." + id;
                LocalizedString text = TextManager.Get(key);
                if (!text.IsNullOrEmpty() && !string.Equals(text.Value, key, StringComparison.OrdinalIgnoreCase))
                {
                    return text.Value;
                }
            }
            if (!string.IsNullOrWhiteSpace(prefab.Name)) { return prefab.Name; }
        }

        if (!character.SpeciesName.IsEmpty) { return character.SpeciesName.Value; }
        return "???";
    }

    private static string Truncate(string text, int maxChars)
    {
        if (string.IsNullOrEmpty(text)) { return string.Empty; }
        string trimmed = text.Trim();
        return trimmed.Length <= maxChars ? trimmed : trimmed.Substring(0, maxChars - 1) + "…";
    }
}

[HarmonyPatch(typeof(GUI), nameof(GUI.Draw), [typeof(Camera), typeof(SpriteBatch)])]
internal static class KillNotificationGuiPatch
{
    private static void Postfix(SpriteBatch spriteBatch)
    {
        KillNotificationHud.Draw(spriteBatch);
        DeepDivingArmory.Quests.BlitzkriegClockHud.Draw(spriteBatch);
    }
}
