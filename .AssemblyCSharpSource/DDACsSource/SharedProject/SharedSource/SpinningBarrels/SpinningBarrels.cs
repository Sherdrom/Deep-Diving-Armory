using System.Globalization;
using System.Xml.Linq;
using Barotrauma.Items.Components;
#if CLIENT
using Microsoft.Xna.Framework.Graphics;
#endif

namespace SpinningBarrels;

/// <summary>
/// Native XML-driven spinning rotary barrel component for handheld weapons (e.g. HS-3000 minigun).
/// Replaces Lua/Scripts/PeachTechnology/SpinningBarrels.lua with ZERO Harmony patches:
///   - On Server: empty no-op ItemComponent so XML parsing succeeds without warnings.
///   - On Client: implements IDrawableComponent so vanilla Item.Draw invokes Draw() ONLY for visible
///     items using the exact already-computed held/dropped itemDepth and overrideColor (automatically
///     skipping hidden/contained/worn-on-back items and obeying camera frustum culling);
///     overrides ItemComponent.Use() to detect trigger hold without patching Item.Use;
///     shares one lazy-loaded Sprite per ItemPrefab across all instances with zero per-frame allocations.
/// </summary>
internal sealed class DeepSpinningBarrels : ItemComponent
#if CLIENT
    , IDrawableComponent
