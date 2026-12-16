using System.Text;
using System.Xml.Linq;

namespace NoInjuryShaking;

/// <summary>
/// Injury penalties an active affliction can switch off. Values are bit flags so one affliction can
/// declare both immunity kinds.
/// </summary>
[Flags]
internal enum InjuryImmunity
{
    None = 0,
    /// <summary>No aim sway while holding an item (<c>AnimController.GetAimWobble</c>).</summary>
    ArmShaking = 1 << 0,
    /// <summary>No movement penalty from limb damage (<c>Character.CalculateMovementPenalty</c>).</summary>
    LegDeceleration = 1 << 1,
}

/// <summary>
/// Afflictions opt out of the injury penalties with XML attributes on their own element:
/// <code>
/// &lt;Affliction identifier="deep_calm_buff" ... deep_noarmshaking="true" deep_nolegdeceleration="true"&gt;
/// </code>
/// While the affliction is active (strength above zero) the character stops swaying when aiming and
/// stops losing movement speed from damaged limbs. Replaces the hardcoded buff list of
/// Lua/Scripts/PeachTechnology/NoInjuryShaking.lua, so new buffs can opt in without touching C#.
///
/// The raw element is private on <see cref="AfflictionPrefab"/>; it is read on the cold path only and
/// cached as <see cref="AfflictionPrefab.UintIdentifier"/> keys, which keeps the per-frame query to
/// one dictionary lookup per active affliction.
/// </summary>
internal static class NoInjuryShakingRules
{
    private const string LogPrefix = "[NoInjuryShaking] ";
    private const string ArmShakingAttribute = "deep_noarmshaking";
    private const string LegDecelerationAttribute = "deep_nolegdeceleration";

    /// <summary>
    /// Talent/equipment marker granted by AdjustEquipmentStatvalue.lua while a QBZ rifle is held.
    /// Like the Lua original it only suppresses the aim sway, not the movement penalty.
    /// </summary>
    internal static readonly Identifier StableShootingMarker = new("deep_stable_shooting");

    // The two afflictions the Lua hardcoded. Used only when the game's config element cannot be read,
    // so an engine API change cannot silently drop the painkiller buff.
    private static readonly string[] LegacyImmunities =
    {
        "deep_calm_buff",
        "deep_contract_harsh_training_detect"
    };

    private static readonly FieldInfo? ConfigElementField =
        AccessTools.Field(typeof(AfflictionPrefab), "configElement");

    // Swap the whole dictionary instead of mutating it: readers always see a complete rule set.
    private static Dictionary<uint, InjuryImmunity> _immunities = new();
    private static string _lastSignature = string.Empty;
    private static bool _legacyFallbackReported;

    internal static bool HasAny => _immunities.Count > 0;

    internal static bool TryGet(uint prefabId, out InjuryImmunity immunity)
        => _immunities.TryGetValue(prefabId, out immunity);

    /// <summary>
    /// Rebuilds the cache. Called after content load and at every round start: OnContentLoaded fires
    /// per content package, so afflictions from packages loaded after ours only exist at round start.
    /// </summary>
    internal static void Warm()
    {
        var immunities = new Dictionary<uint, InjuryImmunity>();
        var reported = new List<string>();

        if (ConfigElementField is null)
        {
            BuildLegacyFallback(immunities, reported);
        }
        else
        {
            foreach (AfflictionPrefab prefab in AfflictionPrefab.Prefabs)
            {
                if (prefab is null || prefab.UintIdentifier == 0) { continue; }
                if (ConfigElementField.GetValue(prefab) is not ContentXElement element) { continue; }
                if (!TryParse(element, prefab, out InjuryImmunity immunity)) { continue; }
                immunities[prefab.UintIdentifier] = immunity;
                reported.Add(Format(prefab.Identifier, immunity));
            }
        }

        _immunities = immunities;

        string signature = string.Join("; ", reported);
        if (signature == _lastSignature) { return; }
        _lastSignature = signature;
        DebugConsole.NewMessage(signature.Length > 0
            ? $"{LogPrefix}{immunities.Count} affliction(s) suppress injury penalties: {LogSummary.Shorten(signature)}"
            : $"{LogPrefix}no affliction defines {ArmShakingAttribute}/{LegDecelerationAttribute}; injury penalties stay vanilla.");
    }

    private static void BuildLegacyFallback(Dictionary<uint, InjuryImmunity> immunities, List<string> reported)
    {
        if (!_legacyFallbackReported)
        {
            _legacyFallbackReported = true;
            DebugConsole.ThrowError(LogPrefix +
                "AfflictionPrefab.configElement not found, so deep_noarmshaking/deep_nolegdeceleration cannot be read. " +
                "Falling back to the two afflictions the Lua hardcoded (both immunities).");
        }

        const InjuryImmunity both = InjuryImmunity.ArmShaking | InjuryImmunity.LegDeceleration;
        foreach (string identifier in LegacyImmunities)
        {
            if (!AfflictionPrefab.Prefabs.TryGet(identifier, out AfflictionPrefab? prefab)) { continue; }
            if (prefab.UintIdentifier == 0) { continue; }
            immunities[prefab.UintIdentifier] = both;
            reported.Add(Format(prefab.Identifier, both));
        }
    }

    private static bool TryParse(ContentXElement element, AfflictionPrefab prefab, out InjuryImmunity immunity)
    {
        immunity = InjuryImmunity.None;

        XAttribute? arms = element.GetAttribute(ArmShakingAttribute);
        XAttribute? legs = element.GetAttribute(LegDecelerationAttribute);
        if (arms is null && legs is null) { return false; }

        if (arms is not null && IsEnabled(arms.Value, prefab, element, ArmShakingAttribute))
        {
            immunity |= InjuryImmunity.ArmShaking;
        }
        if (legs is not null && IsEnabled(legs.Value, prefab, element, LegDecelerationAttribute))
        {
            immunity |= InjuryImmunity.LegDeceleration;
        }
        return immunity != InjuryImmunity.None;
    }

    private static bool IsEnabled(string value, AfflictionPrefab prefab, ContentXElement element, string attribute)
    {
        string trimmed = value.Trim();
        if (trimmed.Equals("true", StringComparison.OrdinalIgnoreCase)) { return true; }
        if (trimmed.Equals("false", StringComparison.OrdinalIgnoreCase)) { return false; }

        // Fail safe: a typo must not grant immunity silently.
        DebugConsole.ThrowError(
            $"{LogPrefix}affliction \"{prefab.Identifier}\" has an invalid {attribute}=\"{value}\" " +
            "(expected true or false); the attribute is ignored.",
            contentPackage: element.ContentPackage);
        return false;
    }

    private static string Format(Identifier affliction, InjuryImmunity immunity)
    {
        var builder = new StringBuilder(affliction.Value).Append('(');
        bool first = true;
        if ((immunity & InjuryImmunity.ArmShaking) != 0)
        {
            builder.Append("arms");
            first = false;
        }
        if ((immunity & InjuryImmunity.LegDeceleration) != 0)
        {
            if (!first) { builder.Append(','); }
            builder.Append("legs");
        }
        return builder.Append(')').ToString();
    }
}
