using System.Globalization;
using System.Xml.Linq;

namespace DeepArmor;

internal enum DeepArmorMaterial : byte
{
    Metal = 0,
    Composite = 1,
    Ceramic = 2,
}

internal sealed class DeepArmorRule
{
    internal uint PrefabUintId;
    internal Identifier PrefabId;
    internal DeepArmorMaterial Material;
    internal int Level;
    internal float RicochetChance;
    internal int ForcePenOverride;
    internal float AfterEffectMultiplier;
    internal float PenResistance;
    internal bool IgnoreDamage;
    internal float MaxHits;
    internal float MaxCondition;
    internal float CeramicDamageFactor;
    internal float LinearDamageStep;
    internal bool EnableCorrection;
    internal Identifier CorrectionAfflictionId;
    internal AfflictionPrefab? CorrectionPrefab;
    internal float CorrectionMultiplier;
    internal bool IsPlateCarrier;
    internal bool IsHelmet;
    internal bool ClampPen;
    internal ulong ProtectionMask;
    internal bool TargetsAny;
    internal Identifier SingleTargetId;
    internal Identifier[]? MultiTargetIds;
    internal bool PlaySound;
    internal string RicochetSoundPath = string.Empty;
    internal float SoundRange;

    internal bool ProtectsLimb(LimbType limbType)
    {
        int bit = (int)limbType;
        return bit >= 0 && bit < 64 && (ProtectionMask & (1UL << bit)) != 0UL;
    }

    internal bool MatchesAffliction(Affliction aff)
    {
        if (TargetsAny) { return true; }
        Identifier id = aff.Identifier;
        Identifier type = aff.Prefab.AfflictionType;

        if (!SingleTargetId.IsEmpty)
        {
            return id == SingleTargetId || type == SingleTargetId;
        }

        if (MultiTargetIds is { Length: > 0 } list)
        {
            for (int i = 0; i < list.Length; i++)
            {
                Identifier req = list[i];
                if (id == req || type == req) { return true; }
            }
        }
        return false;
    }
}

/// <summary>
/// Parses &lt;DeepArmor ... /&gt; elements on all loaded ItemPrefabs and builds O(1) lookup tables
/// (indexed by ItemPrefab.UintIdentifier) with precomputed LimbType bitmasks, durability constants,
/// and resolved AfflictionPrefabs.
/// Replaces Lua/Scripts/AliceTechnology/armorconfigs.lua + VCEFramework.lua + configmisc.lua.
/// </summary>
internal static class DeepArmorRules
{
    private const string LogPrefix = "[DeepArmor] ";
    private const string ElementName = "DeepArmor";
    private const string DefaultRicochetRelativePath = "jobgear/sound/ricochet.ogg";

    private static readonly Dictionary<uint, DeepArmorRule> ByPrefabUintId = new();
    private static readonly Dictionary<Identifier, DeepArmorRule> ByPrefabId = new();
    private static string? _lastLogSignature;

    internal static bool HasRules => ByPrefabUintId.Count > 0;

    internal static bool TryGet(uint prefabUintId, out DeepArmorRule rule) =>
        ByPrefabUintId.TryGetValue(prefabUintId, out rule!);

    internal static bool TryGet(Identifier prefabId, out DeepArmorRule rule) =>
        ByPrefabId.TryGetValue(prefabId, out rule!);

