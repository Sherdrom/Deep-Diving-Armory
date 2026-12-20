using System.Text;
using System.Xml.Linq;

namespace AfflictionRestriction;

/// <summary>
/// One restriction parsed from an affliction element:
/// <c>deep_onlyaffectcharacter="Human,..."</c> and/or <c>deep_onlyaffectlimbs="Head,..."</c>.
///
/// A null list means the attribute was absent (no restriction on that axis). An empty list means
/// the attribute was present but unusable, which fails closed: the affliction is never applied.
/// A typo therefore cannot silently turn a fatal headshot into a free hit on every limb.
/// </summary>
internal readonly struct AfflictionRestrictionRule
{
    private const string CharactersAttribute = "deep_onlyaffectcharacter";
    private const string LimbsAttribute = "deep_onlyaffectlimbs";

    internal readonly Identifier Affliction;

    private readonly Identifier[]? allowedSpecies;
    private readonly LimbType[]? allowedLimbs;

    internal AfflictionRestrictionRule(Identifier affliction, Identifier[]? allowedSpecies, LimbType[]? allowedLimbs)
    {
        Affliction = affliction;
        this.allowedSpecies = allowedSpecies;
        this.allowedLimbs = allowedLimbs;
    }

    internal bool IsUnrestricted => allowedSpecies is null && allowedLimbs is null;

    /// <summary>True when this application is allowed by the rule.</summary>
    internal bool Allows(Character? character, Limb? limb)
    {
        if (allowedLimbs is not null && !AllowsLimb(limb)) { return false; }
        if (allowedSpecies is not null && !AllowsSpecies(character)) { return false; }
        return true;
    }

    private bool AllowsLimb(Limb? limb)
    {
        LimbType limbType = limb?.type ?? LimbType.None;
        LimbType[] limbs = allowedLimbs!;
        for (int i = 0; i < limbs.Length; i++)
        {
            if (limbs[i] == limbType) { return true; }
        }
        return false;
    }

    private bool AllowsSpecies(Character? character)
    {
        if (character is null) { return false; }
        Identifier speciesName = character.SpeciesName;
        Identifier[] species = allowedSpecies!;
        for (int i = 0; i < species.Length; i++)
        {
            if (species[i] == speciesName) { return true; }
        }
        return false;
    }

    /// <summary>Parses the two attributes; returns false when neither is present or both are wildcards.</summary>
    internal static bool TryParse(ContentXElement element, AfflictionPrefab prefab, out AfflictionRestrictionRule rule)
    {
        rule = default;

        XAttribute? characters = element.GetAttribute(CharactersAttribute);
        XAttribute? limbs = element.GetAttribute(LimbsAttribute);
        if (characters is null && limbs is null) { return false; }

        Identifier[]? species = characters is null
            ? null
            : ParseSpecies(characters.Value, prefab, element);
        LimbType[]? limbTypes = limbs is null
            ? null
            : ParseLimbs(limbs.Value, prefab, element);

        rule = new AfflictionRestrictionRule(prefab.Identifier, species, limbTypes);
        return !rule.IsUnrestricted;
    }

    private static Identifier[]? ParseSpecies(string value, AfflictionPrefab prefab, ContentXElement element)
    {
        if (IsWildcard(value)) { return null; }

        string[] parts = value.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (parts.Length == 0)
        {
            ReportInvalidValue(prefab, element, CharactersAttribute, value,
                "expected a comma-separated list of species names such as \"Human\".");
            return Array.Empty<Identifier>(); // fail closed
        }

        Identifier[] species = new Identifier[parts.Length];
        for (int i = 0; i < parts.Length; i++)
        {
            if (IsWildcard(parts[i])) { return null; }
            species[i] = parts[i].ToIdentifier();
        }
        return species;
    }

    private static LimbType[]? ParseLimbs(string value, AfflictionPrefab prefab, ContentXElement element)
    {
        if (IsWildcard(value)) { return null; }

        string[] parts = value.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (parts.Length == 0)
        {
            ReportInvalidValue(prefab, element, LimbsAttribute, value,
                "expected a comma-separated list of limb types such as \"Head\" (use \"None\" for whole-body afflictions).");
            return Array.Empty<LimbType>(); // fail closed
        }

        LimbType[] limbs = new LimbType[parts.Length];
        for (int i = 0; i < parts.Length; i++)
        {
            if (IsWildcard(parts[i])) { return null; }
            if (!Enum.TryParse(parts[i], ignoreCase: true, out LimbType limbType) || !Enum.IsDefined(limbType))
            {
                ReportInvalidValue(prefab, element, LimbsAttribute, value,
                    $"\"{parts[i]}\" is not a LimbType.");
                return Array.Empty<LimbType>(); // fail closed
            }
            limbs[i] = limbType;
        }
        return limbs;
    }

    private static bool IsWildcard(string value)
    {
        string trimmed = value.Trim();
        return trimmed == "*"
            || trimmed.Equals("any", StringComparison.OrdinalIgnoreCase)
            || trimmed.Equals("all", StringComparison.OrdinalIgnoreCase);
    }

    private static void ReportInvalidValue(AfflictionPrefab prefab, ContentXElement element, string attribute, string value, string detail)
    {
        DebugConsole.ThrowError(
            $"[AfflictionRestriction] affliction \"{prefab.Identifier}\" has an invalid {attribute}=\"{value}\" ({detail}). " +
            "The affliction is blocked to avoid applying it without the intended restriction.",
            contentPackage: element.ContentPackage);
    }

    public override string ToString()
    {
        var builder = new StringBuilder();
        builder.Append(Affliction).Append(" chars=[");
        AppendSpecies(builder);
        builder.Append("] limbs=[");
        AppendLimbs(builder);
        builder.Append(']');
        return builder.ToString();
    }

    private void AppendSpecies(StringBuilder builder)
    {
        if (allowedSpecies is null) { builder.Append('*'); return; }
        for (int i = 0; i < allowedSpecies.Length; i++)
        {
            if (i > 0) { builder.Append(','); }
            builder.Append(allowedSpecies[i].Value);
        }
    }

    private void AppendLimbs(StringBuilder builder)
    {
        if (allowedLimbs is null) { builder.Append('*'); return; }
        for (int i = 0; i < allowedLimbs.Length; i++)
        {
            if (i > 0) { builder.Append(','); }
            builder.Append(allowedLimbs[i]);
        }
    }
}
