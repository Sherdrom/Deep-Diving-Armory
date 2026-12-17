using System.Globalization;
using System.Xml.Linq;

namespace ShotgunReload;

internal enum ShotgunReloadStyle : byte
{
    Pump = 0,
    SemiAuto = 1,
    Lever = 2,
}

internal sealed class ShotgunReloadRule
{
    internal uint PrefabUintId;
    internal Identifier PrefabId = Identifier.Empty;
    internal ShotgunReloadStyle Style;
    internal Identifier[] AmmoTokens = Array.Empty<Identifier>();
    internal float HangTime;
    internal float InsertTime;
    internal float CloseTime;
    internal float CycleDelay;
    internal float CycleTime;
    internal bool Interruptible;
    internal Identifier FastReloadTag = Identifier.Empty;
    internal int FastReloadBatch;
    internal Rectangle? OpenSourceRect;
    internal string? HangSound;
    internal string? InsertSound;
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
/// 解析物品 XML 中的自闭合 <c>&lt;DeepShotgunReload ... /&gt;</c> 声明，按 <see cref="ItemPrefab.UintIdentifier"/> 建 O(1) 表。
/// 统一接管管状弹仓霰弹枪的空仓挂机上膛（Hang）、逐发/弹药带双发塞弹（Inserting）、战术打断与射后抽拉/拨杆/枪机循环（Cycling）。
/// </summary>
internal static class ShotgunReloadRules
{
    private const string LogPrefix = "[ShotgunReload] ";
    private const string ElementName = "DeepShotgunReload";

    private const float DefaultHangTime = 1.25f;
    private const float DefaultInsertTime = 0.45f;
    private const float DefaultCloseTime = 0.20f;

    private const float PumpCycleDelay = 0.14f;
    private const float PumpCycleTime = 0.48f;
    private const float SemiAutoCycleDelay = 0.02f;
    private const float SemiAutoCycleTime = 0.22f;

    private const string DefaultFastReloadTag = "shotgun_ammo_bag";
    private const int DefaultFastReloadBatch = 2;

    private const float DefaultVolume = 1.5f;
    private const float DefaultRange = 500f;
    private const float DefaultFrequencyMultiplier = 1.0f;

    private static Dictionary<uint, ShotgunReloadRule> _rules = new();
    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasRules => _rules.Count > 0;
    internal static IEnumerable<ShotgunReloadRule> AllRules => _rules.Values;

    internal static bool HasRule(uint prefabUintId) => _rules.ContainsKey(prefabUintId);

    internal static bool TryGet(uint prefabUintId, out ShotgunReloadRule rule) =>
        _rules.TryGetValue(prefabUintId, out rule!);

