#if !INTENT_BCL || !SANDBOX || SERVER || CLIENT
#error No engine integration
#endif
using System.IO;
using System.Reflection;
using System.Text.Json;
using DDA.Research.Intent;

namespace DDA.EnemyAI;

// Compiled only with Fixture and the synthetic WorldTypes. All original port files stay unchanged.
internal static partial class PatrolBridge
{
    static string mode = "";
    static bool spent;

    internal static void SandboxOpen(string testMode,string source,string pin)
    {
        Resident.Check(shadow==null && mode=="" && !spent && AppDomain.CurrentDomain.GetData(IntentKey)==null,
                       "test isolation");
        mode=testMode;
        if (source=="-") return;
        Action<string> observe = line=>{
            using var json = JsonDocument.Parse(line);
            Fixture.Record("prediction",json.RootElement);
        };
        var bytes = File.ReadAllBytes(source);
        Resident.Check(Resident.Hash(bytes)==pin,"fixture model");
        AppDomain.CurrentDomain.SetData(IntentKey,Tuple.Create(bytes,pin,observe));
    }

    internal static void SandboxClosed()
    {
        Resident.Check(shadow==null && AppDomain.CurrentDomain.GetData(IntentKey)==null,"old shadow");
        mode="";
        spent=false;
    }

    // This test-only return value can veto just the existing cache hit. Never select a destination here.
    internal static bool SandboxRenew(Character c,int cached,int hops,int exits)
    {
        if (mode=="off" || !seats.TryGetValue(c,out var ex)) return false;
        var seat=Who(c);
        int call=chooseCalls[c==recipient?0:1];
        bool window=episode==Fixture.Game && seat=="h0" && frame==2 && call==2 && !spent;
        bool experiment=window && mode is "trial" or "noKeep" or "noRank" or "busy" or "wrongTicket";
        int prior=ex.Active;
        int expectedPrior=mode=="wrongTicket" ? 2 : 1;
        bool same=prior==expectedPrior && ex.Target==cached && cached>0;
        bool interrupted=mode=="busy" || !same || c.IsDead || c.Removed || c.IsIncapacitated || Ended113(c);
        bool canKeep=same && mode!="noKeep" && c.CurrentHull!=null && c.CurrentHull.ID!=cached;
        // A concrete eligible candidate witnesses the nonempty domain without calling Rank to peek.
        bool canRank=mode!="noRank" && hops is >=1 and <=6 && exits>0;
        var action=RouteIntent.Legacy;
        if (shadow!=null)
        {
            // Read only the active fixture's exact pending memory. No duplicate inference or field writes.
            var memory=(IntentMemory)typeof(ShadowRound)
                .GetField("memory",BindingFlags.Instance|BindingFlags.NonPublic)!.GetValue(shadow)!;
            var turn=new Turn(episode,seat,frame,call,c.CurrentHull?.ID ?? 0);
            action=memory.Choose(turn,canKeep,canRank,interrupted,experiment);
        }
        if (window) spent=true;
        Fixture.Record("gate",new {episode,frame,seat,call,cached,prior,expectedPrior,window,experiment,canKeep,
            canRank,interrupted,decision=action.ToString()});
        return action==RouteIntent.Renew;
    }
}
