using System.Globalization;
using System.IO;
using System.Xml.Linq;

namespace TalentsEnemy;

internal enum AttackWeaponFilter : byte
{
    Any = 0,
    Melee = 1,
    Ranged = 2,
    HandheldRanged = 3,
    Turret = 4,
    NoWeapon = 5
}

internal readonly struct NpcStatMod
{
    internal readonly StatTypes StatType;
    internal readonly float Value;

    internal NpcStatMod(StatTypes statType, float value)
    {
        StatType = statType;
        Value = value;
    }
}

internal readonly struct NpcResMult
{
    internal readonly Identifier ResistanceId;
    internal readonly float Multiplier;

    internal NpcResMult(Identifier resistanceId, float multiplier)
    {
        ResistanceId = resistanceId;
        Multiplier = multiplier;
    }

    internal bool Matches(Identifier id, Identifier type)
        => id == ResistanceId || type == ResistanceId;
}

internal sealed class NpcNearbyBlock
{
    internal readonly float DistanceSq;
    internal readonly int MinCount;
    internal readonly double CacheInterval;
    internal readonly NpcStatMod[] Stats;
    internal readonly AbilityFlags[] Flags;
    internal readonly NpcResMult[] AbilityResistances;

    internal NpcNearbyBlock(
        float distance,
        int minCount,
        double cacheInterval,
        NpcStatMod[] stats,
        AbilityFlags[] flags,
        NpcResMult[] abilityResistances)
    {
        DistanceSq = distance * distance;
        MinCount = minCount;
        CacheInterval = cacheInterval;
        Stats = stats;
        Flags = flags;
        AbilityResistances = abilityResistances;
    }

    internal bool HasStat(StatTypes statType)
    {
        for (int i = 0; i < Stats.Length; i++)
        {
            if (Stats[i].StatType == statType) { return true; }
        }
        return false;
    }

    internal bool HasFlag(AbilityFlags flag)
    {
        for (int i = 0; i < Flags.Length; i++)
        {
            if (Flags[i] == flag) { return true; }
        }
        return false;
    }

    internal bool MatchesAbilityRes(Identifier id, Identifier type)
    {
        for (int i = 0; i < AbilityResistances.Length; i++)
        {
            if (AbilityResistances[i].Matches(id, type)) { return true; }
        }
        return false;
    }
}

internal readonly struct NpcAfflictionGrant
{
    internal readonly Identifier AfflictionId;
    internal readonly float Strength;

    internal NpcAfflictionGrant(Identifier afflictionId, float strength)
    {
        AfflictionId = afflictionId;
        Strength = strength;
    }
}

internal readonly struct NpcAllyAura
{
    internal readonly Identifier AfflictionId;
    internal readonly float Amount;
    internal readonly float Interval;
    internal readonly bool AllowSelf;

    internal NpcAllyAura(Identifier afflictionId, float amount, float interval, bool allowSelf)
    {
        AfflictionId = afflictionId;
        Amount = amount;
        Interval = interval;
        AllowSelf = allowSelf;
    }
}

internal readonly struct NpcAttackBonus
{
    internal readonly float AddedDamageMultiplier;
    internal readonly AttackWeaponFilter WeaponType;
    internal readonly bool ExcludeTurret;
    internal readonly bool TargetFullHealth;
    internal readonly float DistanceSq;
    internal readonly int MinCount;
    internal readonly double CacheInterval;

    internal NpcAttackBonus(
        float addedDamageMultiplier,
        AttackWeaponFilter weaponType,
        bool excludeTurret,
        bool targetFullHealth,
        float distance,
        int minCount,
        double cacheInterval)
    {
        AddedDamageMultiplier = addedDamageMultiplier;
        WeaponType = weaponType;
        ExcludeTurret = excludeTurret;
        TargetFullHealth = targetFullHealth;
        DistanceSq = distance > 0f ? distance * distance : 0f;
        MinCount = minCount;
        CacheInterval = cacheInterval;
    }
}

internal sealed class NpcHideWornItems
{
    internal readonly byte DefaultAlpha;
    internal readonly bool KeepInner;
    internal readonly HashSet<Identifier>? KeepIds;
    internal readonly Dictionary<Identifier, byte>? OverrideAlphas;

    internal NpcHideWornItems(
        byte defaultAlpha,
        bool keepInner,
        HashSet<Identifier>? keepIds,
        Dictionary<Identifier, byte>? overrideAlphas)
    {
        DefaultAlpha = defaultAlpha;
        KeepInner = keepInner;
        KeepIds = keepIds;
        OverrideAlphas = overrideAlphas;
    }

