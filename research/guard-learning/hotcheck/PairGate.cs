using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Threading;

// Only the first boundary of a two-pair training wave. This rendezvous
// never grants an ACK, a model or permission to advance the simulation.
internal static class PairGate
{
    internal static void Join(string episode)
    {
        var nonce = Environment.GetEnvironmentVariable("CHALLENGE");
        Resident.Check(!string.IsNullOrEmpty(nonce) && !File.Exists("pair.open"), "stale pair");
        string stamp = Resident.Hash(Encoding.UTF8.GetBytes($"{Environment.ProcessId}:{nonce}:{episode}"));
        File.WriteAllText("pair.tmp", stamp);
        File.Move("pair.tmp", "pair.ready");
        var wait = Stopwatch.StartNew();
        while (!File.Exists("pair.open"))
        {
            Resident.Check(wait.Elapsed.TotalSeconds < 125, "peer cleanup deadline");
            Thread.Sleep(10);
        }
        using var response = JsonDocument.Parse(File.ReadAllBytes("pair.open"));
        Resident.Check(wait.Elapsed.TotalSeconds < 125 && response.RootElement.GetString() == stamp,
                       "wrong or late peer response");
    }
}
