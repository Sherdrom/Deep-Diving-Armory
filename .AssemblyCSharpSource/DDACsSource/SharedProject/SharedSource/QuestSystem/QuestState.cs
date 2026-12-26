using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal sealed class QuestState
{
    internal const int MaxTrust = 100;
    internal const float MaxTrustMarksBonus = 0.20f;
    internal const int KillTrustPenalty = 8;

    internal static float TrustMarksBonus(int trust)
        => Math.Clamp(trust, 0, MaxTrust) / (float)MaxTrust * MaxTrustMarksBonus;

    internal static int TrustMarksBonusPercent(int trust)
        => (int)MathF.Round(TrustMarksBonus(trust) * 100f);
    internal int LastPort = -1;
    // Transient snapshot-only current campaign difficulty (0..100) and map zone (1=first biome, 2=second, ...), never persisted to save.
    internal int LevelDifficulty;
    internal int MapZone;
    internal readonly Dictionary<string, Dictionary<string, int>> Active = new();
    internal readonly HashSet<string> Completed = [];
    internal readonly HashSet<string> Unlocked = [];
    internal readonly HashSet<string> GrantedOnAccept = [];
    internal readonly Dictionary<string, int> Trust = new();
    internal readonly Dictionary<string, int> Stock = new(StringComparer.OrdinalIgnoreCase);
    // Transient snapshot-only state per MissionPrefab.Identifier: 0=missing, 1=available, 2=selected/active, 3=location incompatible.
    internal readonly Dictionary<string, int> Missions = new(StringComparer.OrdinalIgnoreCase);

    internal bool IsNpcUnlocked(Publisher npc)
        => npc.UnlockQuest.Length == 0 || Completed.Contains(npc.UnlockQuest);

    internal bool IsNpcUnlocked(QuestRules rules, string npcId)
        => rules.Npcs.TryGetValue(npcId, out var npc) && IsNpcUnlocked(npc);

    internal bool IsUnlocked(QuestRules rules, Quest q)
    {
        if (Unlocked.Contains(q.Id)) { return true; }
        bool gated = false;
        foreach (var p in rules.Quests.Values)
        {
            if (!p.Rewards.Unlock.Contains(q.Id)) { continue; }
            gated = true;
            // 旧存档兼容：任意会解锁该任务的前置任务已完成时视作已解锁，避免后续新增任务卡死。
            if (Completed.Contains(p.Id)) { return true; }
        }
        return !gated;
    }

    internal QuestStatus Status(QuestRules rules, Quest q)
    {
        if (Active.ContainsKey(q.Id))
        { return q.Objectives.All(o => Progress(q, o) >= o.Count) ? QuestStatus.Ready : QuestStatus.Active; }
        if (Completed.Contains(q.Id) && !q.Repeatable) { return QuestStatus.Completed; }
        bool available = IsUnlocked(rules, q) && q.Requires.All(Completed.Contains) &&
            q.Trust.All(t => Trust.GetValueOrDefault(t.Npc) >= t.Count) &&
            (q.MinDifficulty <= 0 || LevelDifficulty >= q.MinDifficulty) &&
            (q.MinZone <= 0 || MapZone >= q.MinZone);
        return available ? QuestStatus.Available : QuestStatus.Locked;
    }

    internal int Progress(Quest q, Objective o)
    {
        if (!Active.TryGetValue(q.Id, out var counts)) { return Completed.Contains(q.Id) && !q.Repeatable ? o.Count : 0; }
        return Math.Min(o.Count, counts.GetValueOrDefault(o.Id));
    }

    internal bool Deliver(Quest q, string objectiveId, bool atPublisher, Func<string, int, int> take)
    {
        if ((!atPublisher && !q.Remote) || !Active.TryGetValue(q.Id, out var counts)) { return false; }
        var o = q.Objectives.FirstOrDefault(o => o.Id == objectiveId && o.Type == ObjectiveType.DeliverItem);
        if (o == null) { return false; }
        int delivered = counts.GetValueOrDefault(o.Id);
        if (delivered >= o.Count) { return false; }
        int taken = take(o.Target, o.Count - delivered);
        if (taken == 0) { return false; }
        counts[o.Id] = delivered + taken;
        return true;
    }

    internal bool Apply(QuestRules rules, Quest q, QuestAction action, bool atPublisher, Func<Quest, bool> settle)
    {
        switch (action)
        {
            case QuestAction.Accept when atPublisher && Status(rules, q) == QuestStatus.Available:
                Active.Add(q.Id, new());
                return true;
            case QuestAction.Submit when (atPublisher || q.Remote) && Status(rules, q) == QuestStatus.Ready:
                if (!settle(q)) { return false; }
                Active.Remove(q.Id);
                Completed.Add(q.Id);
                Unlocked.UnionWith(q.Rewards.Unlock);
                Trust[q.Npc] = (int)Math.Min(MaxTrust, (long)Trust.GetValueOrDefault(q.Npc) + q.Rewards.Trust);
                return true;
            default:
                return false;
        }
    }

    internal bool ArePriorObjectivesMet(Quest q)
        => q.Objectives.Where(o => o.Type != ObjectiveType.CompleteMission).All(o => Progress(q, o) >= o.Count);

    internal bool DeliverMarks(Quest q, string objectiveId, bool atPublisher, Func<int, bool> takeMarks)
    {
        if ((!atPublisher && !q.Remote) || !Active.TryGetValue(q.Id, out var counts)) { return false; }
        var o = q.Objectives.FirstOrDefault(o => o.Id == objectiveId && o.Type == ObjectiveType.DeliverMarks);
        if (o == null) { return false; }
        int remaining = o.Count - counts.GetValueOrDefault(o.Id);
        if (remaining <= 0) { return false; }
        if (!takeMarks(remaining)) { return false; }
        counts[o.Id] = o.Count;
        return true;
    }

    internal bool Advance(QuestRules rules, ObjectiveType type, Func<string, bool> matches, int amount = 1, bool inCombatZone = false, int contractScore = 0)
    {
        if (type is ObjectiveType.DeliverItem or ObjectiveType.DeliverMarks || amount <= 0) { return false; }
        bool changed = false;
        foreach (var (id, counts) in Active)
        {
            if (!rules.Quests.TryGetValue(id, out var q)) { continue; }
            foreach (var o in q.Objectives.Where(o => o.Type == type && (!o.InCombatZone || inCombatZone) && o.MinContractScore <= contractScore && matches(o.Target)))
            {
                int previous = counts.GetValueOrDefault(o.Id);
                if (previous >= o.Count) { continue; }
                counts[o.Id] = (int)Math.Min(o.Count, (long)previous + amount);
                changed = true;
            }
        }
        return changed;
    }

    internal string Write(bool snapshot = false)
    {
        static XElement Counts(string name, Dictionary<string, int> counts) =>
            new(name, counts.Select(p => new XElement("n", new XAttribute("id", p.Key), new XAttribute("v", p.Value))));
        static XElement Ids(string name, HashSet<string> ids) => new(name, ids.Select(id => new XElement("q", new XAttribute("id", id))));
        var root = new XElement("crew", new XAttribute("version", 1), new XAttribute("port", LastPort), Ids("done", Completed), Ids("unlock", Unlocked),
            Ids("granted", GrantedOnAccept), Counts("trust", Trust),
            Active.Select(p => new XElement("quest", new XAttribute("id", p.Key), Counts("progress", p.Value))));
        if (snapshot)
        {
            root.Add(new XAttribute("difficulty", LevelDifficulty));
            root.Add(new XAttribute("zone", MapZone));
            root.Add(Counts("stock", Stock));
            if (Missions.Count > 0) { root.Add(Counts("missions", Missions)); }
        }
        return root.ToString(SaveOptions.DisableFormatting);
    }

    internal static QuestState Read(string xml)
    {
        var state = new QuestState();
        if (xml.Length == 0) { return state; }
        var root = XElement.Parse(xml);
        if (root.Name != "crew" || (int?)root.Attribute("version") != 1) { throw new FormatException("Unsupported quest state"); }
        static string Id(XElement e) => (string?)e.Attribute("id") ?? throw new FormatException("Missing state id");
        static void Counts(XElement? parent, Dictionary<string, int> target, int max = int.MaxValue)
        {
            foreach (var e in parent?.Elements("n") ?? []) { target.Add(Id(e), Math.Clamp((int)e.Attribute("v")!, 0, max)); }
        }
        state.LastPort = (int?)root.Attribute("port") ?? -1;
        state.LevelDifficulty = Math.Clamp((int?)root.Attribute("difficulty") ?? 0, 0, 100);
        state.MapZone = Math.Clamp((int?)root.Attribute("zone") ?? 0, 0, 20);
        state.Completed.UnionWith(root.Element("done")?.Elements("q").Select(Id) ?? []);
        state.Unlocked.UnionWith(root.Element("unlock")?.Elements("q").Select(Id) ?? []);
        state.GrantedOnAccept.UnionWith(root.Element("granted")?.Elements("q").Select(Id) ?? []);
        Counts(root.Element("trust"), state.Trust, MaxTrust);
        Counts(root.Element("stock"), state.Stock);
        Counts(root.Element("missions"), state.Missions);
        foreach (var e in root.Elements("quest"))
        {
            var counts = new Dictionary<string, int>();
            Counts(e.Element("progress"), counts);
            state.Active.Add(Id(e), counts);
        }
        return state;
    }
}