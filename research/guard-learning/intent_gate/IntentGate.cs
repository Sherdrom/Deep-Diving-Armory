#nullable enable
using System;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using DDA.Research.Intent;

namespace DDA.EnemyAI;

// All long-lived state is by value, per round. No route callback, world or executor is retained.
internal static partial class PatrolBridge
{
    internal const string IntentKey = "dda.patrol.intent.live/1";
    private static IntentRound? intent;
    private static IntentRound LiveIntent => intent ?? throw new InvalidOperationException("intent not installed");

    private static IntentRound TakeIntent(string game)
    {
        var app = AppDomain.CurrentDomain;
        var input = app.GetData(IntentKey);
        app.SetData(IntentKey,null);
        if (intent != null || input is not Tuple<byte[],string,string,Action<string>> config ||
            config.Item3 is not ("active" or "shadow") || config.Item4 == null)
            throw new InvalidOperationException("missing, stale or malformed intent configuration");
        var bytes = (byte[])config.Item1.Clone();
        var model = new IntentModel(bytes,config.Item2);
        using var doc = JsonDocument.Parse(bytes);
        Wire.Require(doc.RootElement.GetProperty("heads").TryGetProperty("reconsider",out _),
                     "missing reconsider head");
        return new IntentRound(game,model,config.Item3,config.Item4);
    }

    private static void StopIntent()
    {
        var round = LiveIntent;
        intent = null;
        var app = AppDomain.CurrentDomain;
        var stale = app.GetData(IntentKey);
        app.SetData(IntentKey,null);
        Wire.Require(stale == null,"unexpected intent rebind");
        round.Close();
    }

    internal static void OriginalIntent(Character c,string branch,int? goal)
    {
        if (seats.ContainsKey(c)) LiveIntent.Original(c,branch,goal);
    }

    internal static bool RenewIntent(Character c,Hull target,Hull[] rooms,int room,int[,] distance,int[][] links)
        => seats.ContainsKey(c) && LiveIntent.Cache(c,target,rooms,room,distance,links);

    private sealed class IntentRound
    {
        private sealed record Rank(int Frame,int Call,int Seq,int? Goal,string Binding);
        private sealed class Personal
        {
            internal Rank? Last;
            internal int Seq, Target;
            internal int? Issued;
            internal bool Dead, Used, Resumed, Rejected;
        }

        private sealed class Request(Turn turn, Prediction prediction, ActionExecutor ex, Personal owner)
        {
            internal readonly Turn Key = turn;
            internal readonly Prediction Pred = prediction;
            internal readonly Rank? Prior = owner.Last;
            internal readonly int Active = ex.Active;
            internal readonly int? Goal = ex.Active == 0 ? null : ex.Target;
            internal readonly int? Issued = ex.Active == 0 ? null : owner.Issued;
            internal string? Branch, Reason;
            internal int? Old;
            internal bool Eligible, Suggested, Applied;
            internal Rank? New;
            internal int K;
            internal double[]? Selected;
        }

        private readonly Personal[] people = {new(),new()};
        private readonly IntentMemory memory;
        private readonly string mode;
        private readonly Action<string> sink;
        private Request? open;

        internal IntentRound(string game,IntentModel model,string mode,Action<string> sink)
        {
            memory = new IntentMemory(model,game);
            this.mode = mode;
            this.sink = sink;
        }

        private Personal Owner(Character c) => people[c == recipient ? 0 : 1];

        internal void ObserveLife(Character c)
        {
            var p = Owner(c);
            if (!p.Dead && (c.IsDead || Ended113(c)))
            {
                memory.Death(episode,Who(c),frame);
                p.Dead = true;
            }
        }

        // Called before the original enter mirror, never from Rank.
        internal void Enter(Character c,ActionExecutor ex)
        {
            ObserveLife(c);
            var p = Owner(c);
            Wire.Require(open == null && !c.Removed && !p.Dead && recipient != null &&
                         (ex.Active == 0 || (ex.Active == p.Seq && ex.Target == p.Target)), "intent entry");
            var key = new Turn(episode,Who(c),frame,checked(chooseCalls[c==recipient?0:1]+1),c.CurrentHull?.ID ?? 0);
            open = new Request(key,memory.Enter(key),ex,p);
        }

        private Request Current(Character c)
        {
            if (open is not { } r || r.Key.Game != episode || r.Key.Seat != Who(c) ||
                r.Key.Frame != frame || r.Key.Call != chooseCalls[c==recipient?0:1])
                throw new InvalidOperationException("intent turn mismatch");
            return r;
        }

        internal void Original(Character c,string branch,int? goal)
        {
            var r = Current(c);
            Wire.Require(r.Branch == null,"duplicate original branch");
            r.Branch = r.Reason = branch;
            r.Old = goal;
        }

