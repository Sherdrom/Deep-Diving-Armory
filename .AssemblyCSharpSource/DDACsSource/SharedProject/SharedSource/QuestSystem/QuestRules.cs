using System.Globalization;
using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal enum ObjectiveType { DeliverItem, KillTag, ReachLocation, Custom, CompleteMission, DeliverMarks }
internal enum QuestStatus { Locked, Available, Active, Ready, Completed }
internal enum QuestAction : byte { Sync, Accept, Abandon, Submit, Deliver, Dispatch }
internal sealed record Publisher(string Id, string Identifier, string[] Tags, string Texture, string SourceRect, string Color, string Faction, bool RemoteOnly = false, string UnlockQuest = "");
internal sealed record Objective(string Id, ObjectiveType Type, string Target, int Count, bool Dispatch = true, bool DispatchAfterObjectives = false, bool FailQuestOnMissionFail = false, bool InCombatZone = false, int MinContractScore = 0);
internal sealed record TrustRequirement(string Npc, int Count);
internal sealed record ItemAmount(string Id, int Count, float Condition = 1f, bool ToShip = false, bool InCrate = false, bool PerPlayer = false);
internal sealed record Rewards(int Marks, int Trust, IReadOnlyDictionary<string, int> Reputation, ItemAmount[] Items, string[] Unlock,
    IReadOnlyDictionary<string, int>? OpposingReputation = null);
internal sealed record Quest(string Id, string Npc, string Category, bool Repeatable, bool Remote,
    string[] Requires, TrustRequirement[] Trust, Objective[] Objectives, Rewards Rewards, int MinDifficulty = 0, int MinZone = 0,
    ItemAmount[]? OnAcceptItems = null);

internal sealed class QuestRules
{
    internal readonly Dictionary<string, Publisher> Npcs = new();
    internal readonly Dictionary<string, Quest> Quests = new();

    internal bool IsRemoteOnly(string npcId)
        => Npcs.TryGetValue(npcId, out var npc) && npc.RemoteOnly;

    internal IEnumerable<Publisher> NpcsUnlockedBy(string questId)
        => Npcs.Values.Where(n => n.UnlockQuest == questId);

