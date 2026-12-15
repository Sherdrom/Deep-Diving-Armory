using System;
using System.IO;
using System.Text;
using System.Text.Json;
using File = System.IO.File;
using Path = System.IO.Path;

// The host installs the gate for one episode. The mod consumes the tuple before the first call.
// Never retain an actor, a callback to the engine, or the previous episode's recurrent state here.
static partial class Probe
{
    const string IntentSlot = "dda.patrol.intent.live/1";

    static void VerifyIntentDetached()
    {
        Need(AppDomain.CurrentDomain.GetData(IntentSlot) == null &&
             Field(bridge, "intent") == null, "retained high-level controller");
    }

    static void IntentGame(int index, Resident port, Action<TextWriter> play)
    {
        VerifyIntentDetached();
        string mode = game.EndsWith("-" + Trust.ActiveLane + "-" + index + "-L", StringComparison.Ordinal)
            ? "active" : "shadow";
        string name = "intent" + index + ".jsonl";
        string file = Path.Combine(Output, name);
        var app = AppDomain.CurrentDomain;
        byte[] data = Convert.FromBase64String(Trust.IntentWeights);
        Need(Trust.Role=="L" && Resident.Hash(data)==Trust.IntentDigest, "intent weights");
        int rows = 0;
        using (var stream = new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        using (var sink = new StreamWriter(stream,new UTF8Encoding(false)) { NewLine="\n" })
        {
            Action<string> accept = text =>
            {
                Need(!string.IsNullOrEmpty(text) && !text.Contains('\n') && !text.Contains('\r'), "intent row");
                sink.WriteLine(text);
                rows++;
            };
            app.SetData(IntentSlot, Tuple.Create(data, Trust.IntentDigest, mode, accept));
            try
            {
                ObserveRound(index, port, play);
                Need(app.GetData(IntentSlot)==null && Field(bridge,"intent")!=null, "inactive intent");
                sink.Flush();
                stream.Flush(true);
            }
            finally
            {
                app.SetData(IntentSlot, null);
            }
        }
        Emit("intent_seal", new {index, episode=game, name, mode, rows, sha=Hash(file),
             policy=Trust.IntentDigest, job=Trust.Job[index]});
    }
}
