#nullable enable
using System;
using System.Text.Json;
using DDA.Research.Intent;

namespace DDA.EnemyAI;

// A single-use observer configuration, never an input to the real ranker or executor.
internal static partial class PatrolBridge
{
    internal const string IntentKey = "dda.patrol.intent.shadow/1";
    static ShadowRound? shadow;

    static void StartIntent()
    {
        if (shadow != null) throw new InvalidOperationException("stale intent observer");
        var app = AppDomain.CurrentDomain;
        object? config = app.GetData(IntentKey);
        if (config == null) return;
        app.SetData(IntentKey,null);
        if (config is not Tuple<byte[],string,Action<string>> tuple || tuple.Item3 == null)
            throw new InvalidOperationException("intent configuration");
        shadow = new ShadowRound(new IntentModel(tuple.Item1,tuple.Item2),episode,tuple.Item3);
    }

    static void StopIntent()
    {
        var round = shadow;
        shadow = null;
        round?.Close();
    }

    // No character, vessel, route buffer or old event is retained by the observer.
    sealed class ShadowRound
    {
        readonly IntentMemory memory;
        readonly Action<string> output;
        readonly bool[] dead = new bool[2];
        Turn? open;
        int count;
        int? chosen;
        double[]? row;
        bool ranked;

        internal ShadowRound(IntentModel model, string game, Action<string> output)
        {
            memory = new IntentMemory(model,game);
            this.output = output;
        }

        internal void ObserveDeath(Character c)
        {
            int i = c == recipient ? 0 : 1;
            if (!dead[i] && (c.IsDead || Ended113(c)))
            {
                memory.Death(episode,Who(c),frame);
                dead[i] = true;
            }
        }

        internal void Enter(Character c)
        {
            ObserveDeath(c);
            Wire.Require(!open.HasValue && !c.Removed, "stale or nested choose");
            int side = c == recipient ? 0 : 1;
            var t = new Turn(episode,Who(c),frame,checked(chooseCalls[side]+1),c.CurrentHull?.ID ?? 0);
            var prediction = memory.Enter(t);
            open = t;
            output(JsonSerializer.Serialize(prediction));
        }

        Turn Current(Character c)
        {
            if (open is not Turn t || t.Game != episode || t.Seat != Who(c) || t.Frame != frame ||
                t.Call != chooseCalls[c == recipient ? 0 : 1])
                throw new InvalidOperationException("intent request identity");
            return t;
        }

        // The already chosen index is copied from the existing evaluator. It cannot be overridden here.
        internal void Stage(Character c, string wire, int index, int[] legal)
        {
            var t = Current(c);
            using var doc = JsonDocument.Parse(wire);
            var ctx = doc.RootElement.GetProperty("context");
            var packet = doc.RootElement.GetProperty("packet");
            var rows = packet.GetProperty("rows");
            var ids = ctx.GetProperty("legal");
            Wire.Require(!ranked && ctx.GetProperty("game").GetString() == t.Game &&
                ctx.GetProperty("seat").GetString() == t.Seat && ctx.GetProperty("frame").GetInt32() == t.Frame &&
                ctx.GetProperty("origin").GetInt32() == t.Origin &&
                packet.GetProperty("version").GetString() == "route-descriptor/1" &&
                rows.GetArrayLength() == legal.Length && ids.GetArrayLength() == legal.Length &&
                legal.Length <= 64 && (legal.Length == 0 ? index == -1 : (uint)index < legal.Length),
                "rank identity");
            for (int i = 0; i < legal.Length; i++)
                Wire.Require(rows[i].GetProperty("id").GetInt32() == legal[i] &&
                             ids[i].GetInt32() == legal[i], "rank order");
            count = legal.Length;
            chosen = index < 0 ? null : legal[index];
            row = index < 0 ? null : Wire.Vector(rows[index].GetProperty("values"),6);
            ranked = true;
        }

        internal void Returned(Character c, int? goal)
        {
            var t = Current(c);
            Wire.Require(!ranked || chosen == goal, "return does not match selection");
            memory.Complete(t,ranked,goal,count,row);
            open = null;
            ranked = false;
            chosen = null;
            row = null;
            count = 0;
        }

        internal void Close()
        {
            Wire.Require(!open.HasValue && !ranked, "unfinished choose");
            memory.Close();
        }
    }
}
