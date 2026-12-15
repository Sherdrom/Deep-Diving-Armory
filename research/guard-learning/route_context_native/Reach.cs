using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using Barotrauma;
using File = System.IO.File;
using Path = System.IO.Path;

// Host only. Keep the frozen DDA assembly, the original pending string and the L input intact.
static partial class Probe
{
    static Capture reach;

    static void ReachEmpty() =>
        Need(reach == null && AppDomain.CurrentDomain.GetData(Capture.Slot) == null, "retained route observer");

    static void OpenReach(JsonElement job, int[] ids, object graph, TextWriter sink)
    {
        ReachEmpty();
        Need(life != null && Trust.Role == "L" && Trust.Cap == 2 && Trust.Job.Length == 2 &&
             job.GetProperty("episode").GetString() == game && roster.Select(c => (int)c.ID).SequenceEqual(ids),
             "observer scope");
        reach = new Capture(game, job.GetProperty("opening").GetString(), job.GetProperty("geometry").GetString(),
                            ids, JsonSerializer.SerializeToElement(graph), () => tick, life.Live, sink);
    }

    // Called synchronously in Resident.Evaluate, before HotPolicy.Choose. Do not make a second Map.
    internal static void ObserveRank(string wire, int side, int origin)
    {
        var actor = roster[side];
        Need(reach != null && !actor.Removed && !actor.IsDead && life.Live(side) &&
             ReferenceEquals(actor, Entity.FindEntityByID((ushort)actor.ID)) &&
             ReferenceEquals(Field(bridge, "pending"), wire) &&
             ((IDictionary)Field(bridge, "seats")).Contains(actor) &&
             ReferenceEquals(Field(bridge, "recipient"), actor) == (side == 0), "route actor or pending");
        var guard = ((IDictionary)Field(Guard, "guards"))[actor];
        var duty = guard.GetType().GetField("<Duty>k__BackingField", Flags).GetValue(guard);
        var type = bridge.Assembly.GetType("DDA.EnemyAI.HunterPatrol", true);
        var route = duty.GetType().GetField("Route", Flags).GetValue(duty);
        Need(route.GetType() == type && ReferenceEquals(Field(type, "actor", route), actor) &&
             ReferenceEquals(Field(type, "sub", route), Submarine.MainSub), "route owner");
        var map = Field(type, "map", route);
        var rooms = (Hull[])Field(map.GetType(), "Rooms", map);
        var links = (int[][])Field(map.GetType(), "Links", map);
        var here = rooms[(int)Field(type, "room", route)];
        Need(ReferenceEquals(here, actor.CurrentHull) && here.ID == origin &&
             rooms.All(r => ReferenceEquals(r.Submarine, Submarine.MainSub)), "route origin");
        var tap = (Action<string,int,int[],int[][]>)AppDomain.CurrentDomain.GetData(Capture.Slot);
        tap(wire, actor.ID, rooms.Select(h => (int)h.ID).ToArray(), links.Select(r => r.ToArray()).ToArray());
    }

    static void ObserveRound(int index, Resident port, Action<TextWriter> play)
    {
        ReachEmpty();
        string name = "reach" + index + ".jsonl";
        string file = Path.Combine(Output, name);
        using (var stream = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (var sink = new StreamWriter(stream, new UTF8Encoding(false)) { NewLine = "\n" })
        {
            try
            {
                play(sink);
                reach.Complete(port.Count);
                stream.Flush(true);
            }
            finally
            {
                var observer = reach;
                reach = null;
                observer?.Dispose();
            }
        }
        ReachEmpty();
        Emit("reach_seal", new { index, episode = game, rows = port.Count, name,
             sha = Resident.Hash(File.ReadAllBytes(file)), api = Trust.Reach, job = Trust.Job[index], detached = true });
    }
}