    internal static void Warm(bool contentFinal = false)
    {
        ByPrefabUintId.Clear();
        ByPrefabId.Clear();

        string defaultSoundPath = ResolveDefaultSoundPath();
        int carrierCount = 0;
        int plateCount = 0;
        int helmetCount = 0;
        List<string> missingCorrections = new();

        foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
        {
            ContentXElement? cfg = prefab.ConfigElement;
            if (cfg is null) { continue; }

            ContentXElement? armorEl = FindDeepArmorElement(cfg);
            if (armorEl?.Element is not { } xel) { continue; }

            DeepArmorRule rule = ParseRule(prefab, armorEl, xel, defaultSoundPath);

            if (rule.EnableCorrection && !rule.CorrectionAfflictionId.IsEmpty)
            {
                if (AfflictionPrefab.Prefabs.TryGet(rule.CorrectionAfflictionId, out AfflictionPrefab? affPrefab))
                {
                    rule.CorrectionPrefab = affPrefab;
                }
                else if (contentFinal)
                {
                    missingCorrections.Add($"{prefab.Identifier}->{rule.CorrectionAfflictionId}");
                }
            }

            ByPrefabUintId[prefab.UintIdentifier] = rule;
            ByPrefabId[prefab.Identifier] = rule;

            if (rule.IsPlateCarrier) { carrierCount++; }
            else if (rule.ProtectionMask == 0UL) { plateCount++; }
            else { helmetCount++; }
        }

        if (contentFinal && missingCorrections.Count > 0)
        {
            DebugConsole.AddWarning(LogPrefix + "unknown deep_correctionaffliction reference(s): " + string.Join(", ", missingCorrections));
        }

        string sig = $"{ByPrefabUintId.Count}:{carrierCount}:{plateCount}:{helmetCount}:{missingCorrections.Count}";
        if (sig != _lastLogSignature)
        {
            _lastLogSignature = sig;
            if (ByPrefabUintId.Count > 0)
            {
                DebugConsole.NewMessage(
                    LogPrefix + $"loaded {ByPrefabUintId.Count} <DeepArmor> prefab(s) " +
                    $"(carriers={carrierCount}, plates={plateCount}, helmets/suits={helmetCount}).");
            }
        }
    }

    internal static void Clear()
    {
        ByPrefabUintId.Clear();
        ByPrefabId.Clear();
        _lastLogSignature = null;
    }

    private static ContentXElement? FindDeepArmorElement(ContentXElement itemElement)
    {
        foreach (ContentXElement child in itemElement.Elements())
        {
            if (string.Equals(child.Name.LocalName, ElementName, StringComparison.OrdinalIgnoreCase))
            {
                return child;
            }
        }
        return null;
    }

    private static DeepArmorRule ParseRule(ItemPrefab prefab, ContentXElement contentEl, XElement xel, string defaultSoundPath)
    {
        string rawType = (GetAttribute(xel, "deep_type") ?? "metal").Trim().ToLowerInvariant();
        DeepArmorMaterial material = rawType switch
        {
            "composite" => DeepArmorMaterial.Composite,
            "ceramic" => DeepArmorMaterial.Ceramic,
            _ => DeepArmorMaterial.Metal,
        };

        int level = ParseInt(GetAttribute(xel, "deep_level"), 0);
        float ricochetChance = Math.Clamp(ParseFloat(GetAttribute(xel, "deep_ricochetchance"), 0f), 0f, 1f);
        int forcePenOverride = ParseInt(GetAttribute(xel, "deep_forcepenoverride"), 2);
        if (forcePenOverride <= 0) { forcePenOverride = 2; }

        float afterEffect = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_aftereffectmultiplier"), 1f));
        float penResistance = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_penresistance"), 0f));
        bool ignoreDamage = ParseBool(GetAttribute(xel, "deep_ignoredamage"), false);
        float maxHits = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_maxhits"), 0f));
        float maxCondition = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_maxcondition"), 0f));

        float linearStep = (!ignoreDamage && maxHits > 0f && maxCondition > 0f) ? (maxCondition / maxHits) : 0f;
        float ceramicFactor = (!ignoreDamage && maxHits > 0f && maxCondition > 0f) ? (maxCondition * maxCondition / maxHits) : 0f;

        bool enableCorrection = ParseBool(GetAttribute(xel, "deep_enablecorrection"), false);
        string? rawCorrId = GetAttribute(xel, "deep_correctionaffliction");
        Identifier corrId = !string.IsNullOrWhiteSpace(rawCorrId) ? new Identifier(rawCorrId.Trim()) : Identifier.Empty;
        float corrMult = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_correctionmultiplier"), 0f));

        bool isPlateCarrier = ParseBool(GetAttribute(xel, "deep_isplatecarrier"), false);
        bool isHelmet = ParseBool(GetAttribute(xel, "deep_ishelmet"), false);
        bool clampPen = ParseBool(GetAttribute(xel, "deep_clamppen"), false);

        ulong protectionMask = ParseLimbMask(GetAttribute(xel, "deep_protectionarea"), prefab.Identifier);
        ParseTargets(GetAttribute(xel, "deep_targetidentifiers") ?? GetAttribute(xel, "deep_targetidentifier"),
            out bool targetsAny, out Identifier singleTarget, out Identifier[]? multiTargets);

        bool playSound = ParseBool(GetAttribute(xel, "deep_playsound"), true);
        float soundRange = MathF.Max(0f, ParseFloat(GetAttribute(xel, "deep_soundrange"), 3200f));
        string soundPath = ResolveSoundPath(GetAttribute(xel, "deep_ricochetsound"), contentEl.ContentPackage, defaultSoundPath);

        return new DeepArmorRule
        {
            PrefabUintId = prefab.UintIdentifier,
            PrefabId = prefab.Identifier,
            Material = material,
            Level = level,
            RicochetChance = ricochetChance,
            ForcePenOverride = forcePenOverride,
            AfterEffectMultiplier = afterEffect,
            PenResistance = penResistance,
            IgnoreDamage = ignoreDamage,
            MaxHits = maxHits,
            MaxCondition = maxCondition,
            CeramicDamageFactor = ceramicFactor,
            LinearDamageStep = linearStep,
            EnableCorrection = enableCorrection,
            CorrectionAfflictionId = corrId,
            CorrectionMultiplier = corrMult,
            IsPlateCarrier = isPlateCarrier,
            IsHelmet = isHelmet,
            ClampPen = clampPen,
            ProtectionMask = protectionMask,
            TargetsAny = targetsAny,
            SingleTargetId = singleTarget,
            MultiTargetIds = multiTargets,
            PlaySound = playSound,
            RicochetSoundPath = soundPath,
            SoundRange = soundRange,
        };
    }

