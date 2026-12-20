namespace ModuleHealth;

/// <summary>
/// Startup status board for the C# feature modules. Tracked modules register through
/// <see cref="Install"/>; the status lines they emit while initializing or rebuilding their
/// caches are captured instead of printed one by one, and one summary line reports how many
/// modules are enabled. Errors and warnings are never captured and still show up immediately:
/// ThrowError uses the private NewMessage overload, and AddWarning prepends "WARNING: " so it
/// cannot match a tracked module prefix.
/// Captured details can be listed in the console with the "deepmods" command.
/// </summary>
internal static class ModuleMonitor
{
    internal const string LogPrefix = "[Deep-Diving-Armory] ";
    private const string HarmonyId = "deepdivingarmory.modulemonitor";
    private const string CommandNames = "deepmods|deepmodules";
    private const int MaxDetailsPerModule = 24;
    private const int MaxErrorLength = 500;

    private sealed class Entry
    {
        internal Entry(string name) { Name = name; }
        internal readonly string Name;
        internal readonly List<string> Prefixes = [];
        internal readonly List<string> Details = [];
        internal string? LastError;
        internal bool Failed;
    }

    private static readonly List<Entry> Entries = [];
    private static readonly Dictionary<string, Entry> ByName = new(StringComparer.OrdinalIgnoreCase);
    private static readonly List<Entry> ByPrefix = [];
    private static readonly HashSet<string> FailedNames = new(StringComparer.OrdinalIgnoreCase);

    private static Harmony? monitorHarmony;
    private static MethodBase? patchedNewMessage;
    private static DebugConsole.Command? command;
    private static Identifier handlerId;
    private static bool handlerRegistered;
    private static bool initialized;
    private static bool contentLoaded;
    private static bool summaryPrinted;
    private static string reportedFailures = string.Empty;
    private static Entry? current;
    private static int filterDepth;

    /// <summary>Hooks the console filter, the error listener and the "deepmods" command.</summary>
    internal static void Init(ISimpleHookService hooks)
    {
        if (initialized) { return; }
        initialized = true;

        handlerId = ToolBox.RandomSeed(25).ToIdentifier();
        DebugConsole.MessageHandler.Register(handlerId, OnConsoleMessage);
        handlerRegistered = true;
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(Update);
        RegisterCommand();

        // Only the public string overload is filtered. ThrowError calls the private
        // (string, Color, bool, bool) overload directly, and AddWarning prepends "WARNING: ",
        // so neither matches a tracked prefix and both keep printing.
        patchedNewMessage = AccessTools.Method(typeof(DebugConsole), nameof(DebugConsole.NewMessage),
            [typeof(string), typeof(Color?), typeof(bool)]);
        if (patchedNewMessage is not null)
        {
            monitorHarmony = new Harmony(HarmonyId);
            monitorHarmony.Patch(patchedNewMessage,
                prefix: new HarmonyMethod(typeof(ModuleMonitor), nameof(NewMessagePrefix)));
        }
        else
        {
            DebugConsole.AddWarning(LogPrefix + "DebugConsole.NewMessage not found; per-module startup status lines stay visible.");
        }
    }

    /// <summary>
    /// Registers a tracked module and runs its installer. Exceptions are reported with the module
    /// prefix and mark the module as failed instead of aborting the rest of Plugin.Init.
    /// </summary>
    internal static void Install(string name, string infoPrefix, Action install)
    {
        Entry entry = Register(name, infoPrefix);
        Entry? previous = current;
        current = entry;
        filterDepth++;
        try
        {
            install();
        }
        catch (Exception e)
        {
            Fail(entry, $"{infoPrefix}initialization failed: {e.Message}");
            DebugConsole.ThrowError($"{infoPrefix}initialization failed: {e.Message}", e);
        }
        finally
        {
            filterDepth--;
            current = previous;
        }
    }

    /// <summary>Registers a module that does not have a patcher of its own (yet still logs startup status).</summary>
    internal static void Track(string name, string infoPrefix) => Register(name, infoPrefix);

    /// <summary>Suppresses tracked module status lines emitted while content caches are rebuilt.</summary>
    internal static IDisposable BeginStatusLogScope() => new StatusLogScope();

    internal static void NotifyContentLoaded() => contentLoaded = true;

    /// <summary>Prints the summary after content load, and again only when the failure set changes.</summary>
    internal static void Update(float deltaTime)
    {
        if (!initialized || !contentLoaded || Entries.Count == 0) { return; }
        string failures = FailureSignature();
        if (summaryPrinted && string.Equals(failures, reportedFailures, StringComparison.Ordinal)) { return; }
        summaryPrinted = true;
        reportedFailures = failures;
        DebugConsole.NewMessage(FormatSummary());
    }