    internal static QuestRules Load(string directory)
    {
        var files = Directory.EnumerateFiles(directory, "quests*.xml", new EnumerationOptions
            { MatchCasing = MatchCasing.CaseInsensitive, AttributesToSkip = 0, IgnoreInaccessible = false })
            .Where(path => Path.GetFileName(path).Equals("quests.xml", StringComparison.OrdinalIgnoreCase) ||
                Path.GetFileName(path).StartsWith("quests_", StringComparison.OrdinalIgnoreCase))
            .OrderBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase).ThenBy(Path.GetFileName, StringComparer.Ordinal).ToArray();
        if (files.Length == 0) { throw new FormatException($"{directory}: no quests.xml or quests_*.xml"); }
        return Parse(XElement.Load(Path.Combine(directory, "npcs.xml")), files.Select(path =>
        {
            try { return XElement.Load(path, LoadOptions.SetBaseUri); }
            catch (System.Xml.XmlException ex) { throw new FormatException($"{Path.GetFileName(path)}: {ex.Message}", ex); }
        }).ToArray());
    }

    internal static QuestRules Parse(XElement npcs, params XElement[] questFiles)
    {
        var rules = new QuestRules();
        static string Attr(XElement e, string key) => ((string?)e.Attribute(key) ?? "").Trim();
        static string Required(XElement e, string key) => Attr(e, key) is { Length: > 0 } value ? value :
            throw new FormatException($"Missing {key} on {e.Name}");
        static string[] Split(string value) => value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        static int Number(XElement e, string name, int fallback = 0, int min = 0, int max = int.MaxValue)
        {
            int value = (int?)e.Attribute(name) ?? fallback;
            return value >= min && value <= max ? value : throw new FormatException($"Invalid {name} on {e}");
        }
        if (npcs.Name != "Npcs") { throw new FormatException("npcs.xml: expected <Npcs>"); }
        if (questFiles.Length == 0) { throw new FormatException("Expected quests.xml or quests_*.xml"); }
        foreach (var n in npcs.Elements("Npc"))
        {
            var npc = new Publisher(Required(n, "id"), Attr(n, "npcIdentifier"), Split(Attr(n, "tags")),
                Attr(n, "texture"), Attr(n, "sourcerect"), Attr(n, "color"), Required(n, "faction"),
                (bool?)n.Attribute("remoteOnly") ?? false, Attr(n, "unlockQuest"));
            if (!npc.RemoteOnly && npc.Identifier == "" && npc.Tags.Length == 0) { throw new FormatException($"No NPC match on {npc.Id}"); }
            rules.Npcs.Add(npc.Id, npc);
        }
        var sources = new Dictionary<string, string>();
        IEnumerable<XElement> QuestElements()
        {
            for (int i = 0; i < questFiles.Length; i++)
            {
                var file = questFiles[i];
                string name = file.BaseUri.Length > 0 ? Path.GetFileName(new Uri(file.BaseUri).LocalPath) : $"questFiles[{i}]";
                if (file.Name != "Quests") { throw new FormatException($"{name}: expected <Quests>, found <{file.Name}>"); }
                foreach (var q in file.Elements("Quest"))
                {
                    string id = Required(q, "id");
                    if (!sources.TryAdd(id, name)) { throw new FormatException($"{name}: duplicate quest '{id}' (also in {sources[id]})"); }
                    yield return q;
                }
            }
        }

        foreach (var q in QuestElements())
        {
            string id = Required(q, "id"), npc = Required(q, "npc"), category = Required(q, "category");
            var pre = q.Element("Prerequisites");
            var rewards = q.Element("Rewards") ?? new XElement("Rewards");
            var objectives = q.Element("Objectives")?.Elements().Select(o =>
            {
                string kind = (string?)o.Attribute("type") ?? o.Name.LocalName;
                if (!Enum.TryParse<ObjectiveType>(kind, true, out var type) || !Enum.IsDefined(type)) { throw new FormatException($"Unknown objective {kind}"); }
                bool dispatch = (bool?)o.Attribute("dispatch") ?? true;
                bool dispatchAfterObjectives = (bool?)o.Attribute("dispatchAfterObjectives") ?? false;
                bool failQuestOnMissionFail = (bool?)o.Attribute("failQuestOnMissionFail") ?? false;
                bool inCombatZone = (bool?)o.Attribute("inCombatZone") ?? false;
                int minContractScore = Number(o, "minContractScore", 0, 0, 1000);
                string target = type == ObjectiveType.DeliverMarks ? Attr(o, "target") is { Length: > 0 } t ? t : "marks" : Required(o, "target");
                int maxCount = type == ObjectiveType.DeliverMarks ? int.MaxValue : 65535;
                return new Objective(Required(o, "id"), type, target, Number(o, "count", 1, 1, maxCount), dispatch, dispatchAfterObjectives, failQuestOnMissionFail, inCombatZone, minContractScore);
            }).ToArray() ?? [];
            if (!rules.Npcs.ContainsKey(npc) || category is not ("chain" or "side" or "main" or "repeat" or "bounty") ||
                objectives.Select(o => o.Id).Distinct().Count() != objectives.Length)
            { throw new FormatException($"Invalid publisher, category or objectives on {id}"); }
            int minDifficulty = pre?.Element("RequireDifficulty") is { } diffElem
                ? Number(diffElem, "min", 0, 0, 100)
                : 0;
            int minZone = pre?.Element("RequireZone") is { } zoneElem
                ? Number(zoneElem, "min", 0, 0, 20)
                : 0;
            ItemAmount[]? onAcceptItems = q.Element("OnAccept")?.Elements("Item").Select(e =>
            {
                float condition = 1f;
                if (e.Attribute("condition") is { } condAttr)
                {
                    if (!float.TryParse(condAttr.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out condition) ||
                        !float.IsFinite(condition) || condition <= 0f || condition > 1f)
                    { throw new FormatException($"Invalid condition '{condAttr.Value}' on {e} (expected 0 < condition <= 1)"); }
                }
                bool toShip = (bool?)e.Attribute("toship") ?? false;
                bool inCrate = (bool?)e.Attribute("incrate") ?? false;
                bool perPlayer = (bool?)e.Attribute("perplayer") ?? false;
                return new ItemAmount(Required(e, "id"), Number(e, "count", 1, 1, 255), condition, toShip, inCrate, perPlayer);
            }).ToArray();
            rules.Quests.Add(id, new Quest(id, npc, category, (bool?)q.Attribute("repeatable") ?? false,
                (bool?)q.Attribute("allowRemoteTurnIn") ?? false,
                pre?.Elements("RequireQuest").Select(e => Required(e, "id")).ToArray() ?? [],
                pre?.Elements("RequireTrust").Select(e => new TrustRequirement((string?)e.Attribute("npc") ?? npc, Number(e, "count", 0, 1))).ToArray() ?? [],
                objectives, ParseRewards(rewards, rules.Npcs[npc].Faction, id),
                minDifficulty, minZone, onAcceptItems is { Length: > 0 } ? onAcceptItems : null));
        }
        foreach (var q in rules.Quests.Values)
        {
            foreach (var id in q.Requires.Concat(q.Rewards.Unlock))
            {
                if (!rules.Quests.ContainsKey(id)) { throw new FormatException($"{sources[q.Id]}: unknown quest '{id}' referenced by '{q.Id}'"); }
            }
            if (q.Trust.Any(t => !rules.Npcs.ContainsKey(t.Npc))) { throw new FormatException($"Unknown trust prerequisite on {q.Id}"); }
        }
        foreach (var npc in rules.Npcs.Values)
        {
            if (npc.UnlockQuest.Length > 0 && !rules.Quests.ContainsKey(npc.UnlockQuest))
            { throw new FormatException($"npcs.xml: unknown unlockQuest '{npc.UnlockQuest}' on '{npc.Id}'"); }
        }
        return rules;
    }

    private static Rewards ParseRewards(XElement rewards, string publisherFaction, string quest)
    {
        static string Attr(XElement e, string key) => ((string?)e.Attribute(key) ?? "").Trim();
        static string Required(XElement e, string key) => Attr(e, key) is { Length: > 0 } value ? value :
            throw new FormatException($"Missing {key} on {e.Name}");
        static string[] Split(string value) => value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        static int Number(XElement e, string name, int fallback = 0, int min = 0, int max = int.MaxValue)
        {
            int value = (int?)e.Attribute(name) ?? fallback;
            return value >= min && value <= max ? value : throw new FormatException($"Invalid {name} on {e}");
        }
        var (reputation, opposing) = ReputationChanges(rewards, publisherFaction, quest);
        return new Rewards(
            Number(rewards, "marks"),
            Number(rewards, "trust"),
            reputation,
            rewards.Elements("Item").Select(e =>
            {
                float condition = 1f;
                if (e.Attribute("condition") is { } condAttr)
                {
                    if (!float.TryParse(condAttr.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out condition) ||
                        !float.IsFinite(condition) || condition <= 0f || condition > 1f)
                    { throw new FormatException($"Invalid condition '{condAttr.Value}' on {e} (expected 0 < condition <= 1)"); }
                }
                bool toShip = (bool?)e.Attribute("toship") ?? false;
                bool inCrate = (bool?)e.Attribute("incrate") ?? false;
                bool perPlayer = (bool?)e.Attribute("perplayer") ?? false;
                return new ItemAmount(Required(e, "id"), Number(e, "count", 1, 1, 255), condition, toShip, inCrate, perPlayer);
            }).ToArray(),
            Split(Attr(rewards, "unlock")),
            opposing);
    }

    private static (Dictionary<string, int> Reputation, Dictionary<string, int>? Opposing) ReputationChanges(XElement rewards, string publisherFaction, string quest)
    {
        var totals = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
        var opposingTotals = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
        if (rewards.Attribute("reputation") is { } legacy)
        {
            if (!int.TryParse(legacy.Value, CultureInfo.InvariantCulture, out int amount)) { throw new FormatException($"Invalid reputation '{legacy.Value}' on {quest}"); }
            totals[publisherFaction] = amount;
        }
        foreach (var entry in rewards.Elements("Reputation"))
        {
            string faction = ((string?)entry.Attribute("faction") ?? publisherFaction).Trim();
            if (faction.Length == 0 || !int.TryParse((string?)entry.Attribute("amount"), CultureInfo.InvariantCulture, out int amount) || amount is 0 or < -100 or > 100)
            { throw new FormatException($"Invalid reputation on {quest}: {entry} (expected a faction and a nonzero amount from -100 to 100)"); }
            totals[faction] = totals.GetValueOrDefault(faction) + amount;
            if (entry.Attribute("amountforopposingfaction") is { } oppAttr)
            {
                if (!int.TryParse(oppAttr.Value, CultureInfo.InvariantCulture, out int oppAmount) || oppAmount is < -100 or > 100)
                { throw new FormatException($"Invalid amountforopposingfaction on {quest}: {entry} (expected an integer from -100 to 100)"); }
                if (oppAmount != 0)
                {
                    opposingTotals[faction] = opposingTotals.GetValueOrDefault(faction) + oppAmount;
                }
            }
        }
        if (totals.Values.Any(v => v is < int.MinValue or > int.MaxValue) || opposingTotals.Values.Any(v => v is < int.MinValue or > int.MaxValue))
        { throw new FormatException($"Reputation sum out of range on {quest}"); }
        var rep = totals.Where(p => p.Value != 0).ToDictionary(p => p.Key.ToLowerInvariant(), p => (int)p.Value, StringComparer.OrdinalIgnoreCase);
        var opp = opposingTotals.Where(p => p.Value != 0).ToDictionary(p => p.Key.ToLowerInvariant(), p => (int)p.Value, StringComparer.OrdinalIgnoreCase);
        return (rep, opp.Count > 0 ? opp : null);
    }

    internal static string[] SplitMissionTargets(string target)
    {
        if (string.IsNullOrWhiteSpace(target)) { return []; }
        if (!target.Contains('|')) { return [target.Trim()]; }
        return target.Split('|', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToArray();
    }

    internal static bool MatchesMissionTarget(string objectiveTarget, string missionId)
    {
        if (string.IsNullOrEmpty(objectiveTarget) || string.IsNullOrEmpty(missionId)) { return false; }
        foreach (string id in SplitMissionTargets(objectiveTarget))
        {
            if (id.Equals(missionId, StringComparison.OrdinalIgnoreCase)) { return true; }
        }
        return false;
    }
}

internal sealed class QuestText(Func<string, string> lookup, Func<string, string> itemName, Func<string, string>? missionName = null)
{
    private string Get(string key, string fallback = "") =>
        lookup("dda.quest." + key) is { Length: > 0 } value ? value : fallback;
    internal string Ui(string key) => Get("ui." + key, key);
    internal string Title(string id) => Get(id + ".title", id);
    internal string Field(string id, string field) => Get(id + "." + field);
    internal string Npc(string id, string field) => Get("npc." + id + "." + field, field == "name" ? id : "");
    internal string Objective(Quest q, Objective o)
    {
        string value = Get(q.Id + ".obj." + o.Id);
        if (value.Length > 0) { return value; }
        string target = o.Type switch
        {
            ObjectiveType.DeliverItem => itemName(o.Target),
            ObjectiveType.CompleteMission => string.Join(" / ", QuestRules.SplitMissionTargets(o.Target).Select(id => missionName?.Invoke(id) ?? id)),
            _ => o.Target
        };
        return Ui("obj." + o.Type.ToString().ToLowerInvariant()).Replace("[target]", target);
    }
}