    private static ulong ParseLimbMask(string? raw, Identifier itemId)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return 0UL; }
        ulong mask = 0UL;
        string[] parts = raw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        for (int i = 0; i < parts.Length; i++)
        {
            if (Enum.TryParse(parts[i], ignoreCase: true, out LimbType lt))
            {
                int bit = (int)lt;
                if (bit >= 0 && bit < 64) { mask |= 1UL << bit; }
            }
            else
            {
            DebugConsole.AddWarning(LogPrefix + $"item '{itemId}' has unknown LimbType '{parts[i]}' in deep_protectionarea.");
            }
        }
        return mask;
    }

    private static void ParseTargets(string? raw, out bool targetsAny, out Identifier singleTarget, out Identifier[]? multiTargets)
    {
        targetsAny = false;
        singleTarget = Identifier.Empty;
        multiTargets = null;

        if (string.IsNullOrWhiteSpace(raw))
        {
            singleTarget = new Identifier("gunshotwound");
            return;
        }

        string[] parts = raw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (parts.Length == 0)
        {
            singleTarget = new Identifier("gunshotwound");
            return;
        }

        for (int i = 0; i < parts.Length; i++)
        {
            if (string.Equals(parts[i], "any", StringComparison.OrdinalIgnoreCase))
            {
                targetsAny = true;
                return;
            }
        }

        if (parts.Length == 1)
        {
            singleTarget = new Identifier(parts[0]);
            return;
        }

        multiTargets = new Identifier[parts.Length];
        for (int i = 0; i < parts.Length; i++)
        {
            multiTargets[i] = new Identifier(parts[i]);
        }
    }

    private static string ResolveDefaultSoundPath()
    {
        string? dir = DeepDivingArmory.Plugin.Package?.Dir;
        if (string.IsNullOrWhiteSpace(dir)) { return string.Empty; }
        return Path.GetFullPath(Path.Combine(dir, DefaultRicochetRelativePath));
    }

    private static string ResolveSoundPath(string? raw, ContentPackage? pkg, string defaultSoundPath)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return defaultSoundPath; }

        string trimmed = raw.Trim();
        if (trimmed.Contains("%ModDir%", StringComparison.OrdinalIgnoreCase))
        {
            string? modDir = pkg?.Dir ?? DeepDivingArmory.Plugin.Package?.Dir;
            if (!string.IsNullOrWhiteSpace(modDir))
            {
                trimmed = trimmed.Replace("%ModDir%", modDir, StringComparison.OrdinalIgnoreCase);
            }
        }
        else if (!Path.IsPathRooted(trimmed))
        {
            string? modDir = pkg?.Dir ?? DeepDivingArmory.Plugin.Package?.Dir;
            if (!string.IsNullOrWhiteSpace(modDir))
            {
                trimmed = Path.Combine(modDir, trimmed);
            }
        }

        try { return Path.GetFullPath(trimmed); }
        catch { return defaultSoundPath; }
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

    private static float ParseFloat(string? raw, float fallback) =>
        !string.IsNullOrWhiteSpace(raw) &&
        float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float v) &&
        float.IsFinite(v)
            ? v
            : fallback;
}
