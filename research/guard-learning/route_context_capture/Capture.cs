#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

// Host side only. One scope per episode on the synchronous simulation thread.
internal sealed class Capture : IDisposable
{
    internal const string Slot = "route.capture.reach6/1";
    readonly Action<string,int,int[],int[][]> tap;
    readonly RouteContextPort port;
    readonly string game, opening, geometry;
    readonly int[] actors, calls = new int[2], minimum = {1,1};
    readonly Func<int> tick;
    readonly Func<int,bool> live;
    readonly TextWriter sink;
    readonly int owner = Environment.CurrentManagedThreadId;
    sealed record Pending(string Seat,int Side,int Frame,int Seq,int Call,string Binding,string Graph,double[] Reach);
    Pending? pending;
    int lastFrame, count;
    bool failed, complete, closed;

    static void Need(bool ok, string why)
    {
        if (!ok) throw new InvalidOperationException("capture: " + why);
    }

    static string Hash(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();
    static int[] Numbers(JsonElement a) => a.EnumerateArray().Select(x => x.GetInt32()).ToArray();

    // declaration is the independent tick-zero Binding.Graph payload, never the first live call.
    internal Capture(string game, string opening, string geometry, int[] roster, JsonElement declaration,
                     Func<int> tick, Func<int,bool> live, TextWriter sink)
    {
        this.game = game;
        this.opening = opening;
        this.geometry = geometry;
        this.tick = tick;
        this.live = live;
        this.sink = sink;
        Need(tick()==0 && live(0) && live(1) && roster.Length==3 &&
             roster.All(i=>i>0) && roster.Distinct().Count()==3, "stage");
        actors = roster[..2];
        int[] ids = Numbers(declaration.GetProperty("ids"));
        var links = declaration.GetProperty("links").EnumerateArray().Select(Numbers).ToArray();
        port = new RouteContextPort(game,ids,links);
        tap = OnRoute;
        Need(AppDomain.CurrentDomain.GetData(Slot)==null, "slot busy");
        AppDomain.CurrentDomain.SetData(Slot,tap);
    }

    // Poison the scope on any exception, including malformed JSON and output failure.
    void Begin()
    {
        Need(!closed && !failed && !complete, "inactive");
        failed = true;
        Need(Environment.CurrentManagedThreadId==owner &&
             ReferenceEquals(AppDomain.CurrentDomain.GetData(Slot),tap), "ownership");
    }

    void OnRoute(string wire, int actor, int[] ids, int[][] links)
    {
        Begin();
        Need(pending==null, "unmatched route");
        using var doc = JsonDocument.Parse(wire);
        var c = doc.RootElement.GetProperty("context");
        var packet = doc.RootElement.GetProperty("packet");
        string? seat = c.GetProperty("seat").GetString();
        int side = seat=="h0" ? 0 : seat=="h1" ? 1 : -1;
        int frame = c.GetProperty("frame").GetInt32(), seq = c.GetProperty("seq").GetInt32();
        int call = c.GetProperty("call").GetInt32();
        Need(c.GetProperty("game").GetString()==game && c.GetProperty("opening").GetString()==opening &&
             c.GetProperty("geometry").GetString()==geometry && side>=0 && actors[side]==actor &&
             live(side) && frame==tick() && frame>0 && frame<=5400 && frame>=lastFrame &&
             call==calls[side]+1 && seq>=minimum[side], "route identity");
        Need(packet.GetProperty("version").GetString()=="route-descriptor/1", "version");
        var rows = packet.GetProperty("rows").EnumerateArray().ToArray();
        var reach = port.Read(game,ids,links,c.GetProperty("origin").GetInt32(),
            Numbers(c.GetProperty("legal")),rows.Select(r=>r.GetProperty("id").GetInt32()).ToArray(),
            rows.Select(r=>r.GetProperty("values").EnumerateArray().Select(x=>x.GetDouble()).ToArray()).ToArray());
        pending = new Pending(seat!,side,frame,seq,call,Hash(Encoding.UTF8.GetBytes(wire)),
                              Hash(JsonSerializer.SerializeToUtf8Bytes(new {ids,links})),
                              reach ?? throw new InvalidDataException("missing reach"));
        failed = false;
    }

    // Call once after Life.Request in the original proposal handler, before forwarding its event.
    // Only consume the existing ticket. No access to scores, returned action, counter or draw.
    internal void Confirm(JsonElement ticket)
    {
        Begin();
        var p = pending ?? throw new InvalidOperationException("capture: missing route");
        Need(ticket.GetProperty("game").GetString()==game && ticket.GetProperty("seat").GetString()==p.Seat &&
             ticket.GetProperty("seq").GetInt32()==p.Seq && ticket.GetProperty("call").GetInt32()==p.Call &&
             ticket.GetProperty("frame").GetInt32()==p.Frame && tick()==p.Frame && live(p.Side) &&
             ticket.GetProperty("binding").GetString()==p.Binding, "ticket");
        sink.WriteLine(JsonSerializer.Serialize(new {schema="route-reach6-side/1", ordinal=count+1, game,
            seat=p.Seat, frame=p.Frame, seq=p.Seq, call=p.Call, binding=p.Binding, graph=p.Graph, reach=p.Reach}));
        count++;
        lastFrame = p.Frame;
        calls[p.Side] = p.Call;
        // Empty ranks don't open actions. Resuming an old plan may open one without a new rank.
        minimum[p.Side] = checked(p.Seq + (p.Reach.Length==0 ? 0 : 1));
        pending = null;
        failed = false;
    }

    internal void Complete(int requests)
    {
        Begin();
        Need(pending==null && requests==count, "incomplete");
        sink.Flush();
        complete = true;
    }

    public void Dispose()
    {
        if (closed) return;
        closed = true;
        if (ReferenceEquals(AppDomain.CurrentDomain.GetData(Slot),tap))
            AppDomain.CurrentDomain.SetData(Slot,null);
        else if (complete) throw new InvalidOperationException("capture: lost slot");
    }
}