    internal static void Warm()
    {
        var rules = new Dictionary<uint, ShotgunReloadRule>();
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

                ShotgunReloadRule? rule = Parse(prefab, cfg.ContentPackage, child.Element, errors);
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
                DebugConsole.NewMessage(LogPrefix + "no item defines <" + ElementName + ">; shotgun reload is inactive.");
            }
        }
    }

    internal static void Clear()
    {
        _rules = new Dictionary<uint, ShotgunReloadRule>();
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static ShotgunReloadRule? Parse(
        ItemPrefab prefab, ContentPackage? package, XElement xel, List<string> errors)
    {
        int errorCount = errors.Count;
        string name = prefab.Identifier.Value;

        ShotgunReloadStyle style = ShotgunReloadStyle.Pump;
        string? styleRaw = GetAttribute(xel, "deep_style");
        if (!string.IsNullOrWhiteSpace(styleRaw))
        {
            switch (styleRaw.Trim().ToLowerInvariant())
            {
                case "pump":
                case "pumpaction":
                case "pump_action":
                    style = ShotgunReloadStyle.Pump;
                    break;
                case "semiauto":
                case "semi_auto":
                case "semi":
                    style = ShotgunReloadStyle.SemiAuto;
                    break;
                case "lever":
                case "leveraction":
                case "lever_action":
                    style = ShotgunReloadStyle.Lever;
                    break;
                default:
                    errors.Add($"item \"{name}\" <{ElementName}> has unknown style \"{styleRaw}\" (expected pump, semiauto, or lever); rule ignored.");
                    break;
            }
        }

        bool isSemi = style == ShotgunReloadStyle.SemiAuto;

        string? fastTagRaw = GetAttribute(xel, "deep_fastreloadtag");
        Identifier fastReloadTag = fastTagRaw is null
            ? new Identifier(DefaultFastReloadTag)
            : (string.IsNullOrWhiteSpace(fastTagRaw) ? Identifier.Empty : new Identifier(fastTagRaw.Trim()));

        var rule = new ShotgunReloadRule
        {
            PrefabUintId = prefab.UintIdentifier,
            PrefabId = prefab.Identifier,
            Style = style,
            HangTime = ParseNonNegativeFloat(xel, "deep_hangtime", DefaultHangTime, name, errors),
            InsertTime = ParseNonNegativeFloat(xel, "deep_inserttime", DefaultInsertTime, name, errors),
            CloseTime = ParseNonNegativeFloat(xel, "deep_closetime", DefaultCloseTime, name, errors),
            CycleDelay = ParseNonNegativeFloat(xel, "deep_cycledelay", isSemi ? SemiAutoCycleDelay : PumpCycleDelay, name, errors),
            CycleTime = ParseNonNegativeFloat(xel, "deep_cycletime", isSemi ? SemiAutoCycleTime : PumpCycleTime, name, errors),
            Interruptible = ParseBool(xel, "deep_interruptible", defaultValue: true, name, errors),
            FastReloadTag = fastReloadTag,
            FastReloadBatch = ParsePositiveInt(xel, "deep_fastreloadbatch", DefaultFastReloadBatch, name, errors),
            OpenSourceRect = ParseOptionalRect(xel, "deep_opensourcerect", name, errors),
            HangSound = ResolveSoundPath(xel, "deep_hangsound", package, name, errors),
            InsertSound = ResolveSoundPath(xel, "deep_insertsound", package, name, errors),
            Volume = ParseNonNegativeFloat(xel, "deep_volume", DefaultVolume, name, errors),
            Range = ParseNonNegativeFloat(xel, "deep_range", DefaultRange, name, errors),
            FrequencyMultiplier = ParsePositiveFloat(xel, "deep_frequencymultiplier", DefaultFrequencyMultiplier, name, errors),
        };

        string? ammoRaw = GetAttribute(xel, "deep_ammo");
        if (ammoRaw is not null)
        {
            if (string.IsNullOrWhiteSpace(ammoRaw))
            {
                errors.Add($"item \"{name}\" <{ElementName}> deep_ammo attribute must not be empty; rule ignored.");
            }
            else
            {
                string[] parts = ammoRaw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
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

    private static string? GetAttribute(XElement xel, string name)
    {
        foreach (XAttribute attr in xel.Attributes())
        {
            if (string.Equals(attr.Name.LocalName, name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    private static float ParseNonNegativeFloat(
        XElement xel, string attrName, float defaultValue, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
        if (raw is null) { return defaultValue; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
            float.IsFinite(v) && v >= 0f)
        {
            return v;
        }
        errors.Add($"item \"{itemName}\" <{ElementName}> {attrName}=\"{raw}\" must be a finite non-negative number; rule ignored.");
        return defaultValue;
    }

    private static float ParsePositiveFloat(
        XElement xel, string attrName, float defaultValue, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
        if (raw is null) { return defaultValue; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
            float.IsFinite(v) && v > 0f)
        {
            return v;
        }
        errors.Add($"item \"{itemName}\" <{ElementName}> {attrName}=\"{raw}\" must be a finite positive number; rule ignored.");
        return defaultValue;
    }

    private static int ParsePositiveInt(
        XElement xel, string attrName, int defaultValue, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
        if (raw is null) { return defaultValue; }
        if (int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int v) && v >= 1)
        {
            return v;
        }
        errors.Add($"item \"{itemName}\" <{ElementName}> {attrName}=\"{raw}\" must be an integer >= 1; rule ignored.");
        return defaultValue;
    }

    private static bool ParseBool(
        XElement xel, string attrName, bool defaultValue, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
        if (raw is null) { return defaultValue; }
        string s = raw.Trim();
        if (string.Equals(s, "true", StringComparison.OrdinalIgnoreCase)) { return true; }
        if (string.Equals(s, "false", StringComparison.OrdinalIgnoreCase)) { return false; }
        errors.Add($"item \"{itemName}\" <{ElementName}> {attrName}=\"{raw}\" must be true or false; rule ignored.");
        return defaultValue;
    }

    private static Rectangle? ParseOptionalRect(
        XElement xel, string attrName, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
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
        errors.Add($"item \"{itemName}\" <{ElementName}> {attrName}=\"{raw}\" must be \"x,y,w,h\" with w,h > 0; rule ignored.");
        return null;
    }

    private static string? ResolveSoundPath(
        XElement xel, string attrName, ContentPackage? package, string itemName, List<string> errors)
    {
        string? raw = GetAttribute(xel, attrName);
        if (raw is null) { return null; }
        if (string.IsNullOrWhiteSpace(raw))
        {
            errors.Add($"item \"{itemName}\" <{ElementName}> {attrName} must not be empty; rule ignored.");
            return null;
        }
        string trimmed = raw.Trim();
        string resolved = ContentPath.FromRaw(package, trimmed).FullPath;
        return string.IsNullOrWhiteSpace(resolved) ? trimmed : Path.GetFullPath(resolved);
    }
}