    internal bool TryGetTargetAlpha(Identifier itemId, InvSlotType occupiedMask, out byte alpha)
    {
        if (OverrideAlphas is not null && OverrideAlphas.TryGetValue(itemId, out alpha))
        {
            return true;
        }
        if (KeepIds is not null && KeepIds.Contains(itemId))
        {
            alpha = byte.MaxValue;
            return false;
        }
        if (KeepInner && (occupiedMask & InvSlotType.InnerClothes) != 0)
        {
            alpha = byte.MaxValue;
            return false;
        }
        alpha = DefaultAlpha;
        return true;
    }
}

internal sealed class EnemyNpcProfile
{
    internal readonly NpcStatMod[] Stats;
    internal readonly AbilityFlags[] Flags;
    internal readonly NpcResMult[] AbilityResistances;
    internal readonly NpcNearbyBlock[] NearbyBlocks;
    internal readonly NpcAttackBonus[] AttackBonuses;
    internal readonly NpcAfflictionGrant[] SpawnAfflictions;
    internal readonly NpcAllyAura[] AllyAuras;
    internal readonly NpcAfflictionGrant[] OnDeathAllyAfflictions;
    internal readonly NpcHideWornItems? HideWornItems;

    internal readonly bool HasAnyStat;
    internal readonly bool HasAnyFlag;
    internal readonly bool HasAnyAbilityRes;
    internal readonly bool HasAttackBonuses;
    internal readonly bool HasSpawnEffects;

    internal EnemyNpcProfile(
        NpcStatMod[] stats,
        AbilityFlags[] flags,
        NpcResMult[] abilityResistances,
        NpcNearbyBlock[] nearbyBlocks,
        NpcAttackBonus[] attackBonuses,
        NpcAfflictionGrant[] spawnAfflictions,
        NpcAllyAura[] allyAuras,
        NpcAfflictionGrant[] onDeathAllyAfflictions,
        NpcHideWornItems? hideWornItems)
    {
        Stats = stats;
        Flags = flags;
        AbilityResistances = abilityResistances;
        NearbyBlocks = nearbyBlocks;
        AttackBonuses = attackBonuses;
        SpawnAfflictions = spawnAfflictions;
        AllyAuras = allyAuras;
        OnDeathAllyAfflictions = onDeathAllyAfflictions;
        HideWornItems = hideWornItems;

        bool hasStat = stats.Length > 0;
        bool hasFlag = flags.Length > 0;
        bool hasAbilityRes = abilityResistances.Length > 0;
        for (int i = 0; i < nearbyBlocks.Length; i++)
        {
            NpcNearbyBlock b = nearbyBlocks[i];
            if (b.Stats.Length > 0) { hasStat = true; }
            if (b.Flags.Length > 0) { hasFlag = true; }
            if (b.AbilityResistances.Length > 0) { hasAbilityRes = true; }
        }

        HasAnyStat = hasStat;
        HasAnyFlag = hasFlag;
        HasAnyAbilityRes = hasAbilityRes;
        HasAttackBonuses = attackBonuses.Length > 0;
        HasSpawnEffects = spawnAfflictions.Length > 0 || allyAuras.Length > 0;
    }

    internal float GetBaseStatDelta(StatTypes statType)
    {
        float delta = 0f;
        for (int i = 0; i < Stats.Length; i++)
        {
            if (Stats[i].StatType == statType) { delta += Stats[i].Value; }
        }
        return delta;
    }

    internal bool HasBaseFlag(AbilityFlags flag)
    {
        for (int i = 0; i < Flags.Length; i++)
        {
            if (Flags[i] == flag) { return true; }
        }
        return false;
    }

    internal float ApplyBaseAbilityRes(Identifier id, Identifier type, float current)
    {
        for (int i = 0; i < AbilityResistances.Length; i++)
        {
            if (!AbilityResistances[i].Matches(id, type)) { continue; }
            float mult = AbilityResistances[i].Multiplier;
            if (mult == 0f) { return 0f; }
            current *= mult;
        }
        return current;
    }
}

/// <summary>
/// Parses <c>&lt;DeepNpcAbility preset="..."&gt;</c> blocks inside <c>&lt;npc&gt;</c> elements and
/// reusable <c>&lt;Preset name="..." extends="..."&gt;</c> definitions from
/// <c>NPC/deep_npc_abilities.xml</c> across loaded content packages.
///
/// Replaces verbose enemy talent XMLs, dummy talent items, and 0.1s-5s <c>AbilityGroupInterval</c>
/// polling loops with direct O(1) <see cref="HumanPrefab"/>-keyed profiles and lazy nearby caching.
/// </summary>
internal static class EnemyNpcAbilityRules
{
    private const string LogPrefix = "[EnemyNpcAbilities] ";
    private const string PresetFileRelativePath = "NPC/deep_npc_abilities.xml";
    private const string AbilityElementName = "DeepNpcAbility";
    private const double DefaultCacheInterval = 0.9;