        internal bool Cache(Character c,Hull target,Hull[] rooms,int room,int[,] distance,int[][] links)
        {
            var r = Current(c);
            var p = Owner(c);
            Wire.Require(r.Branch == null,"duplicate cache branch");
            r.Branch = "cache";
            r.Old = target.ID;
            string Reason()
            {
                if (p.Dead || c.Removed || c.IsDead || c.IsIncapacitated || Ended113(c)) return "inactive";
                if (r.Key.Origin == target.ID) return "same_room";
                if (r.Key.Origin <= 0 || !ReferenceEquals(c.CurrentHull,rooms[room]) ||
                    rooms[room].Removed || target.Removed || target.ID == 0 ||
                    rooms[room].Submarine == null || rooms[room].Submarine != target.Submarine) return "invalid_room";
                if (r.Active == 0) return "interrupted";
                if (p.Resumed) return "unranked_resume";
                if (r.Prior is not { } prior || prior.Seq != r.Active ||
                    prior.Goal != r.Old || r.Goal != r.Old) return "ticket_mismatch";
                if (p.Rejected) return "dispatch_rejected";
                if (r.Issued == null) return "not_issued";
                if (p.Used) return "used";
                if (frame-prior.Frame < 60) return "too_soon";
                // The same six-hop predicate as PatrolRoute. No call into the scorer, no candidate mutation.
                int count = 0;
                for (int i=0;i<rooms.Length;i++)
                {
                    if (i==room || distance[room,i] is <1 or >6 || links[i].Length==0) continue;
                    if (rooms[i].Removed || rooms[i].Submarine != target.Submarine) return "invalid_room";
                    if (++count>64) return "over_capacity";
                }
                return count == 0 ? "unreachable" : "eligible";
            }
            r.Reason = Reason();
            r.Eligible = r.Reason == "eligible";
            r.Suggested = r.Eligible && r.Pred.logits["reconsider"] >= 0;
            r.Applied = r.Suggested && mode == "active";
            return r.Applied;
        }

        // Copy the exact response of the lower selector. It remains the sole consumer of route draws.
        internal void Stage(Character c,string wire,int index,int[] legal)
        {
            var r = Current(c);
            using var doc = JsonDocument.Parse(wire);
            var ctx = doc.RootElement.GetProperty("context");
            var packet = doc.RootElement.GetProperty("packet");
            var ids = ctx.GetProperty("legal");
            var rows = packet.GetProperty("rows");
            int call = ctx.GetProperty("call").GetInt32(), seq = ctx.GetProperty("seq").GetInt32();
            Wire.Require(r.Branch != null && r.New == null && (r.Branch != "cache" || r.Applied) &&
                         ctx.GetProperty("game").GetString() == r.Key.Game &&
                         ctx.GetProperty("seat").GetString() == r.Key.Seat &&
                         ctx.GetProperty("frame").GetInt32() == r.Key.Frame &&
                         ctx.GetProperty("origin").GetInt32() == r.Key.Origin &&
                         call == (r.Prior?.Call ?? 0)+1 && seq == seats[c].Count+1 &&
                         packet.GetProperty("version").GetString()=="route-descriptor/1" &&
                         ids.GetArrayLength()==legal.Length && rows.GetArrayLength()==legal.Length &&
                         legal.Length<=64 && (legal.Length==0 ? index==-1 : (uint)index<legal.Length),
                         "intent rank identity");
            for (int i=0;i<legal.Length;i++)
                Wire.Require(ids[i].GetInt32()==legal[i] && rows[i].GetProperty("id").GetInt32()==legal[i],
                             "intent order");
            r.K = legal.Length;
            r.Selected = index<0 ? null : Wire.Vector(rows[index].GetProperty("values"),6);
            var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(wire))).ToLowerInvariant();
            r.New = new Rank(frame,call,seq,index<0 ? null : legal[index],hash);
        }

        // Observed after the original execution mirror, including unranked resumptions.
        internal void Opened(Character c,ActionExecutor ex,int[]? legal)
        {
            var p = Owner(c);
            Wire.Require(ex.Active == p.Seq+1 && ex.Target>0 && !p.Dead,"intent execution order");
            if (legal != null)
            {
                var r = Current(c);
                Wire.Require(r.New?.Seq == ex.Active && r.New.Goal == ex.Target &&
                             r.K == legal.Length,"intent execution target");
            }
            else Wire.Require(open == null,"resume during rank");
            p.Seq = ex.Active;
            p.Target = ex.Target;
            p.Issued = null;
            p.Resumed = legal == null;
            p.Rejected = false;
        }

        // Only a successful return from the original Dispatch counts as an issue.
        internal void Dispatched(Character c,int seq,int target,bool sent)
        {
            var p = Owner(c);
            Wire.Require(seq == p.Seq && target == p.Target && open == null,"intent dispatch owner");
            p.Rejected = !sent;
            if (sent) p.Issued ??= frame;
        }

        internal void Complete(Character c,ActionExecutor ex,int? goal)
        {
            var r = Current(c);
            var p = Owner(c);
            bool ranked = r.New != null;
            Wire.Require(r.Branch != null && r.Reason != null &&
                         ranked == (r.Branch=="cache" ? r.Applied : r.Branch!="no_room") &&
                         (ranked ? r.New!.Goal==goal : r.Old==goal) &&
                         (!ranked || goal==null || (ex.Active==r.New!.Seq && ex.Target==goal)) &&
                         (!r.Applied || r.K>0),"intent return");
            memory.Complete(r.Key,ranked,goal,r.K,r.Selected);
            if (ranked) { p.Last = r.New; p.Used = false; }
            else if (r.Eligible) p.Used = true;
            var t = r.Key;
            var data = JsonSerializer.Serialize(new {
                schema="patrol-intent-gate/1", game=t.Game, seat=t.Seat, actor=(int)c.ID, frame=t.Frame,
                call=t.Call, origin=t.Origin, mode, branch=r.Branch, reason=r.Reason, oldGoal=r.Old,
                activeSeq=r.Active, activeGoal=r.Goal, issued=r.Issued, rankFrame=r.Prior?.Frame,
                rankCall=r.Prior?.Call, rankSeq=r.Prior?.Seq, rankGoal=r.Prior?.Goal, rankBinding=r.Prior?.Binding,
                eligible=r.Eligible, suggested=r.Suggested, applied=r.Applied,
                ranked, goal, options=r.K, selected=r.Selected, r.Pred.x, r.Pred.h, r.Pred.logits
            });
            open = null;
            sink(data);
        }

        internal void Close()
        {
            Wire.Require(open == null,"unfinished intent request");
            memory.Close();
        }
    }
}
