using Microsoft.Xna.Framework.Graphics;

namespace DeepDivingArmory.Quests;

/// <summary>
/// Clock-style HUD countdown placed immediately to the right of the vanilla Info tab button
/// while the Blitzkrieg ("blitzkrieg") contract is locked and active.
/// - Color transitions with remaining time (green -> amber -> orange -> pulsing red).
/// - When the 12-minute timer reaches zero, enters a 10-second overtime window with a bright
///   pulsing red clock and an upper-center warning banner before the round restarts.
/// - Zero per-frame string allocation (display string is rebuilt only when the whole second changes).
/// - Zero extra Harmony patches (invoked from <see cref="KillNotification.KillNotificationGuiPatch"/>).
/// </summary>
internal static class BlitzkriegClockHud
{
    private const int DialTexSize = 64;
    private const string OvertimeBannerKey = "dda.contract.blitzkrieg.ot_banner";

    private static readonly Color BgNormal = new(14, 18, 22, 205);
    private static readonly Color BgOvertime = new(46, 12, 14, 225);
    private static readonly Color ColorSafe = new(108, 224, 158);
    private static readonly Color ColorCaution = new(242, 201, 76);
    private static readonly Color ColorWarning = new(242, 140, 56);
    private static readonly Color ColorDanger = new(255, 76, 76);
    private static readonly Color ColorOvertime = new(255, 50, 50);
    private static readonly Color ShadowColor = new(0, 0, 0, 210);

    private static Texture2D? dialTexture;
    private static bool dialAttempted;

    private static int cachedSeconds = -1;
    private static bool cachedOvertime;
    private static string cachedTimeText = "12:00";

    private static int cachedTenths = -1;
    private static string cachedOvertimeText = "10.0s";

    private static int cachedLangVersion = -1;
    private static string cachedBannerTitle = "BLITZKRIEG OVERTIME";

    internal static void Draw(SpriteBatch spriteBatch)
    {
        if (GUI.DisableHUD || GameMain.GameSession is not { IsRunning: true, RoundEnding: false } session) { return; }
        if (!ContractRuntime.IsContractActive(ContractRuntime.BlitzkriegContractId)) { return; }

        float deadline = ContractRuntime.State.BlitzkriegDeadline;
        if (deadline < 0f) { return; }

        GUIButton? tabButton = FindInfoTabButton(session);
        if (tabButton is null) { return; }

        float mainRemaining = deadline - session.RoundDuration;
        bool isOvertime = mainRemaining <= 0f;
        float overtimeRemaining = isOvertime
            ? Math.Clamp(mainRemaining + ContractRuntime.BlitzkriegOvertimeSeconds, 0f, ContractRuntime.BlitzkriegOvertimeSeconds)
            : ContractRuntime.BlitzkriegOvertimeSeconds;

        float pulseWindow = MathF.Min(30f, ContractRuntime.BlitzkriegDurationSeconds * 0.1f);
        float pulse = isOvertime
            ? 0.5f + 0.5f * MathF.Sin((float)Timing.TotalTime * 11f)
            : mainRemaining < pulseWindow
                ? 0.5f + 0.5f * MathF.Sin((float)Timing.TotalTime * 6f)
                : 1f;

        float progress = isOvertime
            ? overtimeRemaining / ContractRuntime.BlitzkriegOvertimeSeconds
            : Math.Clamp(mainRemaining / ContractRuntime.BlitzkriegDurationSeconds, 0f, 1f);

        Color accent = GetAccentColor(progress, isOvertime, pulse);

        int displaySeconds = isOvertime
            ? Math.Max(0, (int)MathF.Ceiling(overtimeRemaining))
            : Math.Max(0, (int)MathF.Ceiling(mainRemaining));

        string timeText = GetTimeText(displaySeconds, isOvertime);

        GUIFont font = GUIStyle.Font;
        Vector2 sampleSize = font.MeasureString("00:00");
        Rectangle tabRect = tabButton.Rect;
        int height = tabRect.Height;
        int padX = Math.Max(8, (int)(height * 0.24f));
        int dialSize = Math.Max(18, (int)(height * 0.66f));
        int gap = Math.Max(6, (int)(height * 0.18f));
        int width = padX + dialSize + gap + (int)MathF.Ceiling(sampleSize.X) + padX;
        int x = tabRect.Right + HUDLayoutSettings.Padding;
        int y = tabRect.Y;
        var panelRect = new Rectangle(x, y, width, height);

        Color bgColor = isOvertime ? Color.Lerp(BgNormal, BgOvertime, 0.55f + 0.45f * pulse) : BgNormal;
        GUI.DrawRectangle(spriteBatch, panelRect, bgColor, isFilled: true);

        Color borderColor = accent * (isOvertime ? 0.8f + 0.2f * pulse : 0.78f);
        GUI.DrawRectangle(spriteBatch, panelRect, borderColor, isFilled: false, thickness: isOvertime ? 2 : 1);

        // Thin remaining-time bar along the bottom edge of the clock capsule.
        int barH = Math.Max(2, height / 14);
        int barW = Math.Clamp((int)MathF.Round((width - 2) * progress), 0, Math.Max(0, width - 2));
        if (barW > 0)
        {
            GUI.DrawRectangle(spriteBatch, new Rectangle(x + 1, panelRect.Bottom - barH - 1, barW, barH), accent * 0.9f, isFilled: true);
        }

        // Vector analog clock dial + rotating hand.
        var dialRect = new Rectangle(x + padX, y + (height - dialSize) / 2, dialSize, dialSize);
        EnsureDialTexture();
        if (dialTexture is { IsDisposed: false })
        {
            spriteBatch.Draw(dialTexture, dialRect, accent * 0.95f);
        }
        else
        {
            GUI.DrawRectangle(spriteBatch, dialRect, accent * 0.85f, isFilled: false, thickness: 1);
        }

        Vector2 center = new(dialRect.Center.X, dialRect.Center.Y);
        float radius = dialSize * 0.5f;
        // 12 o'clock (-pi/2), sweeping counter-clockwise down toward zero as remaining fraction drops.
        float handAngle = -MathF.PI * 0.5f - (1f - progress) * MathF.Tau;
        float handLen = radius * 0.62f;
        Vector2 handEnd = center + new Vector2(MathF.Cos(handAngle), MathF.Sin(handAngle)) * handLen;
        GUI.DrawLine(spriteBatch, center + Vector2.One, handEnd + Vector2.One, ShadowColor, width: 2.0f);
        GUI.DrawLine(spriteBatch, center, handEnd, accent, width: Math.Max(1.6f, dialSize * 0.08f));
        // Secondary small 12 o'clock reference tick.
        GUI.DrawLine(spriteBatch,
            center + new Vector2(0f, -radius * 0.72f),
            center + new Vector2(0f, -radius * 0.92f),
            accent * 0.9f, width: 1.5f);

        // Digital countdown readout.
        Vector2 textSize = font.MeasureString(timeText);
        Vector2 textPos = new(
            dialRect.Right + gap,
            y + (height - textSize.Y) * 0.5f - barH * 0.25f);
        font.DrawString(spriteBatch, timeText, textPos + new Vector2(1f, 1f), ShadowColor);
        font.DrawString(spriteBatch, timeText, textPos, accent);

        if (isOvertime)
        {
            DrawOvertimeBanner(spriteBatch, overtimeRemaining, progress, pulse);
        }
    }

