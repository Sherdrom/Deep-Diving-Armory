using System.Globalization;
using System.Xml.Linq;

namespace ClaymoreAutoArm;

internal enum AutoArmMode : byte
{
    NonTeam1 = 1,
    Team1 = 2,
    Any = 3,
}

internal readonly struct AutoArmRule
{
    internal readonly AutoArmMode Mode;
    internal readonly float HalfWidth;
    internal readonly float HalfHeight;
    internal readonly float TargetCondition;
    internal readonly float ScanInterval;

    internal AutoArmRule(AutoArmMode mode, float halfWidth, float halfHeight, float targetCondition, float scanInterval)
    {
        Mode = mode;
        HalfWidth = halfWidth;
        HalfHeight = halfHeight;
        TargetCondition = targetCondition;
        ScanInterval = scanInterval;
    }
}

/// <summary>
/// Parses <c>deep_autoarmmode</c> (plus optional <c>deep_autoarmwidth</c>, <c>deep_autoarmheight</c>,
/// <c>deep_autoarmcondition</c>, <c>deep_autoarminterval</c>) attributes from item XML definitions.
/// Replaces the hardcoded item tables in Lua/Scripts/PeachTechnology/DeepClaymoreAutoArm.lua.
/// </summary>
internal static class ClaymoreAutoArmRules
{
    private const string LogPrefix = "[ClaymoreAutoArm] ";

    private const float DefaultWidth = 102f;
    private const float DefaultHeight = 37f;
    private const float DefaultCondition = 0f;
    private const float DefaultInterval = 0.25f;

    private static Dictionary<uint, AutoArmRule> _rules = new();
    private static float _minScanInterval = DefaultInterval;
    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasAny => _rules.Count > 0;
    internal static float MinScanInterval => _minScanInterval;

    internal static bool TryGet(uint prefabUintId, out AutoArmRule rule) =>
        _rules.TryGetValue(prefabUintId, out rule);

    internal static void Warm()
    {
        var rules = new Dictionary<uint, AutoArmRule>();
        var summary = new List<string>();
        var errors = new List<string>();
        float minInterval = float.PositiveInfinity;

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            XElement? element = prefab.ConfigElement?.Element;
            if (element is null) { continue; }

            string? modeRaw = GetAttribute(element, "deep_autoarmmode");
            if (modeRaw is null) { continue; }

            if (!TryParseMode(modeRaw, out AutoArmMode mode))
            {
                errors.Add($"item \"{prefab.Identifier}\" has invalid deep_autoarmmode \"{modeRaw}\" (expected nonteam1/team1/any); ignored.");
                continue;
            }

            if (!TryParsePositiveFloat(element, "deep_autoarmwidth", DefaultWidth, prefab.Identifier, errors, out float width) ||
                !TryParsePositiveFloat(element, "deep_autoarmheight", DefaultHeight, prefab.Identifier, errors, out float height) ||
                !TryParseFiniteFloat(element, "deep_autoarmcondition", DefaultCondition, prefab.Identifier, errors, out float targetCondition) ||
                !TryParsePositiveFloat(element, "deep_autoarminterval", DefaultInterval, prefab.Identifier, errors, out float interval))
            {
                continue;
            }

            rules[prefab.UintIdentifier] = new AutoArmRule(mode, width * 0.5f, height * 0.5f, targetCondition, interval);
            if (interval < minInterval) { minInterval = interval; }
            summary.Add($"{prefab.Identifier}={mode}({width:G}x{height:G}->{targetCondition:G})");
        }

        _rules = rules;
        _minScanInterval = float.IsFinite(minInterval) ? MathF.Max(0.05f, minInterval) : DefaultInterval;

        if (errors.Count > 0)
        {
            errors.Sort(StringComparer.Ordinal);
            string errSig = string.Join("\n", errors);
            if (errSig != _lastErrorSignature)
            {
                _lastErrorSignature = errSig;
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
        string sig = string.Join(",", summary);
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            if (rules.Count > 0)
            {
                DebugConsole.NewMessage($"{LogPrefix}{rules.Count} item prefab(s) define deep_autoarmmode (scan interval {_minScanInterval:0.##}s).");
            }
            else
            {
                DebugConsole.NewMessage(LogPrefix + "no item defines deep_autoarmmode; auto-arming is idle.");
            }
        }
    }

    internal static void Clear()
    {
        _rules = new Dictionary<uint, AutoArmRule>();
        _minScanInterval = DefaultInterval;
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static bool TryParseMode(string raw, out AutoArmMode mode)
    {
        switch (raw.Trim().ToLowerInvariant())
        {
            case "nonteam1":
                mode = AutoArmMode.NonTeam1;
                return true;
            case "team1":
                mode = AutoArmMode.Team1;
                return true;
            case "any":
                mode = AutoArmMode.Any;
                return true;
            default:
                mode = default;
                return false;
        }
    }

    private static bool TryParsePositiveFloat(
        XElement element, string attrName, float defaultValue, Identifier prefabId, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add($"item \"{prefabId}\" has invalid {attrName} \"{raw}\" (expected positive finite number); ignored.");
        value = defaultValue;
        return false;
    }

    private static bool TryParseFiniteFloat(
        XElement element, string attrName, float defaultValue, Identifier prefabId, List<string> errors, out float value)
    {
        string? raw = GetAttribute(element, attrName);
        if (raw is null)
        {
            value = defaultValue;
            return true;
        }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed))
        {
            value = parsed;
            return true;
        }
        errors.Add($"item \"{prefabId}\" has invalid {attrName} \"{raw}\" (expected finite number); ignored.");
        value = defaultValue;
        return false;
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
}
