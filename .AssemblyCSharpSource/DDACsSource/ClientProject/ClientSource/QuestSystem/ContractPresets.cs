using System.Xml.Linq;

namespace DeepDivingArmory.Quests;

internal sealed record ContractPreset(string Name, List<string> ContractIds);

internal sealed class ContractPresets
{
    internal const int MaxPresets = 20;
    internal const int MaxNameLength = 24;
    private readonly string filePath;
    private readonly Action<string>? onWarning;
    internal readonly List<ContractPreset> Items = [];

    internal ContractPresets(string? path = null, Action<string>? onWarning = null)
    {
        filePath = string.IsNullOrWhiteSpace(path) ? DefaultPath() : path;
        this.onWarning = onWarning;
    }

    internal static string DefaultPath()
    {
        string root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrWhiteSpace(root))
        {
            root = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        }
        return Path.Combine(root, "Daedalic Entertainment GmbH", "Barotrauma", "ModConfigs", "DeepDivingArmory", "contract_presets.xml");
    }

    internal static string NormalizeName(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) { return ""; }
        string trimmed = raw.Trim();
        return trimmed.Length > MaxNameLength ? trimmed[..MaxNameLength].TrimEnd() : trimmed;
    }

    internal void Load()
    {
        Items.Clear();
        if (!File.Exists(filePath)) { return; }
        try
        {
            var root = XElement.Load(filePath);
            if (root.Name != "ContractPresets") { return; }
            var seenNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var el in root.Elements("Preset"))
            {
                if (Items.Count >= MaxPresets) { break; }
                string name = NormalizeName((string?)el.Attribute("name"));
                if (name.Length == 0 || !seenNames.Add(name)) { continue; }
                var ids = new List<string>();
                var seenIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var entry in el.Elements("Contract"))
                {
                    string id = ((string?)entry.Attribute("id") ?? "").Trim();
                    if (id.Length > 0 && seenIds.Add(id)) { ids.Add(id); }
                }
                Items.Add(new ContractPreset(name, ids));
            }
        }
        catch (Exception e)
        {
            onWarning?.Invoke($"[DDA] Failed to load contract presets: {e.Message}");
        }
    }

    internal void Save()
    {
        try
        {
            string? dir = Path.GetDirectoryName(filePath);
            if (!string.IsNullOrEmpty(dir)) { Directory.CreateDirectory(dir); }
            var root = new XElement("ContractPresets", new XAttribute("version", 1));
            foreach (var preset in Items)
            {
                var el = new XElement("Preset", new XAttribute("name", preset.Name));
                foreach (string id in preset.ContractIds)
                {
                    el.Add(new XElement("Contract", new XAttribute("id", id)));
                }
                root.Add(el);
            }
            string tmp = filePath + ".tmp";
            root.Save(tmp);
            File.Move(tmp, filePath, overwrite: true);
        }
        catch (Exception e)
        {
            onWarning?.Invoke($"[DDA] Failed to save contract presets: {e.Message}");
        }
    }

    internal bool TryAdd(string rawName, IEnumerable<string> ids, out string errorKey)
    {
        string name = NormalizeName(rawName);
        if (name.Length == 0) { errorKey = "preset_invalid"; return false; }
        if (Items.Count >= MaxPresets) { errorKey = "preset_limit"; return false; }
        if (Items.Any(p => p.Name.Equals(name, StringComparison.OrdinalIgnoreCase)))
        { errorKey = "preset_exists"; return false; }
        Items.Add(new ContractPreset(name, Deduplicate(ids)));
        Save();
        errorKey = "";
        return true;
    }

    internal bool TryOverwrite(string name, IEnumerable<string> ids)
    {
        int index = FindIndex(name);
        if (index < 0) { return false; }
        Items[index] = Items[index] with { ContractIds = Deduplicate(ids) };
        Save();
        return true;
    }

    internal bool TryRename(string oldName, string rawNewName, out string errorKey)
    {
        int index = FindIndex(oldName);
        if (index < 0) { errorKey = "preset_invalid"; return false; }
        string newName = NormalizeName(rawNewName);
        if (newName.Length == 0) { errorKey = "preset_invalid"; return false; }
        if (Items.Where((_, i) => i != index).Any(p => p.Name.Equals(newName, StringComparison.OrdinalIgnoreCase)))
        { errorKey = "preset_exists"; return false; }
        Items[index] = Items[index] with { Name = newName };
        Save();
        errorKey = "";
        return true;
    }

    internal bool Delete(string name)
    {
        int index = FindIndex(name);
        if (index < 0) { return false; }
        Items.RemoveAt(index);
        Save();
        return true;
    }

    internal ContractPreset? Find(string? name)
    {
        int index = FindIndex(name);
        return index >= 0 ? Items[index] : null;
    }

    private int FindIndex(string? name)
    {
        if (string.IsNullOrEmpty(name)) { return -1; }
        for (int i = 0; i < Items.Count; i++)
        {
            if (Items[i].Name.Equals(name, StringComparison.OrdinalIgnoreCase)) { return i; }
        }
        return -1;
    }

    private static List<string> Deduplicate(IEnumerable<string> ids)
    {
        var list = new List<string>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (string id in ids)
        {
            string trimmed = (id ?? "").Trim();
            if (trimmed.Length > 0 && seen.Add(trimmed)) { list.Add(trimmed); }
        }
        return list;
    }
}