    internal static void Dispose()
    {
        if (!initialized) { return; }
        initialized = false;
        if (monitorHarmony is not null)
        {
            monitorHarmony.UnpatchSelf();
            monitorHarmony = null;
        }
        patchedNewMessage = null;
        if (handlerRegistered)
        {
            DebugConsole.MessageHandler.Deregister(handlerId);
            handlerRegistered = false;
            handlerId = Identifier.Empty;
        }
        if (command is not null)
        {
            DebugConsole.Commands.Remove(command);
            command = null;
        }
        Entries.Clear();
        ByName.Clear();
        ByPrefix.Clear();
        FailedNames.Clear();
        filterDepth = 0;
        current = null;
        contentLoaded = false;
        summaryPrinted = false;
        reportedFailures = string.Empty;
    }

    private static Entry Register(string name, string infoPrefix)
    {
        if (ByName.TryGetValue(name, out Entry? existing)) { return existing; }
        var entry = new Entry(name);
        if (!string.IsNullOrEmpty(infoPrefix))
        {
            entry.Prefixes.Add(infoPrefix);
            ByPrefix.Add(entry);
        }
        Entries.Add(entry);
        ByName[name] = entry;
        return entry;
    }

    private static void RegisterCommand()
    {
        if (DebugConsole.FindCommand("deepmods") is not null) { return; }
        command = new DebugConsole.Command(CommandNames,
            "deepmods: list Deep-Diving-Armory modules, the enabled count, and captured startup details.",
            _ => PrintModules());
        DebugConsole.Commands.Add(command);
    }

    private static void PrintModules()
    {
        if (Entries.Count == 0)
        {
            DebugConsole.NewMessage(LogPrefix + "no modules registered.");
            return;
        }
        DebugConsole.NewMessage(FormatSummary());
        foreach (Entry entry in Entries)
        {
            string state = entry.Failed ? "FAIL" : "OK";
            DebugConsole.NewMessage($"  [{state}] {entry.Name}", entry.Failed ? Color.Red : Color.White);
            foreach (string detail in entry.Details)
            {
                DebugConsole.NewMessage("      " + detail, Color.Gray);
            }
            if (entry.Failed && !string.IsNullOrEmpty(entry.LastError))
            {
                DebugConsole.NewMessage("      " + entry.LastError, Color.Red);
            }
        }
    }

    private static bool NewMessagePrefix(string msg)
    {
        if (filterDepth <= 0 || string.IsNullOrEmpty(msg)) { return true; }
        Entry? entry = FindByStart(msg);
        if (entry is null) { return true; }
        if (entry.Details.Count < MaxDetailsPerModule) { entry.Details.Add(msg); }
        return false;
    }

    private static void OnConsoleMessage(ColoredText msg)
    {
        if (!msg.IsError) { return; }
        Entry? entry = FindByContent(msg.Text) ?? current;
        if (entry is null) { return; }
        Fail(entry, msg.Text);
    }

    private static void Fail(Entry entry, string error)
    {
        entry.Failed = true;
        entry.LastError = error.Length > MaxErrorLength ? error[..MaxErrorLength] : error;
        FailedNames.Add(entry.Name);
    }

    private static Entry? FindByStart(string msg)
    {
        for (int i = 0; i < ByPrefix.Count; i++)
        {
            Entry entry = ByPrefix[i];
            for (int p = 0; p < entry.Prefixes.Count; p++)
            {
                if (msg.StartsWith(entry.Prefixes[p], StringComparison.Ordinal)) { return entry; }
            }
        }
        return null;
    }

    private static Entry? FindByContent(string msg)
    {
        for (int i = 0; i < ByPrefix.Count; i++)
        {
            Entry entry = ByPrefix[i];
            for (int p = 0; p < entry.Prefixes.Count; p++)
            {
                if (msg.IndexOf(entry.Prefixes[p], StringComparison.Ordinal) >= 0) { return entry; }
            }
        }
        return null;
    }

    private static string FailureSignature() =>
        string.Join("|", FailedNames.OrderBy(n => n, StringComparer.OrdinalIgnoreCase));

    private static string FormatSummary()
    {
        int total = Entries.Count;
        int failed = FailedNames.Count;
        int enabled = Math.Max(0, total - failed);
        if (failed == 0) { return $"{LogPrefix}{enabled} module(s) enabled."; }
        string names = string.Join(", ", FailedNames.OrderBy(n => n, StringComparer.OrdinalIgnoreCase));
        return $"{LogPrefix}{enabled}/{total} module(s) enabled; failed: {names}.";
    }

    private sealed class StatusLogScope : IDisposable
    {
        private bool disposed;
        internal StatusLogScope() { filterDepth++; }
        public void Dispose()
        {
            if (disposed) { return; }
            disposed = true;
            filterDepth = Math.Max(0, filterDepth - 1);
        }
    }
}
