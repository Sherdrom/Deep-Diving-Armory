using System.Globalization;
using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal enum ExtraReinforceState : byte
{
    None = 0,
    Locked = 1,
    Available = 2,
    Summoned = 3,
    Abandoned = 4,
    Cleared = 5
}

internal sealed class ContractState
{
    internal bool Locked;
    internal bool Claimed;
    internal bool EffectsCleared;
    internal bool HasKeycard;
    internal bool HostAdminOnly = true;
    internal float BlitzkriegDeadline = -1f;
    internal ExtraReinforceState ExtraState = ExtraReinforceState.None;
    internal string ExtraEventId = "";
    internal int ExtraAlive;
    internal int ExtraSpawned;
    internal int ExtraTotal;
    internal readonly HashSet<string> Confirmed = new(StringComparer.OrdinalIgnoreCase);
    internal readonly Dictionary<string, string> ActiveEvents = new(StringComparer.OrdinalIgnoreCase);
    internal readonly HashSet<string> Missions = new(StringComparer.OrdinalIgnoreCase);

    internal void Reset(bool hostAdminOnly)
    {
        Locked = false;
        Claimed = false;
        EffectsCleared = false;
        HasKeycard = false;
        HostAdminOnly = hostAdminOnly;
        BlitzkriegDeadline = -1f;
        ExtraState = ExtraReinforceState.None;
        ExtraEventId = "";
        ExtraAlive = 0;
        ExtraSpawned = 0;
        ExtraTotal = 0;
        Confirmed.Clear();
        ActiveEvents.Clear();
        Missions.Clear();
    }

    internal string Write()
    {
        var root = new XElement("c",
            new XAttribute("v", 1),
            new XAttribute("l", Locked ? 1 : 0),
            new XAttribute("cl", Claimed ? 1 : 0),
            new XAttribute("ec", EffectsCleared ? 1 : 0),
            new XAttribute("k", HasKeycard ? 1 : 0),
            new XAttribute("h", HostAdminOnly ? 1 : 0),
            new XAttribute("es", (int)ExtraState));
        if (ExtraEventId.Length > 0) { root.SetAttributeValue("ee", ExtraEventId); }
        if (ExtraAlive > 0) { root.SetAttributeValue("ea", ExtraAlive); }
        if (ExtraSpawned > 0) { root.SetAttributeValue("ep", ExtraSpawned); }
        if (ExtraTotal > 0) { root.SetAttributeValue("et", ExtraTotal); }
        if (BlitzkriegDeadline >= 0f && float.IsFinite(BlitzkriegDeadline))
        {
            root.SetAttributeValue("bt", BlitzkriegDeadline.ToString("R", CultureInfo.InvariantCulture));
        }
        foreach (string id in Confirmed)
        {
            var el = new XElement("q", new XAttribute("id", id));
            if (ActiveEvents.TryGetValue(id, out string? ev) && ev.Length > 0) { el.SetAttributeValue("e", ev); }
            root.Add(el);
        }
        return root.ToString(SaveOptions.DisableFormatting);
    }

    internal static ContractState Read(string xml)
    {
        var state = new ContractState();
        if (string.IsNullOrEmpty(xml)) { return state; }
        var root = XElement.Parse(xml);
        if (root.Name != "c" || (int?)root.Attribute("v") != 1)
        { throw new FormatException("Unsupported contract state"); }
        state.Locked = (int?)root.Attribute("l") == 1;
        state.Claimed = (int?)root.Attribute("cl") == 1;
        state.EffectsCleared = (int?)root.Attribute("ec") == 1;
        state.HasKeycard = (int?)root.Attribute("k") == 1;
        state.HostAdminOnly = (int?)root.Attribute("h") != 0;
        if ((int?)root.Attribute("es") is { } esRaw && esRaw >= 0 && esRaw <= (int)ExtraReinforceState.Cleared)
        {
            state.ExtraState = (ExtraReinforceState)esRaw;
        }
        state.ExtraEventId = (string?)root.Attribute("ee") ?? "";
        state.ExtraAlive = Math.Max(0, (int?)root.Attribute("ea") ?? 0);
        state.ExtraSpawned = Math.Max(0, (int?)root.Attribute("ep") ?? 0);
        state.ExtraTotal = Math.Max(0, (int?)root.Attribute("et") ?? 0);
        if ((string?)root.Attribute("bt") is { Length: > 0 } btRaw &&
            float.TryParse(btRaw, NumberStyles.Float, CultureInfo.InvariantCulture, out float bt) &&
            float.IsFinite(bt) && bt >= 0f)
        {
            state.BlitzkriegDeadline = bt;
        }
        foreach (var el in root.Elements("q"))
        {
            string? id = (string?)el.Attribute("id");
            if (string.IsNullOrEmpty(id)) { continue; }
            state.Confirmed.Add(id);
            string? ev = (string?)el.Attribute("e");
            if (!string.IsNullOrEmpty(ev)) { state.ActiveEvents[id] = ev; }
        }
        return state;
    }
}