    private sealed class ProfileBuilder
    {
        internal readonly List<NpcStatMod> Stats = new();
        internal readonly List<AbilityFlags> Flags = new();
        internal readonly List<NpcResMult> AbilityResistances = new();
        internal readonly List<NpcNearbyBlock> NearbyBlocks = new();
        internal readonly List<NpcAttackBonus> AttackBonuses = new();
        internal readonly List<NpcAfflictionGrant> SpawnAfflictions = new();
        internal readonly List<NpcAllyAura> AllyAuras = new();
        internal readonly List<NpcAfflictionGrant> OnDeathAllyAfflictions = new();
        internal NpcHideWornItems? HideWornItems;

        internal bool IsEmpty =>
            Stats.Count == 0 && Flags.Count == 0 && AbilityResistances.Count == 0 &&
            NearbyBlocks.Count == 0 && AttackBonuses.Count == 0 &&
            SpawnAfflictions.Count == 0 && AllyAuras.Count == 0 && OnDeathAllyAfflictions.Count == 0 &&
            HideWornItems is null;

        internal void MergeFrom(ProfileBuilder other)
        {
            Stats.AddRange(other.Stats);
            Flags.AddRange(other.Flags);
            AbilityResistances.AddRange(other.AbilityResistances);
            NearbyBlocks.AddRange(other.NearbyBlocks);
            AttackBonuses.AddRange(other.AttackBonuses);
            SpawnAfflictions.AddRange(other.SpawnAfflictions);
            AllyAuras.AddRange(other.AllyAuras);
            OnDeathAllyAfflictions.AddRange(other.OnDeathAllyAfflictions);
            if (other.HideWornItems is not null) { HideWornItems = other.HideWornItems; }
        }

        internal EnemyNpcProfile Build() => new(
            Stats.Count > 0 ? Stats.ToArray() : Array.Empty<NpcStatMod>(),
            Flags.Count > 0 ? Flags.ToArray() : Array.Empty<AbilityFlags>(),
            AbilityResistances.Count > 0 ? AbilityResistances.ToArray() : Array.Empty<NpcResMult>(),
            NearbyBlocks.Count > 0 ? NearbyBlocks.ToArray() : Array.Empty<NpcNearbyBlock>(),
            AttackBonuses.Count > 0 ? AttackBonuses.ToArray() : Array.Empty<NpcAttackBonus>(),
            SpawnAfflictions.Count > 0 ? SpawnAfflictions.ToArray() : Array.Empty<NpcAfflictionGrant>(),
            AllyAuras.Count > 0 ? AllyAuras.ToArray() : Array.Empty<NpcAllyAura>(),
            OnDeathAllyAfflictions.Count > 0 ? OnDeathAllyAfflictions.ToArray() : Array.Empty<NpcAfflictionGrant>(),
            HideWornItems);
    }

    private sealed class RawPreset
    {
        internal readonly string Name;
        internal readonly string[] Extends;
        internal readonly XElement Element;
        internal readonly ContentPackage? Package;
        internal ProfileBuilder? Resolved;
        internal bool Resolving;

        internal RawPreset(string name, string[] extends, XElement element, ContentPackage? package)
        {
            Name = name;
            Extends = extends;
            Element = element;
            Package = package;
        }
    }

    private static Dictionary<HumanPrefab, EnemyNpcProfile> _byPrefab = new();
    private static bool[] _activeStatTypes = Array.Empty<bool>();
    private static bool _hasAnyStat;
    private static bool _hasAnyFlag;
    private static bool _hasAnyAbilityRes;
    private static bool _hasAnyAttackBonus;
    private static bool _hasAnySpawnEffects;
    private static bool _hasAnyOnDeathEffects;
    private static bool _hasAnyHideWornItems;

    private static string _lastSignature = string.Empty;
    private static string _lastErrorSignature = string.Empty;

    internal static bool HasAnyProfiles => _byPrefab.Count > 0;
    internal static bool HasAnyStat => _hasAnyStat;
    internal static bool HasAnyFlag => _hasAnyFlag;
    internal static bool HasAnyAbilityRes => _hasAnyAbilityRes;
    internal static bool HasAnyAttackBonus => _hasAnyAttackBonus;
    internal static bool HasAnySpawnEffects => _hasAnySpawnEffects;
    internal static bool HasAnyOnDeathEffects => _hasAnyOnDeathEffects;
    internal static bool HasAnyHideWornItems => _hasAnyHideWornItems;

    internal static bool HasStatType(StatTypes statType)
    {
        int idx = (int)statType;
        bool[] mask = _activeStatTypes;
        return (uint)idx < (uint)mask.Length && mask[idx];
    }

    internal static bool TryGetProfile(Character? character, out EnemyNpcProfile profile)
    {
        if (character is null || character.Removed || character.HumanPrefab is not { } prefab)
        {
            profile = null!;
            return false;
        }
        return _byPrefab.TryGetValue(prefab, out profile!);
    }