#endif
{
    private const string LogPrefix = "[SpinningBarrels] ";
    private const float DrawFrameClampSeconds = 0.1f;
    private const float Inv180 = 1f / 180f;

#if CLIENT
    private sealed class BarrelConfig
    {
        internal Sprite? Sprite;
        internal SpriteEffects Effects;
        internal int BarrelCount;
        internal float BarrelStepDegrees;
        internal Vector2 PivotOffset;
        internal float SpinDistance;
        internal float DepthDelta;
        internal float MaxSpinSpeed;
        internal float SpinUpAccel;
        internal float SpinDownAccel;
        internal double TriggerTimeout;
        internal float DrawExtent;
    }

    private static readonly Dictionary<uint, BarrelConfig> ConfigCache = new();
    private static string? _lastLogSignature;

    private readonly BarrelConfig? _config;
    private float _spinPhase;
    private float _spinSpeed;
    private double _lastTriggerTime = -1e9;
    private double _lastDrawTime = -1.0;

    public Vector2 DrawSize => _config is not null
        ? new Vector2(_config.DrawExtent * item.Scale)
        : Vector2.Zero;
#endif

    public DeepSpinningBarrels(Item item, ContentXElement element) : base(item, element)
    {
        IsActive = false;
        AutoActivateOnUse = true;
#if CLIENT
        if (item?.Prefab is { } prefab)
        {
            _config = GetOrCreateConfig(prefab, element);
        }
#endif
    }

    public override bool Use(float deltaTime, Character? character = null)
    {
#if CLIENT
        if (_config is not null)
        {
            _lastTriggerTime = Timing.TotalTime;
        }
#endif
        // Return false so Item.Use does not double-trigger sounds, status effects, or OnUsed events.
        return false;
    }

#if CLIENT
    public void Draw(SpriteBatch spriteBatch, bool editing, float itemDepth = -1f, Color? overrideColor = null)
    {
        if (_config is not { Sprite: { } barrelSprite }) { return; }
        if (item.Removed || (item.HiddenInGame && !editing)) { return; }

        PhysicsBody? body = item.body;
        bool useStaticTransform = body is null || body.BodyType == FarseerPhysics.BodyType.Static;
        if (!useStaticTransform && !body!.Enabled) { return; }
        if (body is null && item.ParentInventory is not null) { return; }

        barrelSprite.EnsureLazyLoaded();
        Texture2D? tex = barrelSprite.Texture;
        if (tex is null || tex.IsDisposed) { return; }

        // 1. Advance spin speed & phase using Timing.TotalTime (freezes naturally while paused).
        double now = Timing.TotalTime;
        bool triggerActive = now - _lastTriggerTime < _config.TriggerTimeout;
        if (triggerActive || _spinSpeed > 0f)
        {
            float dt = 0f;
            if (_lastDrawTime > 0.0 && now > _lastDrawTime)
            {
                dt = (float)(now - _lastDrawTime);
                if (dt > DrawFrameClampSeconds) { dt = DrawFrameClampSeconds; }
            }

            float targetSpeed = triggerActive ? _config.MaxSpinSpeed : 0f;
            if (_spinSpeed < targetSpeed)
            {
                _spinSpeed = MathF.Min(targetSpeed, _spinSpeed + _config.SpinUpAccel * dt);
            }
            else if (_spinSpeed > targetSpeed)
            {
                _spinSpeed = MathF.Max(targetSpeed, _spinSpeed - _config.SpinDownAccel * dt);
            }

            if (_spinSpeed > 0f && dt > 0f)
            {
                _spinPhase += _spinSpeed * dt;
                if (_spinPhase >= 360f) { _spinPhase %= 360f; }
            }
        }
        _lastDrawTime = now;

        // 2. Transform barrel cluster pivot from item texture space to screen space using a single SinCos.
        //    Note: cos(pi/2 - theta) = sin(theta), sin(pi/2 - theta) = cos(theta);
        //          cos(pi/2 + theta) = -sin(theta), sin(pi/2 + theta) = cos(theta).
        float scale = item.Scale;
        float baseDepth = itemDepth >= 0f ? itemDepth : item.GetDrawDepth();
        Color baseColor = overrideColor ?? item.SpriteColor;

        float posX, posY, theta;
        bool flip;
        if (!useStaticTransform)
        {
            Vector2 bodyDrawPos = body!.DrawPosition;
            posX = bodyDrawPos.X;
            posY = -bodyDrawPos.Y;
            theta = body.DrawRotation;
            flip = body.Dir < 0;
        }
        else
        {
            Vector2 itemDrawPos = item.DrawPosition;
            posX = itemDrawPos.X;
            posY = -itemDrawPos.Y;
            theta = item.RotationRad;
            flip = item.FlippedX && item.Prefab.CanSpriteFlipX;
        }

        float pxs = (flip ? -_config.PivotOffset.X : _config.PivotOffset.X) * scale;
        float pys = _config.PivotOffset.Y * scale;
        (float sinT, float cosT) = MathF.SinCos(theta);

        float pivotX, pivotY, cosA, sinA, alphaStrip;
        if (!useStaticTransform)
        {
            pivotX = posX + pxs * cosT + pys * sinT;
            pivotY = posY - pxs * sinT + pys * cosT;
            cosA = sinT;
            sinA = cosT;
            float alphaDisp = MathHelper.PiOver2 - theta;
            alphaStrip = flip ? (alphaDisp + MathHelper.Pi) : alphaDisp;
        }
        else
        {
            pivotX = posX + pxs * cosT - pys * sinT;
            pivotY = posY + pxs * sinT + pys * cosT;
            cosA = -sinT;
            sinA = cosT;
            float alphaDisp = MathHelper.PiOver2 + theta;
            alphaStrip = flip ? (alphaDisp + MathHelper.Pi) : alphaDisp;
        }

        // 3. Draw N barrels using vanilla Turret pseudo-3D circle projection (Turret.cs L489-507).
        int count = _config.BarrelCount;
        float step = _config.BarrelStepDegrees;
        float scaledDist = _config.SpinDistance * scale;
        float depthBack = Math.Clamp(baseDepth + _config.DepthDelta, 0f, 0.9999f);
        float depthFront = Math.Clamp(baseDepth + _config.DepthDelta + 0.001f, 0f, 0.9999f);
        SpriteEffects effects = _config.Effects;
        Rectangle srcRect = barrelSprite.SourceRect;
        Vector2 origin = barrelSprite.Origin;

        // Precompute the 20% base-color contribution outside the loop:
        // Color.Lerp(baseColor, Color.Lerp(Black, Gray(128), colorOffset), 0.8f)
        //   = 0.2 * baseColor + 0.8 * (128 * colorOffset, ..., 255).
        float baseR = baseColor.R * 0.2f;
        float baseG = baseColor.G * 0.2f;
        float baseB = baseColor.B * 0.2f;
        byte finalA = (byte)(baseColor.A * 0.2f + 204f);

        float c = _spinPhase;
        for (int i = 0; i < count; i++)
        {
            // SmoothStep displacement perpendicular to barrel axis.
            float t = MathF.Abs(c - 180f) * Inv180;
            float d = t * t * (3f - 2f * t) * scaledDist;
            Vector2 drawPos = new(pivotX - d * cosA, pivotY - d * sinA);

            // Back half (180..360) stays flush with gun body; front half (0..180) floats 0.001 above.
            float depth = c > 180f ? depthBack : depthFront;

            // 90-degree phase-shifted shading: Black -> Gray blended 80% with item base color.
            float bcp = c + 90f;
            if (bcp >= 360f) { bcp -= 360f; }
            float shadeAdd = MathF.Abs(bcp - 180f) * (102.4f * Inv180);
            Color finalColor = new(
                (byte)(baseR + shadeAdd),
                (byte)(baseG + shadeAdd),
                (byte)(baseB + shadeAdd),
                finalA);

            spriteBatch.Draw(tex, drawPos, srcRect, finalColor, alphaStrip, origin, scale, effects, depth);

            c += step;
            if (c >= 360f) { c -= 360f; }
        }
    }

    internal static void Warm()
    {
        List<string> found = new();
        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            ContentXElement? cfg = prefab.ConfigElement;
            if (cfg is null) { continue; }

            ContentXElement? barrelEl = FindSpinningBarrelsElement(cfg);
            if (barrelEl is null) { continue; }

            GetOrCreateConfig(prefab, barrelEl);
            found.Add(prefab.Identifier.Value);
        }

        found.Sort(StringComparer.Ordinal);
        string sig = string.Join(",", found);
        if (sig != _lastLogSignature)
        {
            _lastLogSignature = sig;
            if (found.Count > 0)
            {
                DebugConsole.NewMessage(
                    LogPrefix + $"{found.Count} item prefab(s) declare <DeepSpinningBarrels>: " +
                    string.Join(", ", found));
            }
        }
    }

    internal static void DisposeGraphics()
    {
        foreach (BarrelConfig cfg in ConfigCache.Values)
        {
            cfg.Sprite?.Remove();
            cfg.Sprite = null;
        }
        ConfigCache.Clear();
        _lastLogSignature = null;
    }

    private static ContentXElement? FindSpinningBarrelsElement(ContentXElement itemElement)
    {
        foreach (ContentXElement child in itemElement.Elements())
        {
            if (string.Equals(child.Name.LocalName, nameof(DeepSpinningBarrels), StringComparison.OrdinalIgnoreCase))
            {
                return child;
            }
        }
        return null;
    }

    private static BarrelConfig? GetOrCreateConfig(ItemPrefab prefab, ContentXElement element)
    {
        if (ConfigCache.TryGetValue(prefab.UintIdentifier, out BarrelConfig? existing))
        {
            return existing;
        }

        XElement? xel = element.Element;
        if (xel is null) { return null; }

        if (string.IsNullOrWhiteSpace(GetAttribute(xel, "texture")))
        {
            DebugConsole.AddWarning(LogPrefix + $"item '{prefab.Identifier}' <DeepSpinningBarrels> is missing 'texture'.");
            return null;
        }

        var sprite = new Sprite(element, lazyLoad: true);
        int barrelCount = Math.Clamp(ParseInt(GetAttribute(xel, "deep_barrelcount"), 6), 1, 32);
        bool muzzleAtTop = ParseBool(GetAttribute(xel, "deep_muzzleattop"), false);
        Vector2 pivot = ParseVector2(GetAttribute(xel, "deep_pivot"), Vector2.Zero);
        float spinDistance = ParseFloat(GetAttribute(xel, "deep_spindistance"), 45f, minValue: 0f);
        float depthDelta = ParseFloat(GetAttribute(xel, "deep_depthdelta"), 0f, minValue: -0.5f);
        float maxSpinSpeed = ParseFloat(GetAttribute(xel, "deep_maxspinspeed"), 1800f, minValue: 0f);
        float spinUpAccel = ParseFloat(GetAttribute(xel, "deep_spinupaccel"), 2700f, minValue: 1f);
        float spinDownAccel = ParseFloat(GetAttribute(xel, "deep_spindownaccel"), 900f, minValue: 1f);
        float triggerTimeout = ParseFloat(GetAttribute(xel, "deep_triggertimeout"), 0.1f, minValue: 0.01f);

        float spriteSpan = MathF.Max(sprite.SourceRect.Width, sprite.SourceRect.Height);
        float drawExtent = (MathF.Abs(pivot.X) + MathF.Abs(pivot.Y) + spinDistance + spriteSpan) * 2f;

        var cfg = new BarrelConfig
        {
            Sprite = sprite,
            Effects = muzzleAtTop ? SpriteEffects.None : SpriteEffects.FlipVertically,
            BarrelCount = barrelCount,
            BarrelStepDegrees = 360f / barrelCount,
            PivotOffset = pivot,
            SpinDistance = spinDistance,
            DepthDelta = depthDelta,
            MaxSpinSpeed = maxSpinSpeed,
            SpinUpAccel = spinUpAccel,
            SpinDownAccel = spinDownAccel,
            TriggerTimeout = triggerTimeout,
            DrawExtent = drawExtent,
        };

        ConfigCache[prefab.UintIdentifier] = cfg;
        return cfg;
    }

    private static string? GetAttribute(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    private static int ParseInt(string? raw, int fallback) =>
        !string.IsNullOrWhiteSpace(raw) && int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int v)
            ? v
            : fallback;

    private static bool ParseBool(string? raw, bool fallback) =>
        !string.IsNullOrWhiteSpace(raw) && bool.TryParse(raw.Trim(), out bool v)
            ? v
            : fallback;

    private static float ParseFloat(string? raw, float fallback, float minValue) =>
        !string.IsNullOrWhiteSpace(raw) &&
        float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
        float.IsFinite(v) && v >= minValue
            ? v
            : fallback;

    private static Vector2 ParseVector2(string? raw, Vector2 fallback)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return fallback; }
        string[] parts = raw.Split(',');
        if (parts.Length == 2 &&
            float.TryParse(parts[0].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float x) &&
            float.TryParse(parts[1].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float y) &&
            float.IsFinite(x) && float.IsFinite(y))
        {
            return new Vector2(x, y);
        }
        return fallback;
    }
#endif
}
