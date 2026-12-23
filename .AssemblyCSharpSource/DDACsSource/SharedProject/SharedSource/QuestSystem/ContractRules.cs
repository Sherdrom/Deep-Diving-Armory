using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal enum ContractContainerScope : byte { None, Weapon, Armor }

internal sealed record ContractExtraReinforcement(string Mission, string EndEvent, string Event);
internal sealed record ContractGroup(string Id, string Terminal, int Order);
internal sealed record ContractTier(
    string Id,
    string Color,
    string RewardItem,
    int RewardCount,
    int Order,
    string IconTexture = "",
    string IconRect = "",
    int Score = 1);
internal sealed record ContractVariant(string[] Missions, string Event, string LabelKey);
internal sealed record ContractDef(
    string Id,
    string Group,
    string Tier,
    string Event,
    string IconItem,
    bool RequireMissionEvent,
    ContractVariant[] Variants,
    int? ScoreOverride = null,
    string[]? BanTags = null,
    string[]? ExemptTags = null,
    ContractContainerScope ContainerScope = ContractContainerScope.None)
{
    internal string[] BanTags { get; } = BanTags ?? [];
    internal string[] ExemptTags { get; } = ExemptTags ?? [];
}

internal sealed class ContractRules
{
    internal readonly Dictionary<string, ContractGroup> Groups = new(StringComparer.OrdinalIgnoreCase);
    internal readonly Dictionary<string, ContractTier> Tiers = new(StringComparer.OrdinalIgnoreCase);
    internal readonly Dictionary<string, ContractDef> Contracts = new(StringComparer.OrdinalIgnoreCase);
    internal readonly Dictionary<string, ContractGroup> GroupsByTerminal = new(StringComparer.OrdinalIgnoreCase);
    internal string DefaultTerminal = "";
    internal string BaseRewardItem = "";
    internal int BaseRewardCount;
    internal ContractGroup[] OrderedGroups = [];
    internal ContractTier[] OrderedTiers = [];
    internal ContractDef[] OrderedContracts = [];
    internal ContractExtraReinforcement[] ExtraReinforcements = [];

    internal static ContractRules Load(string directory)
    {
        string path = Path.Combine(directory, "contracts.xml");
        if (!File.Exists(path)) { return new ContractRules(); }
        XElement root;
        try { root = XElement.Load(path); }
        catch (System.Xml.XmlException ex) { throw new FormatException($"contracts.xml: {ex.Message}", ex); }
        return Parse(root);
    }