    internal static void Warm()
    {
        var errors = new List<(string Message, ContentPackage? Package)>();
        var rawPresets = LoadPresets(errors);
        var resolvedPresets = new Dictionary<string, ProfileBuilder>(StringComparer.OrdinalIgnoreCase);

        foreach (RawPreset raw in rawPresets.Values)
        {
            ProfileBuilder? built = ResolvePreset(raw, rawPresets, resolvedPresets, errors);
            if (built is not null)
            {
                resolvedPresets[raw.Name] = built;
            }
        }

        var byPrefab = new Dictionary<HumanPrefab, EnemyNpcProfile>();
        var statTypeIds = new HashSet<int>();
        int maxStatIdx = -1;
        bool hasStat = false;
        bool hasFlag = false;
        bool hasAbilityRes = false;
        bool hasAttackBonus = false;
        bool hasSpawnEffects = false;
        bool hasOnDeathEffects = false;
        bool hasHideWornItems = false;
        int matchedNpcs = 0;

        foreach (NPCSet set in NPCSet.Sets)
        {
            if (set.Humans.IsDefaultOrEmpty) { continue; }
            foreach (HumanPrefab prefab in set.Humans)
            {
                XElement? el = prefab?.Element;
                if (el is null) { continue; }

                ProfileBuilder? combined = null;
                foreach (XElement child in el.Elements())
                {
                    if (!string.Equals(child.Name.LocalName, AbilityElementName, StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }
                    combined ??= new ProfileBuilder();
                    string owner = $"npc \"{prefab!.Identifier}\" <{AbilityElementName}>";
                    string? presetAttr = GetAttribute(child, "preset");
                    if (!string.IsNullOrWhiteSpace(presetAttr))
                    {
                        string[] presetNames = presetAttr.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
                        for (int i = 0; i < presetNames.Length; i++)
                        {
                            if (resolvedPresets.TryGetValue(presetNames[i], out ProfileBuilder? presetBuilder))
                            {
                                combined.MergeFrom(presetBuilder);
                            }
                            else
                            {
                                errors.Add(($"{owner} references unknown preset \"{presetNames[i]}\"; ignored.", prefab.ContentPackage));
                            }
                        }
                    }

                    ParseContainer(child, combined, owner, prefab!.ContentPackage, errors, allowNearby: true, allowAttackBonus: true);
                }

                if (combined is null || combined.IsEmpty) { continue; }

                EnemyNpcProfile profile = combined.Build();
                byPrefab[prefab!] = profile;
                matchedNpcs++;

                if (profile.HasAnyStat)
                {
                    hasStat = true;
                    RecordStatTypes(profile.Stats, statTypeIds, ref maxStatIdx);
                    for (int i = 0; i < profile.NearbyBlocks.Length; i++)
                    {
                        RecordStatTypes(profile.NearbyBlocks[i].Stats, statTypeIds, ref maxStatIdx);
                    }
                }
                if (profile.HasAnyFlag) { hasFlag = true; }
                if (profile.HasAnyAbilityRes) { hasAbilityRes = true; }
                if (profile.HasAttackBonuses) { hasAttackBonus = true; }
                if (profile.HasSpawnEffects) { hasSpawnEffects = true; }
                if (profile.OnDeathAllyAfflictions.Length > 0) { hasOnDeathEffects = true; }
                if (profile.HideWornItems is not null) { hasHideWornItems = true; }
            }
        }

        bool[] activeStats = maxStatIdx >= 0 ? new bool[maxStatIdx + 1] : Array.Empty<bool>();
        foreach (int id in statTypeIds)
        {
            if (id >= 0 && id < activeStats.Length) { activeStats[id] = true; }
        }

        _byPrefab = byPrefab;
        _activeStatTypes = activeStats;
        _hasAnyStat = hasStat;
        _hasAnyFlag = hasFlag;
        _hasAnyAbilityRes = hasAbilityRes;
        _hasAnyAttackBonus = hasAttackBonus;
        _hasAnySpawnEffects = hasSpawnEffects;
        _hasAnyOnDeathEffects = hasOnDeathEffects;
        _hasAnyHideWornItems = hasHideWornItems;

        ReportErrors(errors);

        string sig = $"{resolvedPresets.Count}|{matchedNpcs}|{statTypeIds.Count}";
        if (sig != _lastSignature)
        {
            _lastSignature = sig;
            DebugConsole.NewMessage(matchedNpcs > 0
                ? $"{LogPrefix}loaded {resolvedPresets.Count} preset(s) across {matchedNpcs} NPC prefab(s)."
                : $"{LogPrefix}no NPC defines <{AbilityElementName}>.");
        }
    }

    internal static void Clear()
    {
        _byPrefab.Clear();
        _byPrefab = new Dictionary<HumanPrefab, EnemyNpcProfile>();
        _activeStatTypes = Array.Empty<bool>();
        _hasAnyStat = false;
        _hasAnyFlag = false;
        _hasAnyAbilityRes = false;
        _hasAnyAttackBonus = false;
        _hasAnySpawnEffects = false;
        _hasAnyOnDeathEffects = false;
        _hasAnyHideWornItems = false;
        _lastSignature = string.Empty;
        _lastErrorSignature = string.Empty;
    }

    private static Dictionary<string, RawPreset> LoadPresets(List<(string Message, ContentPackage? Package)> errors)
    {
        var result = new Dictionary<string, RawPreset>(StringComparer.OrdinalIgnoreCase);
        var scannedDirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        void TryLoadFromPackage(ContentPackage? pkg)
        {
            if (pkg is null || string.IsNullOrWhiteSpace(pkg.Dir)) { return; }
            string dir = pkg.Dir;
            if (!scannedDirs.Add(dir)) { return; }

            string path = Path.Combine(dir, PresetFileRelativePath);
            if (!File.Exists(path)) { return; }

            XDocument doc;
            try
            {
                doc = XDocument.Load(path);
            }
            catch (Exception e)
            {
                errors.Add(($"failed to load {PresetFileRelativePath} from \"{pkg.Name}\": {e.Message}", pkg));
                return;
            }

            XElement? root = doc.Root;
            if (root is null) { return; }

            foreach (XElement presetEl in root.Elements())
            {
                if (!string.Equals(presetEl.Name.LocalName, "Preset", StringComparison.OrdinalIgnoreCase)) { continue; }
                string? name = GetAttribute(presetEl, "name")?.Trim();
                if (string.IsNullOrEmpty(name))
                {
                    errors.Add(($"<Preset> in {path} is missing required \"name\" attribute; ignored.", pkg));
                    continue;
                }
                string? extendsRaw = GetAttribute(presetEl, "extends");
                string[] extends = string.IsNullOrWhiteSpace(extendsRaw)
                    ? Array.Empty<string>()
                    : extendsRaw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

                result[name] = new RawPreset(name, extends, presetEl, pkg);
            }
        }

        TryLoadFromPackage(DeepDivingArmory.Plugin.Package);
        foreach (NPCSet set in NPCSet.Sets)
        {
            TryLoadFromPackage(set.ContentPackage);
        }

        return result;
    }

    private static ProfileBuilder? ResolvePreset(
        RawPreset raw,
        Dictionary<string, RawPreset> allRaw,
        Dictionary<string, ProfileBuilder> resolved,
        List<(string Message, ContentPackage? Package)> errors)
    {
        if (raw.Resolved is not null) { return raw.Resolved; }
        if (raw.Resolving)
        {
            errors.Add(($"cyclic preset inheritance involving \"{raw.Name}\"; ignored.", raw.Package));
            return null;
        }

        raw.Resolving = true;
        var builder = new ProfileBuilder();
        string owner = $"preset \"{raw.Name}\"";

        for (int i = 0; i < raw.Extends.Length; i++)
        {
            string parentName = raw.Extends[i];
            if (allRaw.TryGetValue(parentName, out RawPreset? parentRaw))
            {
                ProfileBuilder? parentBuilt = ResolvePreset(parentRaw, allRaw, resolved, errors);
                if (parentBuilt is not null)
                {
                    builder.MergeFrom(parentBuilt);
                }
            }
            else
            {
                errors.Add(($"{owner} extends unknown preset \"{parentName}\"; ignored.", raw.Package));
            }
        }

        ParseContainer(raw.Element, builder, owner, raw.Package, errors, allowNearby: true, allowAttackBonus: true);

        raw.Resolving = false;
        raw.Resolved = builder;
        return builder;
    }

    private static void ParseContainer(
        XElement container,
        ProfileBuilder target,
        string owner,
        ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors,
        bool allowNearby,
        bool allowAttackBonus)
    {
        foreach (XElement el in container.Elements())
        {
            string name = el.Name.LocalName;
            if (string.Equals(name, "Stat", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseStat(el, $"{owner} <Stat>", pkg, errors, out NpcStatMod stat))
                {
                    target.Stats.Add(stat);
                }
            }
            else if (string.Equals(name, "Flag", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseFlag(el, $"{owner} <Flag>", pkg, errors, out AbilityFlags flag))
                {
                    target.Flags.Add(flag);
                }
            }
            else if (string.Equals(name, "Resistance", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseAbilityRes(el, $"{owner} <Resistance>", pkg, errors, out NpcResMult res))
                {
                    target.AbilityResistances.Add(res);
                }
            }
            else if (allowNearby && string.Equals(name, "NearbyEnemy", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseNearby(el, $"{owner} <NearbyEnemy>", pkg, errors, out NpcNearbyBlock? block) && block is not null)
                {
                    target.NearbyBlocks.Add(block);
                }
            }
            else if (allowAttackBonus && string.Equals(name, "AttackBonus", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseAttackBonus(el, $"{owner} <AttackBonus>", pkg, errors, out NpcAttackBonus bonus))
                {
                    target.AttackBonuses.Add(bonus);
                }
            }
            else if (allowNearby && string.Equals(name, "SpawnAffliction", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseAfflictionGrant(el, "strength", 1f, $"{owner} <SpawnAffliction>", pkg, errors, out NpcAfflictionGrant grant))
                {
                    target.SpawnAfflictions.Add(grant);
                }
            }
            else if (allowNearby && string.Equals(name, "AllyAura", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseAllyAura(el, $"{owner} <AllyAura>", pkg, errors, out NpcAllyAura aura))
                {
                    target.AllyAuras.Add(aura);
                }
            }
            else if (allowNearby && string.Equals(name, "OnDeathAllyAffliction", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseAfflictionGrant(el, "amount", 1f, $"{owner} <OnDeathAllyAffliction>", pkg, errors, out NpcAfflictionGrant grant))
                {
                    target.OnDeathAllyAfflictions.Add(grant);
                }
            }
            else if (allowNearby && string.Equals(name, "HideWornItems", StringComparison.OrdinalIgnoreCase))
            {
                if (TryParseHideWornItems(el, $"{owner} <HideWornItems>", pkg, errors, out NpcHideWornItems? hideRule) && hideRule is not null)
                {
                    target.HideWornItems = hideRule;
                }
            }
            else
            {
                errors.Add(($"{owner} has unknown child <{name}>; ignored.", pkg));
            }
        }
    }

    private static bool TryParseStat(
        XElement el, string owner, ContentPackage? pkg, List<(string Message, ContentPackage? Package)> errors, out NpcStatMod result)
    {
        result = default;
        string? rawType = GetAttribute(el, "type")?.Trim();
        if (string.IsNullOrEmpty(rawType) || !Enum.TryParse(rawType, ignoreCase: true, out StatTypes statType) || !Enum.IsDefined(statType))
        {
            errors.Add(($"{owner} has invalid type \"{rawType}\"; ignored.", pkg));
            return false;
        }
        if (!TryParseRequiredFiniteFloat(el, "value", owner, pkg, errors, out float value)) { return false; }
        if (value == 0f) { return false; }
        result = new NpcStatMod(statType, value);
        return true;
    }

    private static bool TryParseFlag(
        XElement el, string owner, ContentPackage? pkg, List<(string Message, ContentPackage? Package)> errors, out AbilityFlags flag)
    {
        flag = default;
        string? raw = GetAttribute(el, "name")?.Trim();
        if (string.IsNullOrEmpty(raw) || !Enum.TryParse(raw, ignoreCase: true, out flag) || !Enum.IsDefined(flag))
        {
            errors.Add(($"{owner} has invalid name \"{raw}\"; ignored.", pkg));
            return false;
        }
        return true;
    }

    private static bool TryParseAbilityRes(
        XElement el, string owner, ContentPackage? pkg, List<(string Message, ContentPackage? Package)> errors, out NpcResMult result)
    {
        result = default;
        string? rawId = GetAttribute(el, "id")?.Trim();
        if (string.IsNullOrEmpty(rawId))
        {
            errors.Add(($"{owner} is missing id; ignored.", pkg));
            return false;
        }
        if (!TryParseRequiredFiniteFloat(el, "multiplier", owner, pkg, errors, out float mult)) { return false; }
        if (mult < 0f)
        {
            errors.Add(($"{owner} ({rawId}) multiplier must be >= 0, got {mult}; ignored.", pkg));
            return false;
        }
        if (mult == 1f) { return false; }
        result = new NpcResMult(rawId.ToIdentifier(), mult);
        return true;
    }

    private static bool TryParseAfflictionGrant(
        XElement el, string valueAttr, float defaultValue, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out NpcAfflictionGrant grant)
    {
        grant = default;
        string? rawId = GetAttribute(el, "id")?.Trim();
        if (string.IsNullOrEmpty(rawId))
        {
            errors.Add(($"{owner} is missing id; ignored.", pkg));
            return false;
        }
        if (!TryParseOptionalPositiveFloat(el, valueAttr, defaultValue, owner, pkg, errors, out float amount))
        {
            return false;
        }
        grant = new NpcAfflictionGrant(rawId.ToIdentifier(), amount);
        return true;
    }

    private static bool TryParseHideWornItems(
        XElement el, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out NpcHideWornItems? rule)
    {
        rule = null;
        if (!TryParseOptionalAlpha(el, "alpha", 0, owner, pkg, errors, out byte defaultAlpha)) { return false; }
        if (!TryParseOptionalBool(el, "keepinner", true, owner, pkg, errors, out bool keepInner)) { return false; }

        HashSet<Identifier>? keepIds = null;
        Dictionary<Identifier, byte>? overrides = null;

        foreach (XElement child in el.Elements())
        {
            string childName = child.Name.LocalName;
            if (string.Equals(childName, "Keep", StringComparison.OrdinalIgnoreCase))
            {
                string? rawId = GetAttribute(child, "id")?.Trim();
                if (string.IsNullOrEmpty(rawId))
                {
                    errors.Add(($"{owner} <Keep> is missing id; ignored.", pkg));
                    continue;
                }
                keepIds ??= new HashSet<Identifier>();
                keepIds.Add(rawId.ToIdentifier());
            }
            else if (string.Equals(childName, "Override", StringComparison.OrdinalIgnoreCase))
            {
                string? rawId = GetAttribute(child, "id")?.Trim();
                if (string.IsNullOrEmpty(rawId))
                {
                    errors.Add(($"{owner} <Override> is missing id; ignored.", pkg));
                    continue;
                }
                if (!TryParseOptionalAlpha(child, "alpha", byte.MaxValue, $"{owner} <Override>", pkg, errors, out byte alpha))
                {
                    continue;
                }
                overrides ??= new Dictionary<Identifier, byte>();
                overrides[rawId.ToIdentifier()] = alpha;
            }
            else
            {
                errors.Add(($"{owner} has unknown child <{childName}>; ignored.", pkg));
            }
        }

        rule = new NpcHideWornItems(defaultAlpha, keepInner, keepIds, overrides);
        return true;
    }

    private static bool TryParseOptionalAlpha(
        XElement el, string attrName, byte defaultValue, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out byte value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is null) { value = defaultValue; return true; }
        if (int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int parsed) &&
            parsed >= 0 && parsed <= byte.MaxValue)
        {
            value = (byte)parsed;
            return true;
        }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected integer 0..255); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseAllyAura(
        XElement el, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out NpcAllyAura aura)
    {
        aura = default;
        string? rawId = GetAttribute(el, "id")?.Trim();
        if (string.IsNullOrEmpty(rawId))
        {
            errors.Add(($"{owner} is missing id; ignored.", pkg));
            return false;
        }
        if (!TryParseOptionalPositiveFloat(el, "amount", 10f, owner, pkg, errors, out float amount)) { return false; }
        if (!TryParseOptionalPositiveFloat(el, "interval", 1f, owner, pkg, errors, out float interval)) { return false; }
        if (!TryParseOptionalBool(el, "allowself", true, owner, pkg, errors, out bool allowSelf)) { return false; }
        aura = new NpcAllyAura(rawId.ToIdentifier(), amount, interval, allowSelf);
        return true;
    }

    private static bool TryParseNearby(
        XElement el, string owner, ContentPackage? pkg, List<(string Message, ContentPackage? Package)> errors, out NpcNearbyBlock? block)
    {
        block = null;
        if (!TryParseRequiredPositiveFloat(el, "distance", owner, pkg, errors, out float distance)) { return false; }
        if (!TryParseOptionalPositiveInt(el, "count", 1, owner, pkg, errors, out int count)) { return false; }
        if (!TryParseOptionalPositiveFloat(el, "cacheinterval", (float)DefaultCacheInterval, owner, pkg, errors, out float cacheInterval))
        {
            cacheInterval = (float)DefaultCacheInterval;
        }

        var inner = new ProfileBuilder();
        ParseContainer(el, inner, owner, pkg, errors, allowNearby: false, allowAttackBonus: false);
        if (inner.Stats.Count == 0 && inner.Flags.Count == 0 && inner.AbilityResistances.Count == 0)
        {
            errors.Add(($"{owner} declares no stat/flag/resistance child; ignored.", pkg));
            return false;
        }

        block = new NpcNearbyBlock(
            distance, count, cacheInterval,
            inner.Stats.Count > 0 ? inner.Stats.ToArray() : Array.Empty<NpcStatMod>(),
            inner.Flags.Count > 0 ? inner.Flags.ToArray() : Array.Empty<AbilityFlags>(),
            inner.AbilityResistances.Count > 0 ? inner.AbilityResistances.ToArray() : Array.Empty<NpcResMult>());
        return true;
    }

    private static bool TryParseAttackBonus(
        XElement el, string owner, ContentPackage? pkg, List<(string Message, ContentPackage? Package)> errors, out NpcAttackBonus bonus)
    {
        bonus = default;
        if (!TryParseRequiredFiniteFloat(el, "addeddamagemultiplier", owner, pkg, errors, out float added)) { return false; }
        if (added == 0f) { return false; }

        AttackWeaponFilter weaponFilter = AttackWeaponFilter.Any;
        string? wtRaw = GetAttribute(el, "weapontype")?.Trim();
        if (!string.IsNullOrEmpty(wtRaw))
        {
            switch (wtRaw.ToLowerInvariant())
            {
                case "any": weaponFilter = AttackWeaponFilter.Any; break;
                case "melee": weaponFilter = AttackWeaponFilter.Melee; break;
                case "ranged": weaponFilter = AttackWeaponFilter.Ranged; break;
                case "handheldranged": weaponFilter = AttackWeaponFilter.HandheldRanged; break;
                case "turret": weaponFilter = AttackWeaponFilter.Turret; break;
                case "noweapon": weaponFilter = AttackWeaponFilter.NoWeapon; break;
                default:
                    errors.Add(($"{owner} has invalid weapontype \"{wtRaw}\"; ignored.", pkg));
                    return false;
            }
        }

        if (!TryParseOptionalBool(el, "excludeturret", false, owner, pkg, errors, out bool excludeTurret)) { return false; }
        if (!TryParseOptionalBool(el, "targetfullhealth", false, owner, pkg, errors, out bool targetFullHealth)) { return false; }

        float distance = 0f;
        int count = 0;
        if (GetAttribute(el, "distance") is not null)
        {
            if (!TryParseRequiredPositiveFloat(el, "distance", owner, pkg, errors, out distance)) { return false; }
            if (!TryParseOptionalPositiveInt(el, "count", 1, owner, pkg, errors, out count)) { return false; }
        }
        if (!TryParseOptionalPositiveFloat(el, "cacheinterval", (float)DefaultCacheInterval, owner, pkg, errors, out float cacheInterval))
        {
            cacheInterval = (float)DefaultCacheInterval;
        }

        bonus = new NpcAttackBonus(added, weaponFilter, excludeTurret, targetFullHealth, distance, count, cacheInterval);
        return true;
    }

    private static void RecordStatTypes(NpcStatMod[] mods, HashSet<int> set, ref int maxIdx)
    {
        for (int i = 0; i < mods.Length; i++)
        {
            int idx = (int)mods[i].StatType;
            if (idx >= 0)
            {
                set.Add(idx);
                if (idx > maxIdx) { maxIdx = idx; }
            }
        }
    }

    private static void ReportErrors(List<(string Message, ContentPackage? Package)> errors)
    {
        if (errors.Count == 0)
        {
            _lastErrorSignature = string.Empty;
            return;
        }
        errors.Sort((a, b) => string.CompareOrdinal(a.Message, b.Message));
        var sb = new System.Text.StringBuilder();
        for (int i = 0; i < errors.Count; i++)
        {
            if (i > 0) { sb.Append('\n'); }
            sb.Append(errors[i].Message);
        }
        string sig = sb.ToString();
        if (sig == _lastErrorSignature) { return; }
        _lastErrorSignature = sig;
        for (int i = 0; i < errors.Count; i++)
        {
            DebugConsole.ThrowError(LogPrefix + errors[i].Message, contentPackage: errors[i].Package);
        }
    }

    private static Identifier[] ParseIdentifierList(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return Array.Empty<Identifier>(); }
        string[] parts = raw.Split(',');
        var list = new List<Identifier>(parts.Length);
        var seen = new HashSet<Identifier>();
        for (int i = 0; i < parts.Length; i++)
        {
            string trimmed = parts[i].Trim();
            if (trimmed.Length == 0) { continue; }
            Identifier id = trimmed.ToIdentifier();
            if (seen.Add(id)) { list.Add(id); }
        }
        return list.Count > 0 ? list.ToArray() : Array.Empty<Identifier>();
    }

    private static bool TryParseOptionalBool(
        XElement el, string attrName, bool defaultValue, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out bool value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is null) { value = defaultValue; return true; }
        string trimmed = raw.Trim();
        if (string.Equals(trimmed, "true", StringComparison.OrdinalIgnoreCase)) { value = true; return true; }
        if (string.Equals(trimmed, "false", StringComparison.OrdinalIgnoreCase)) { value = false; return true; }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected true/false); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalPositiveInt(
        XElement el, string attrName, int defaultValue, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out int value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is null) { value = defaultValue; return true; }
        if (int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int parsed) && parsed > 0)
        {
            value = parsed;
            return true;
        }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected positive integer); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseOptionalPositiveFloat(
        XElement el, string attrName, float defaultValue, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is null) { value = defaultValue; return true; }
        if (float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected positive finite number); ignored.", pkg));
        value = defaultValue;
        return false;
    }

    private static bool TryParseRequiredPositiveFloat(
        XElement el, string attrName, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is not null &&
            float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed) && parsed > 0f)
        {
            value = parsed;
            return true;
        }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected positive finite number); ignored.", pkg));
        value = 0f;
        return false;
    }

    private static bool TryParseRequiredFiniteFloat(
        XElement el, string attrName, string owner, ContentPackage? pkg,
        List<(string Message, ContentPackage? Package)> errors, out float value)
    {
        string? raw = GetAttribute(el, attrName);
        if (raw is not null &&
            float.TryParse(raw.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed) &&
            float.IsFinite(parsed))
        {
            value = parsed;
            return true;
        }
        errors.Add(($"{owner} has invalid {attrName} \"{raw}\" (expected finite number); ignored.", pkg));
        value = 0f;
        return false;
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
}