    private static void DrawOvertimeBanner(SpriteBatch spriteBatch, float overtimeRemaining, float progress, float pulse)
    {
        if (cachedLangVersion != TextManager.LanguageVersion)
        {
            cachedLangVersion = TextManager.LanguageVersion;
            LocalizedString loc = TextManager.Get(OvertimeBannerKey);
            cachedBannerTitle = loc.Loaded ? loc.Value : "BLITZKRIEG OVERTIME";
        }

        int tenths = Math.Max(0, (int)MathF.Ceiling(overtimeRemaining * 10f));
        if (tenths != cachedTenths)
        {
            cachedTenths = tenths;
            cachedOvertimeText = $"{tenths / 10:D2}.{tenths % 10}s";
        }

        GUIFont titleFont = GUIStyle.LargeFont;
        GUIFont valueFont = GUIStyle.SubHeadingFont;
        Vector2 titleSize = titleFont.MeasureString(cachedBannerTitle);
        Vector2 valueSize = valueFont.MeasureString(cachedOvertimeText);

        int padX = Math.Max(18, (int)(22 * GUI.Scale));
        int padY = Math.Max(8, (int)(10 * GUI.Scale));
        int spacing = Math.Max(10, (int)(14 * GUI.Scale));
        int width = padX + (int)MathF.Ceiling(titleSize.X) + spacing + (int)MathF.Ceiling(valueSize.X) + padX;
        int height = padY + (int)MathF.Ceiling(Math.Max(titleSize.Y, valueSize.Y)) + padY + 4;
        int x = (GameMain.GraphicsWidth - width) / 2;
        int y = Math.Max(HUDLayoutSettings.ButtonAreaTop.Bottom + HUDLayoutSettings.Padding, (int)(GameMain.GraphicsHeight * 0.08f));
        var rect = new Rectangle(x, y, width, height);

        Color bg = Color.Lerp(new Color(42, 8, 10, 225), new Color(108, 16, 20, 235), pulse);
        Color border = Color.Lerp(ColorDanger, new Color(255, 196, 196), pulse * 0.55f);

        GUI.DrawRectangle(spriteBatch, rect, bg, isFilled: true);
        GUI.DrawRectangle(spriteBatch, rect, border, isFilled: false, thickness: 2);

        int barH = 4;
        int barW = Math.Clamp((int)MathF.Round((width - 4) * progress), 0, Math.Max(0, width - 4));
        if (barW > 0)
        {
            GUI.DrawRectangle(spriteBatch, new Rectangle(x + 2, rect.Bottom - barH - 2, barW, barH), ColorOvertime, isFilled: true);
        }

        Vector2 titlePos = new(x + padX, y + (height - barH - titleSize.Y) * 0.5f);
        Vector2 valuePos = new(titlePos.X + titleSize.X + spacing, y + (height - barH - valueSize.Y) * 0.5f);
        titleFont.DrawString(spriteBatch, cachedBannerTitle, titlePos + new Vector2(1f, 2f), ShadowColor);
        titleFont.DrawString(spriteBatch, cachedBannerTitle, titlePos, Color.Lerp(new Color(255, 220, 220), Color.White, pulse));
        valueFont.DrawString(spriteBatch, cachedOvertimeText, valuePos + new Vector2(1f, 2f), ShadowColor);
        valueFont.DrawString(spriteBatch, cachedOvertimeText, valuePos, Color.Lerp(ColorOvertime, new Color(255, 235, 190), pulse * 0.6f));
    }