    internal static ContractRules Parse(XElement root)
    {
        var rules = new ContractRules();
        if (root.Name != "Contracts") { throw new FormatException($"contracts.xml: expected <Contracts>, found <{root.Name}>"); }

        static string Attr(XElement e, string key)
        {
            foreach (var a in e.Attributes())
            {
                if (a.Name.LocalName.Equals(key, StringComparison.OrdinalIgnoreCase)) { return a.Value.Trim(); }
            }
            return "";
        }
        rules.DefaultTerminal = Attr(root, "terminal");
        rules.BaseRewardItem = Attr(root, "baseRewardItem");
        rules.BaseRewardCount = rules.BaseRewardItem.Length > 0
            ? IntAttr(root, "baseRewardCount", 1, 1, 100)
            : 0;
        static string Required(XElement e, string key) => Attr(e, key) is { Length: > 0 } value
            ? value
            : throw new FormatException($"contracts.xml: missing '{key}' on <{e.Name.LocalName}>");
        static string[] Split(string value) =>
            value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        static int IntAttr(XElement e, string key, int fallback, int min, int max)
        {
            string raw = Attr(e, key);
            if (raw.Length == 0) { return fallback; }
            if (!int.TryParse(raw, out int value) || value < min || value > max)
            { throw new FormatException($"contracts.xml: invalid '{key}'=\"{raw}\" on <{e.Name.LocalName}>"); }
            return value;
        }
        static bool BoolAttr(XElement e, string key, bool fallback = false)
        {
            string raw = Attr(e, key);
            if (raw.Length == 0) { return fallback; }
            return bool.TryParse(raw, out bool value)
                ? value
                : throw new FormatException($"contracts.xml: invalid bool '{key}'=\"{raw}\" on <{e.Name.LocalName}>");
        }

        foreach (var g in root.Element("Groups")?.Elements("Group") ?? [])
        {
            var group = new ContractGroup(Required(g, "id"), Attr(g, "terminal"), IntAttr(g, "order", 0, 0, 999));
            if (!rules.Groups.TryAdd(group.Id, group))
            { throw new FormatException($"contracts.xml: duplicate group '{group.Id}'"); }
            if (group.Terminal.Length > 0 && !rules.GroupsByTerminal.TryAdd(group.Terminal, group))
            { throw new FormatException($"contracts.xml: duplicate terminal '{group.Terminal}'"); }
        }

        foreach (var t in root.Element("Tiers")?.Elements("Tier") ?? [])
        {
            var tier = new ContractTier(
                Required(t, "id"),
                Required(t, "color"),
                Required(t, "rewardItem"),
                IntAttr(t, "rewardCount", 1, 1, 10),
                IntAttr(t, "order", 0, 0, 999),
                Attr(t, "iconTexture"),
                Attr(t, "iconRect"),
                IntAttr(t, "score", 1, 0, 100));
            if (!rules.Tiers.TryAdd(tier.Id, tier))
            { throw new FormatException($"contracts.xml: duplicate tier '{tier.Id}'"); }
        }

        var ordered = new List<ContractDef>();
        foreach (var c in root.Elements("Contract"))
        {
            string id = Required(c, "id");
            string group = Required(c, "group");
            string tier = Required(c, "tier");
            string ev = Attr(c, "event");
            string icon = Attr(c, "iconItem");
            bool requireMissionEvent = BoolAttr(c, "requireMissionEvent");
            int? scoreOverride = Attr(c, "score").Length > 0 ? IntAttr(c, "score", 0, 0, 100) : null;
            string[] banTags = Split(Attr(c, "banTags"));
            string[] exemptTags = Split(Attr(c, "exemptTags"));
            string scopeRaw = Attr(c, "containerScope");
            var containerScope = scopeRaw.Length == 0
                ? ContractContainerScope.None
                : Enum.TryParse<ContractContainerScope>(scopeRaw, ignoreCase: true, out var parsedScope)
                    ? parsedScope
                    : throw new FormatException($"contracts.xml: invalid containerScope=\"{scopeRaw}\" on contract '{id}'");
            if (!rules.Groups.ContainsKey(group))
            { throw new FormatException($"contracts.xml: unknown group '{group}' on contract '{id}'"); }
            if (!rules.Tiers.ContainsKey(tier))
            { throw new FormatException($"contracts.xml: unknown tier '{tier}' on contract '{id}'"); }

            var variants = new List<ContractVariant>();
            foreach (var v in c.Elements("Variant"))
            {
                string[] missions = Split(Required(v, "mission"));
                if (missions.Length == 0)
                { throw new FormatException($"contracts.xml: empty mission list in variant of '{id}'"); }
                variants.Add(new ContractVariant(missions, Required(v, "event"), Required(v, "labelKey")));
            }
            var def = new ContractDef(id, group, tier, ev, icon, requireMissionEvent, variants.ToArray(), scoreOverride, banTags, exemptTags, containerScope);
            if (!rules.Contracts.TryAdd(def.Id, def))
            { throw new FormatException($"contracts.xml: duplicate contract '{def.Id}'"); }
            ordered.Add(def);
        }

        var extraList = new List<ContractExtraReinforcement>();
        foreach (var r in root.Element("ExtraReinforcements")?.Elements("Reinforcement") ?? [])
        {
            extraList.Add(new ContractExtraReinforcement(
                Required(r, "mission"),
                Attr(r, "endEvent"),
                Required(r, "event")));
        }

        rules.OrderedGroups = rules.Groups.Values.OrderBy(g => g.Order).ThenBy(g => g.Id, StringComparer.OrdinalIgnoreCase).ToArray();
        rules.OrderedTiers = rules.Tiers.Values.OrderByDescending(t => t.Order).ThenBy(t => t.Id, StringComparer.OrdinalIgnoreCase).ToArray();
        rules.OrderedContracts = ordered.ToArray();
        rules.ExtraReinforcements = extraList.ToArray();
        return rules;
    }

