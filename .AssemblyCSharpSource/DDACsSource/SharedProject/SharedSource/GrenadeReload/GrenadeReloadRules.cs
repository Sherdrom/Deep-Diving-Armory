using System.Globalization;
using System.Xml.Linq;

namespace GrenadeReload;

internal enum GrenadeReloadStyle : byte
{
    Revolver = 0,
    BreakAction = 1,
}

internal sealed class GrenadeReloadRule
{
    internal uint PrefabUintId;
    internal Identifier PrefabId = Identifier.Empty;
    internal GrenadeReloadStyle Style;
    internal Identifier[] AmmoTokens = Array.Empty<Identifier>();
    internal float OpenTime;
    internal float InsertTime;
    internal float CloseTime;
    internal bool Interruptible;
    internal Rectangle? OpenSourceRect;
    internal string? OpenSound;
    internal string? InsertSound;
    internal string? CloseSound;
    internal string? EjectSound;
    internal float EjectDelay;
    internal string? EjectParticle;
    internal bool EjectSmoke;
    internal float Volume;
    internal float Range;
    internal float FrequencyMultiplier;

    internal bool MatchesAmmo(Item containedItem)
    {
        if (AmmoTokens.Length == 0) { return true; }
        for (int i = 0; i < AmmoTokens.Length; i++)
        {
            if (containedItem.HasIdentifierOrTag(AmmoTokens[i])) { return true; }
        }
        return false;
    }
}

/// <summary>
/// 解析物品 XML 中的自闭合 <c>&lt;DeepGrenadeReload ... /&gt;</c> 声明，并按 <see cref="ItemPrefab.UintIdentifier"/> 建 O(1) 表。
/// 无需手写 Pose/Timeline/Keyframe 或 Closed 贴图：合仓贴图与持握基线在运行时自动从物品本体快照读取。
/// </summary>
internal static class GrenadeReloadRules
{
    private const string LogPrefix = "[GrenadeReload] ";
    private const string ElementName = "DeepGrenadeReload";

    private const float RevolverOpenTime = 1.15f;
    private const float RevolverInsertTime = 0.78f;
    private const float RevolverCloseTime = 0.38f;

    private const float BreakActionOpenTime = 0.45f;
    private const float BreakActionInsertTime = 0.65f;
    private const float BreakActionCloseTime = 0.65f;

    private const float DefaultEjectDelay = 0.35f;
    private const float DefaultVolume = 1.0f;
    private const float DefaultRange = 500f;
    private const float DefaultFrequencyMultiplier = 1.0f;

    private static Dictionary<uint, GrenadeReloadRule> _rules = new();
    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasRules => _rules.Count > 0;
    internal static IEnumerable<GrenadeReloadRule> AllRules => _rules.Values;

    internal static bool HasRule(uint prefabUintId) => _rules.ContainsKey(prefabUintId);

    internal static bool TryGet(uint prefabUintId, out GrenadeReloadRule rule) =>
        _rules.TryGetValue(prefabUintId, out rule!);

    internal static void Warm()
    {
        var rules = new Dictionary<uint, GrenadeReloadRule>();
        var summary = new List<string>();
        var errors = new List<string>();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            ContentXElement? cfg = prefab.ConfigElement;
            if (cfg is null) { continue; }

            foreach (ContentXElement child in cfg.Elements())
            {
                if (!string.Equals(child.Name.LocalName, ElementName, StringComparison.OrdinalIgnoreCase)) { continue; }

                GrenadeReloadRule? rule = Parse(prefab, cfg.ContentPackage, child.Element, errors);
                if (rule is not null)
                {
                    rules[prefab.UintIdentifier] = rule;
                    summary.Add(prefab.Identifier.Value);
                }
                break;
            }
        }

        _rules = rules;

        if (errors.Count > 0)
        {
            errors.Sort(StringComparer.Ordinal);
            string errorSig = string.Join("\n", errors);
            if (errorSig != _lastErrorSignature)
            {
                _lastErrorSignature = errorSig;
                for (int i = 0; i < errors.Count; i++)
                {
                    DebugConsole.ThrowError(LogPrefix + errors[i]);
                }
            }
        }
        else
        {
            _lastErrorSignature = string.Empty;
        }

