using System.Globalization;
using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal sealed class ContractState
{
    internal bool Locked;
    internal bool Claimed;
    internal bool HasKeycard;
    internal bool HostAdminOnly = true;
    internal float BlitzkriegDeadline = -1f;
    internal readonly HashSet<string> Confirmed = new(StringComparer.OrdinalIgnoreCase);
    internal readonly Dictionary<string, string> ActiveEvents = new(StringComparer.OrdinalIgnoreCase);
    internal readonly HashSet<string> Missions = new(StringComparer.OrdinalIgnoreCase);

    internal void Reset(bool hostAdminOnly)
    {
        Locked = false;
        Claimed = false;
        HasKeycard = false;
        HostAdminOnly = hostAdminOnly;
        BlitzkriegDeadline = -1f;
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
            new XAttribute("k", HasKeycard ? 1 : 0),
            new XAttribute("h", HostAdminOnly ? 1 : 0));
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
        state.HasKeycard = (int?)root.Attribute("k") == 1;
        state.HostAdminOnly = (int?)root.Attribute("h") != 0;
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