    private static GUIButton? FindInfoTabButton(GameSession session)
    {
        if (session.TopLeftButtonGroup is not { Visible: true } group) { return null; }
        GUIButton? rightmost = null;
        foreach (GUIComponent child in group.Children)
        {
            if (child is GUIButton btn && btn.Visible && (rightmost is null || btn.Rect.Right > rightmost.Rect.Right))
            {
                rightmost = btn;
            }
        }
        return rightmost;
    }

    private static Color GetAccentColor(float progress, bool isOvertime, float pulse)
    {
        if (isOvertime) { return Color.Lerp(ColorOvertime, new Color(255, 165, 165), pulse * 0.55f); }
        if (progress <= 1f / 12f) { return Color.Lerp(ColorDanger, new Color(255, 150, 150), (1f - pulse) * 0.35f); }
        if (progress <= 0.25f) { return ColorWarning; }
        if (progress <= 0.5f) { return ColorCaution; }
        return ColorSafe;
    }

    private static string GetTimeText(int totalSeconds, bool isOvertime)
    {
        if (totalSeconds == cachedSeconds && isOvertime == cachedOvertime) { return cachedTimeText; }
        cachedSeconds = totalSeconds;
        cachedOvertime = isOvertime;
        int minutes = totalSeconds / 60;
        int seconds = totalSeconds % 60;
        cachedTimeText = $"{minutes:D2}:{seconds:D2}";
        return cachedTimeText;
    }

    private static void EnsureDialTexture()
    {
        if (dialAttempted) { return; }
        dialAttempted = true;
        GraphicsDevice? device = GameMain.GraphicsDeviceManager?.GraphicsDevice;
        if (device is null || device.IsDisposed) { return; }

        try
        {
            var tex = new Texture2D(device, DialTexSize, DialTexSize);
            var pixels = new Color[DialTexSize * DialTexSize];
            float center = (DialTexSize - 1) * 0.5f;
            float outerR = DialTexSize * 0.47f;
            float innerR = DialTexSize * 0.37f;
            float dotR = DialTexSize * 0.09f;

            for (int y = 0; y < DialTexSize; y++)
            {
                float dy = y - center;
                for (int x = 0; x < DialTexSize; x++)
                {
                    float dx = x - center;
                    float dist = MathF.Sqrt(dx * dx + dy * dy);
                    float alpha = 0f;

                    // Outer anti-aliased ring.
                    float ringIn = Math.Clamp(dist - (innerR - 0.8f), 0f, 1f);
                    float ringOut = Math.Clamp((outerR + 0.8f) - dist, 0f, 1f);
                    alpha = Math.Max(alpha, Math.Min(ringIn, ringOut));

                    // Center hub dot.
                    float dot = Math.Clamp((dotR + 0.7f) - dist, 0f, 1f);
                    alpha = Math.Max(alpha, dot);

                    // 3 / 6 / 9 o'clock cardinal ticks (12 o'clock drawn live with accent).
                    if (dist >= innerR - 4.5f && dist <= innerR && (MathF.Abs(dx) <= 1.6f && dy > 0f || MathF.Abs(dy) <= 1.6f))
                    {
                        alpha = Math.Max(alpha, 0.85f);
                    }

                    byte a = (byte)Math.Clamp((int)MathF.Round(alpha * 255f), 0, 255);
                    pixels[y * DialTexSize + x] = new Color(a, a, a, a);
                }
            }

            tex.SetData(pixels);
            dialTexture = tex;
        }
        catch (Exception ex)
        {
            DebugConsole.AddWarning($"[BlitzkriegClockHud] Failed to create dial texture: {ex.Message}");
        }
    }

    internal static void DisposeGraphics()
    {
        dialTexture?.Dispose();
        dialTexture = null;
        dialAttempted = false;
    }
}
