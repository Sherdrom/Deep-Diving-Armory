#if CLIENT
using Microsoft.Xna.Framework.Graphics;
using MobileBase = global::DLCMobileBase.DLCMobileBase;

namespace DLCMobileBase;

/// <summary>
/// 客户端通知队列与右上角绘制，对应 DLCMobileBase.lua 的 Notify/Think/GUI.Draw。
/// </summary>
internal static class DLCMobileBaseClient
{
    private sealed class Notification
    {
        internal string Text = MobileBase.NotifyText;
        internal float RemainingTime = MobileBase.NotifyDuration;
    }

    private static readonly List<Notification> Notifications = new();

    internal static void NotifySuccess() => Notify(MobileBase.NotifyText, playSound: true);

    internal static void NotifyFailure() => Notify(MobileBase.NotifyFailureText, playSound: false);

    private static void Notify(string text, bool playSound)
    {
        Notifications.Add(new Notification { Text = text });
        if (playSound)
        {
            SoundPlayer.PlaySound(MobileBase.NotifySound, MobileBase.NotifySoundVolume);
        }
    }

    internal static void Update(float deltaTime)
    {
        if (Notifications.Count == 0) { return; }

        // 与 Lua 一致：单帧最多推进 0.1 秒，避免卡顿时通知瞬间消失。
        float dt = Math.Clamp(deltaTime, 0f, 0.1f);
        for (int i = Notifications.Count - 1; i >= 0; i--)
        {
            Notification notification = Notifications[i];
            notification.RemainingTime -= dt;
            if (notification.RemainingTime <= 0f)
            {
                Notifications.RemoveAt(i);
            }
        }
    }

    internal static void Draw(SpriteBatch spriteBatch)
    {
        if (spriteBatch is null || Notifications.Count == 0) { return; }

        ScalableFont? scalableFont = GUIStyle.LargeFont.Value ?? GUIStyle.Font.Value;
        int screenWidth = GameMain.GraphicsWidth > 0 ? GameMain.GraphicsWidth : 1920;
        int screenHeight = GameMain.GraphicsHeight > 0 ? GameMain.GraphicsHeight : 1080;
        float guiScale = GUI.Scale > 0f ? GUI.Scale : 1f;
        float rightMargin = 5f * GUI.xScale;
        const float topPadding = 8f;
        const float baseFontScale = 1.2f;
        float renderScale = Math.Clamp(baseFontScale / guiScale, 0.5f, 2f);
        float yOffset = 0f;

        foreach (Notification notification in Notifications)
        {
            float alpha = Math.Clamp(notification.RemainingTime / MobileBase.NotifyDuration, 0f, 1f);
            Color textColor = new(255, 255, 255, (int)(alpha * 255f));
            Color bgColor = new(0, 0, 0, (int)(180f * alpha));
            Color barColor = new(180, 180, 220, (int)(alpha * 255f));

            Vector2 measured = scalableFont is not null ? scalableFont.MeasureString(notification.Text) : Vector2.Zero;
            if (measured.X <= 0f || measured.Y <= 0f)
            {
                measured = new Vector2(notification.Text.Length * 12f, 22f);
            }

            float textW = measured.X * renderScale * GUI.xScale;
            float textH = measured.Y * renderScale;
            float positionX = Math.Max(rightMargin, screenWidth - textW - rightMargin);

            const float bgPad = 6f;
            float bgX = positionX - bgPad;
            float bgY = topPadding + yOffset - bgPad;
            float bgW = textW + bgPad * 2f;
            float bgH = textH + bgPad * 2f;

            GUI.DrawFilledRectangle(spriteBatch, new Vector2(bgX, bgY), new Vector2(bgW, bgH), bgColor);
            GUI.DrawFilledRectangle(spriteBatch, new Vector2(bgX, bgY), new Vector2(4f, bgH), barColor);

            Vector2 textPos = new(positionX + 4f, topPadding + yOffset);
            if (scalableFont is not null)
            {
                scalableFont.DrawString(spriteBatch, notification.Text, textPos, textColor,
                    0f, Vector2.Zero, renderScale, SpriteEffects.None, 0f);
            }
            else
            {
                GUI.DrawString(spriteBatch, textPos, notification.Text, textColor);
            }

            yOffset += textH + 28f;
            if (yOffset > screenHeight - 50f) { break; }
        }
    }

    internal static void ClearRound() => Notifications.Clear();
}
#endif