    internal bool TryFindExtraReinforcement(IReadOnlySet<string> activeMissions, out ContractExtraReinforcement? reinforcement)
    {
        if (activeMissions.Count > 0)
        {
            foreach (var r in ExtraReinforcements)
            {
                if (activeMissions.Contains(r.Mission))
                {
                    reinforcement = r;
                    return true;
                }
            }
        }
        reinforcement = null;
        return false;
    }

    internal bool TryGetGroupByTerminal(string terminalId, out ContractGroup? group)
    {
        if (string.IsNullOrEmpty(terminalId)) { group = null; return false; }
        return GroupsByTerminal.TryGetValue(terminalId, out group);
    }

    internal bool IsTerminal(string terminalId) =>
        !string.IsNullOrEmpty(terminalId) &&
        ((DefaultTerminal.Length > 0 && DefaultTerminal.Equals(terminalId, StringComparison.OrdinalIgnoreCase)) ||
         GroupsByTerminal.ContainsKey(terminalId));

    internal bool TryResolveEvent(ContractDef def, IReadOnlySet<string> activeMissions, out string eventId, out string labelKey)
    {
        if (def.Variants.Length > 0)
        {
            foreach (var variant in def.Variants)
            {
                foreach (string missionId in variant.Missions)
                {
                    if (activeMissions.Contains(missionId))
                    {
                        eventId = variant.Event;
                        labelKey = variant.LabelKey;
                        return true;
                    }
                }
            }
            if (def.RequireMissionEvent)
            {
                eventId = "";
                labelKey = "";
                return false;
            }
        }
        eventId = def.Event;
        labelKey = "";
        return true;
    }

    internal int GetScore(ContractDef def)
    {
        if (def.ScoreOverride.HasValue) { return def.ScoreOverride.Value; }
        return Tiers.TryGetValue(def.Tier, out var tier) ? tier.Score : 0;
    }

    internal int TotalScore(IEnumerable<string> contractIds)
    {
        int sum = 0;
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (string id in contractIds)
        {
            if (!seen.Add(id)) { continue; }
            if (Contracts.TryGetValue(id, out var def)) { sum += GetScore(def); }
        }
        return sum;
    }

    internal bool HasAnyRewards(IEnumerable<string> contractIds)
    {
        if (BaseRewardItem.Length > 0 && BaseRewardCount > 0) { return true; }
        foreach (string id in contractIds)
        {
            if (Contracts.TryGetValue(id, out var def) && Tiers.TryGetValue(def.Tier, out var tier) && tier.RewardCount > 0)
            {
                return true;
            }
        }
        return false;
    }

    internal Dictionary<string, int> AggregateRewards(IEnumerable<string> contractIds)
    {
        var totals = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        foreach (string id in contractIds)
        {
            if (!Contracts.TryGetValue(id, out var def) || !Tiers.TryGetValue(def.Tier, out var tier)) { continue; }
            totals[tier.RewardItem] = totals.GetValueOrDefault(tier.RewardItem) + tier.RewardCount;
        }
        if (BaseRewardItem.Length > 0 && BaseRewardCount > 0)
        {
            totals[BaseRewardItem] = totals.GetValueOrDefault(BaseRewardItem) + BaseRewardCount;
        }
        return totals;
    }
}
