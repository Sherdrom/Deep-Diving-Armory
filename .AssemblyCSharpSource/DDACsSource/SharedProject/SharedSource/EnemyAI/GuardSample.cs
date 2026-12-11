using System;
using System.Collections.Generic;

namespace DDA.EnemyAI;

// Contact is a local sighting number. Zero means no confirmed visual contact.
internal readonly record struct GuardSample(GuardObservation Input, GuardAction Action)
{
    internal string ToCsv()
    {
        var o = Input;
        return FormattableString.Invariant($"DDA1,{o.Time:R},{o.Contact},{o.Cue},{o.CueAge:R},{o.AtCue},{o.AwayFromPost},{o.AnotherGuardResponding},{o.SameDoorway},{o.CueDuration:R},{Action}");
    }
}

internal sealed class GuardRecording(ushort id, int tier)
{
    internal const int Limit = 1800;
    internal ushort Id { get; } = id;
    internal int Tier { get; } = tier;
    internal List<GuardSample> Samples { get; } = new();
    internal void Add(GuardObservation input, GuardAction action)
    {
        if (Samples.Count < Limit) { Samples.Add(new GuardSample(input, action)); }
    }
}
