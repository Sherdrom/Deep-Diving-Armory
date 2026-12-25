using System.Globalization;
using System.IO;
using System.Text;

namespace DDA.EnemyAI;

// Lightweight server/singleplayer recorder for real human outpost raids -> JSONL consumed by selfplay_env.py.
internal static class GuardReplayRecorder
{
    private readonly record struct EventRow(double T, string Kind, int Actor, ushort Hull, float Hp, float Progress);

    private static readonly List<EventRow> events = new();
    private static readonly Dictionary<ushort, ushort> lastHull = new();
    private static Submarine? raidSub;
    private static ushort entryHull;
    private static Vector2 entryPos;
    private static float maxSpan = 1f;
    private static double raidStart = -1;
    private static double nextSample;
    // Raid-local slot only. No account, character or persistent user identifiers.
    private static readonly Dictionary<ushort, int> actorSlots = new();
    private const int MaxEvents = 32768;
    private static bool truncated;
    private static string mapName = "";
    private static string missionName = "";

    internal static bool Enabled { get; private set; }
    internal static int EventCount => events.Count;

    internal static string OutputPath
    {
        get
        {
            string modDir = DeepDivingArmory.Plugin.Package?.Dir ?? ".";
            return Path.Combine(modDir, ".AssemblyCSharpSource", "ai-trainer", "data", "player_replays", "raids.jsonl");
        }
    }

    internal static string SetEnabled(bool on)
    {
        if (!on && Enabled)
        {
            string saved = Flush();
            Enabled = false;
            return $"DDAREPLAY off {saved}";
        }
        if (on && !Enabled) ResetBuffers();
        Enabled = on;
        return Status();
    }

    internal static string Status() =>
        $"DDAREPLAY mode={(Enabled ? "on" : "off")} events={events.Count} map={(string.IsNullOrEmpty(mapName) ? "none" : mapName)} path={OutputPath}";

    internal static void ClearRound()
    {
        if (Enabled && events.Count >= 3) Flush();
        ResetBuffers();
    }

    private static void ResetBuffers()
    {
        events.Clear();
        lastHull.Clear();
        raidSub = null;
        entryHull = 0;
        maxSpan = 1f;
        raidStart = -1;
        nextSample = 0;
        actorSlots.Clear();
        truncated = false;
        mapName = "";
        missionName = "";
    }

    private static bool IsRealPlayer(Character? c) =>
        c != null && !c.Removed && !c.IsDead && c.IsOnPlayerTeam && !c.IsBot;

    private static float ComputeProgress(Hull hull)
    {
        if (raidSub == null || entryHull == 0 || hull.ID == entryHull) return 0f;
        float d = Vector2.Distance(hull.WorldPosition, entryPos);
        return Math.Clamp(d / Math.Max(300f, maxSpan), 0f, 1f);
    }

    private static void BeginIfNeeded(Character player, Hull hull, double now)
    {
        if (raidSub != null) return;
        var sub = hull.Submarine;
        if (sub == null || sub == Submarine.MainSub) return;
        raidSub = sub;
        entryHull = hull.ID;
        entryPos = hull.WorldPosition;
        raidStart = now;
        mapName = sub.Info?.Name ?? "unknown";
        missionName = GameMain.GameSession?.Missions.FirstOrDefault()?.Prefab.Identifier.Value ?? "sandbox";
        float span = 300f;
        foreach (var h in Hull.HullList)
        {
            if (h.Submarine != sub || h.Removed) continue;
            float d = Vector2.Distance(h.WorldPosition, entryPos);
            if (d > span) span = d;
        }
        maxSpan = span;
    }

    internal static void Tick(double now)
    {
        if (!Enabled || now < nextSample || GameMain.GameSession == null) return;
        nextSample = now + 0.5;
        foreach (var c in Character.CharacterList)
        {
            if (!IsRealPlayer(c) || c.CurrentHull is not { } hull || hull.Submarine == null || hull.Submarine == Submarine.MainSub)
                continue;
            BeginIfNeeded(c, hull, now);
            if (hull.Submarine != raidSub) continue;
            if (!lastHull.TryGetValue(c.ID, out ushort prev) || prev != hull.ID)
            {
                lastHull[c.ID] = hull.ID;
                float hp = c.MaxVitality > 0 ? Math.Clamp(c.Vitality / c.MaxVitality, 0f, 1f) : 1f;
                AddEvent(now, "move", c.ID, hull, hp);
            }
        }
    }

    internal static void RecordPlayerAction(Character? actor, Hull? hull, string kind)
    {
        if (!Enabled || !IsRealPlayer(actor) || hull == null || hull.Submarine == null || hull.Submarine == Submarine.MainSub)
            return;
        double now = GameMain.GameSession?.RoundDuration ?? 0;
        BeginIfNeeded(actor!, hull, now);
        if (hull.Submarine != raidSub) return;
        float hp = actor!.MaxVitality > 0 ? Math.Clamp(actor.Vitality / actor.MaxVitality, 0f, 1f) : 1f;
        AddEvent(now, kind, actor.ID, hull, hp);
    }

    private static void AddEvent(double now, string kind, ushort actor, Hull hull, float hp)
    {
        if (events.Count >= MaxEvents) { truncated = true; return; }
        if (!actorSlots.TryGetValue(actor, out int slot)) actorSlots[actor] = slot = actorSlots.Count;
        double relT = raidStart >= 0 ? Math.Max(0, now - raidStart) : 0;
        events.Add(new EventRow(relT, kind, slot, hull.ID, hp, ComputeProgress(hull)));
    }

    internal static string Flush()
    {
        if (events.Count < 3)
        {
            int n = events.Count;
            ResetBuffers();
            return $"skipped(events={n}<3)";
        }
        try
        {
            string path = OutputPath;
            string? dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            var sb = new StringBuilder(events.Count * 64 + 160);
            double dur = events[^1].T;
            sb.Append("{\"schema\":\"dda-player-replay/1\",\"map\":\"");
            sb.Append(Escape(mapName));
            sb.Append("\",\"mission\":\"");
            sb.Append(Escape(missionName));
            sb.Append("\",\"duration\":");
            sb.Append(dur.ToString("F2", CultureInfo.InvariantCulture));
            sb.Append(",\"entryHull\":");
            sb.Append(entryHull);
            sb.Append(",\"truncated\":");
            sb.Append(truncated ? "true" : "false");
            sb.Append(",\"events\":[");
            for (int i = 0; i < events.Count; i++)
            {
                if (i > 0) sb.Append(',');
                var e = events[i];
                sb.Append("{\"t\":");
                sb.Append(e.T.ToString("F2", CultureInfo.InvariantCulture));
                sb.Append(",\"kind\":\"");
                sb.Append(e.Kind);
                sb.Append("\",\"actor\":");
                sb.Append(e.Actor);
                sb.Append(",\"hull\":");
                sb.Append(e.Hull);
                sb.Append(",\"hp\":");
                sb.Append(e.Hp.ToString("F2", CultureInfo.InvariantCulture));
                sb.Append(",\"progress\":");
                sb.Append(e.Progress.ToString("F3", CultureInfo.InvariantCulture));
                sb.Append('}');
            }
            sb.Append("]}\n");
            File.AppendAllText(path, sb.ToString());
            int count = events.Count;
            ResetBuffers();
            return $"saved(events={count}) -> {path}";
        }
        catch (Exception ex)
        {
            return $"error({ex.Message})";
        }
    }

    private static string Escape(string s) => s.Replace("\\", "\\\\").Replace("\"", "\\\"");
}