        summary.Sort(StringComparer.Ordinal);
        string sig = $"{rules.Count}|{string.Join(",", summary)}";
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            if (rules.Count > 0)
            {
                DebugConsole.NewMessage(
                    $"{LogPrefix}{rules.Count} item prefab(s) declare <{ElementName}>: {LogSummary.Shorten(string.Join(", ", summary))}");
            }
            else
            {
                DebugConsole.NewMessage(LogPrefix + "no item defines <" + ElementName + ">; grenade reload is inactive.");
            }
        }
    }

    internal static void Clear()
    {
        _rules = new Dictionary<uint, GrenadeReloadRule>();
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static GrenadeReloadRule? Parse(
        ItemPrefab prefab, ContentPackage? package, XElement xel, List<string> errors)
    {
        int errorCount = errors.Count;
        string name = prefab.Identifier.Value;

        GrenadeReloadStyle style = GrenadeReloadStyle.Revolver;
        string? styleRaw = GetAttribute(xel, "deep_style");
        if (!string.IsNullOrWhiteSpace(styleRaw))
        {
            switch (styleRaw.Trim().ToLowerInvariant())
            {
                case "revolver":
                    style = GrenadeReloadStyle.Revolver;
                    break;
                case "breakaction":
                case "break_action":
                case "single":
                    style = GrenadeReloadStyle.BreakAction;
                    break;
                default:
                    errors.Add($"item \"{name}\" <{ElementName}> has unknown style \"{styleRaw}\" (expected revolver or breakaction); rule ignored.");
                    break;
            }
        }

        bool isRevolver = style == GrenadeReloadStyle.Revolver;

        var rule = new GrenadeReloadRule
        {
            PrefabUintId = prefab.UintIdentifier,
            PrefabId = prefab.Identifier,
            Style = style,
            OpenTime = ParseNonNegativeFloat(xel, "deep_opentime", isRevolver ? RevolverOpenTime : BreakActionOpenTime, name, errors),
            InsertTime = ParseNonNegativeFloat(xel, "deep_inserttime", isRevolver ? RevolverInsertTime : BreakActionInsertTime, name, errors),
            CloseTime = ParseNonNegativeFloat(xel, "deep_closetime", isRevolver ? RevolverCloseTime : BreakActionCloseTime, name, errors),
            Interruptible = ParseBool(xel, "deep_interruptible", defaultValue: isRevolver, name, errors),
            OpenSourceRect = ParseOptionalRect(xel, "deep_opensourcerect", name, errors),
            OpenSound = ResolveSoundPath(xel, "deep_opensound", package, name, errors),
            InsertSound = ResolveSoundPath(xel, "deep_insertsound", package, name, errors),
            CloseSound = ResolveSoundPath(xel, "deep_closesound", package, name, errors),
            EjectSound = ResolveSoundPath(xel, "deep_ejectsound", package, name, errors),
            EjectDelay = ParseNonNegativeFloat(xel, "deep_ejectdelay", DefaultEjectDelay, name, errors),
            EjectParticle = GetTrimmedOrNull(xel, "deep_ejectparticle"),
            EjectSmoke = ParseBool(xel, "deep_ejectsmoke", defaultValue: false, name, errors),
            Volume = ParseNonNegativeFloat(xel, "deep_volume", DefaultVolume, name, errors),
            Range = ParseNonNegativeFloat(xel, "deep_range", DefaultRange, name, errors),
            FrequencyMultiplier = ParsePositiveFloat(xel, "deep_frequencymultiplier", DefaultFrequencyMultiplier, name, errors),
        };

        string? ammoRaw = GetAttribute(xel, "deep_ammo");
        if (ammoRaw is not null)
        {
            string[] parts = ammoRaw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
            if (parts.Length == 0)
            {
                errors.Add($"item \"{name}\" <{ElementName}> has empty deep_ammo attribute; rule ignored.");
            }
            else
            {
                var tokens = new Identifier[parts.Length];
                for (int i = 0; i < parts.Length; i++)
                {
                    tokens[i] = new Identifier(parts[i]);
                }
                rule.AmmoTokens = tokens;
            }
        }

        return errors.Count == errorCount ? rule : null;
    }

    private static string? GetAttribute(XElement el, string name)
    {
        foreach (XAttribute attr in el.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    private static string? GetTrimmedOrNull(XElement el, string name)
    {
        string? raw = GetAttribute(el, name);
        if (string.IsNullOrWhiteSpace(raw)) { return null; }
        return raw.Trim();
    }

    private static float ParseNonNegativeFloat(XElement el, string attr, float defaultValue, string prefabName, List<string> errors)
    {
        string? raw = GetAttribute(el, attr);
        if (raw is null) { return defaultValue; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
            float.IsFinite(v) && v >= 0f)
        {
            return v;
        }
        errors.Add($"item \"{prefabName}\" <{ElementName}> has invalid {attr}=\"{raw}\" (expected finite number >= 0); rule ignored.");
        return defaultValue;
    }

    private static float ParsePositiveFloat(XElement el, string attr, float defaultValue, string prefabName, List<string> errors)
    {
        string? raw = GetAttribute(el, attr);
        if (raw is null) { return defaultValue; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
            float.IsFinite(v) && v > 0f)
        {
            return v;
        }
        errors.Add($"item \"{prefabName}\" <{ElementName}> has invalid {attr}=\"{raw}\" (expected finite number > 0); rule ignored.");
        return defaultValue;
    }

    private static bool ParseBool(XElement el, string attr, bool defaultValue, string prefabName, List<string> errors)
    {
        string? raw = GetAttribute(el, attr);
        if (raw is null) { return defaultValue; }
        if (bool.TryParse(raw.Trim(), out bool v))
        {
            return v;
        }
        errors.Add($"item \"{prefabName}\" <{ElementName}> has invalid {attr}=\"{raw}\" (expected true or false); rule ignored.");
        return defaultValue;
    }

    private static Rectangle? ParseOptionalRect(XElement el, string attr, string prefabName, List<string> errors)
    {
        string? raw = GetAttribute(el, attr);
        if (raw is null) { return null; }
        string[] parts = raw.Split(',', StringSplitOptions.TrimEntries);
        if (parts.Length == 4 &&
            int.TryParse(parts[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out int x) &&
            int.TryParse(parts[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out int y) &&
            int.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out int w) &&
            int.TryParse(parts[3], NumberStyles.Integer, CultureInfo.InvariantCulture, out int h) &&
            w > 0 && h > 0)
        {
            return new Rectangle(x, y, w, h);
        }
        errors.Add($"item \"{prefabName}\" <{ElementName}> has invalid {attr}=\"{raw}\" (expected x,y,w,h with w>0,h>0); rule ignored.");
        return null;
    }

    private static string? ResolveSoundPath(
        XElement el, string attr, ContentPackage? package, string prefabName, List<string> errors)
    {
        string? raw = GetAttribute(el, attr);
        if (raw is null) { return null; }
        string trimmed = raw.Trim();
        if (trimmed.Length == 0)
        {
            errors.Add($"item \"{prefabName}\" <{ElementName}> has empty {attr}; rule ignored.");
            return null;
        }

        string? modDir = package?.Dir ?? DeepDivingArmory.Plugin.Package?.Dir;
        if (trimmed.Contains("%ModDir%", StringComparison.OrdinalIgnoreCase))
        {
            if (string.IsNullOrWhiteSpace(modDir))
            {
                errors.Add($"item \"{prefabName}\" <{ElementName}> {attr}=\"{raw}\" uses %ModDir% without a content package directory; rule ignored.");
                return null;
            }
            trimmed = trimmed.Replace("%ModDir%", modDir, StringComparison.OrdinalIgnoreCase);
        }
        else if (!Path.IsPathRooted(trimmed))
        {
            if (string.IsNullOrWhiteSpace(modDir))
            {
                errors.Add($"item \"{prefabName}\" <{ElementName}> has relative {attr}=\"{raw}\" without a content package directory; rule ignored.");
                return null;
            }
            trimmed = Path.Combine(modDir, trimmed);
        }

        try
        {
            return Path.GetFullPath(trimmed);
        }
        catch (Exception)
        {
            errors.Add($"item \"{prefabName}\" <{ElementName}> has invalid {attr}=\"{raw}\"; rule ignored.");
            return null;
        }
    }
}
