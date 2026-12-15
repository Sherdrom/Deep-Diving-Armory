using System;
using System.Globalization;

// This value contains no references to native objects, jobs, sessions or callbacks.
internal readonly struct SetupProbe
{
    readonly int index, slot, phase, startGen;
    readonly double start;
    const long HeapCap = 512L << 20;

    internal SetupProbe(string game, int seed, int cap, int oldCount, int cohorts, int phase)
    {
        var parts = game.Split('-');
        int i = oldCount / 6;
        if (cap != 5 || seed != 27255 || (uint)phase > 1 || (uint)i >= cap ||
            oldCount != 6*i || cohorts != 11*i+1 || parts.Length < 4 ||
            parts[^1] != "L" || parts[^2] != i.ToString(CultureInfo.InvariantCulture) ||
            parts[^3].Length != 1 || (uint)(parts[^3][0]-'a') >= 4)
            throw new InvalidOperationException("map setup assignment");
        this.index = i;
        this.slot = parts[^3][0]-'a';
        this.phase = phase;
        startGen = GC.CollectionCount(GC.MaxGeneration);
        start = NativeClock.Now();
    }

    internal static bool UseOne(int phase, int slot, int index, long heap)
        => ((phase+(slot==0 || slot==3 ? 0 : 1)+index)&1) == 0 && heap > 0 && heap <= HeapCap;

    internal object Finish(int pumps, double clock, bool priorDead, double vesselStart, double vesselEnd)
    {
        if (!priorDead || (uint)pumps > 120)
            throw new InvalidOperationException("map setup boundary");
        double ready = NativeClock.Now();
        int readyGen = GC.CollectionCount(GC.MaxGeneration);
        // Preserve discovery of finalizers and the complete wait on both arms.
        // Neither this call nor the conditional second collection is round teardown.
        GC.Collect();
        double collected = NativeClock.Now();
        GC.WaitForPendingFinalizers();
        double waited = NativeClock.Now();
        int waitedGen = GC.CollectionCount(GC.MaxGeneration);
        long heap = GC.GetTotalMemory(false);
        if (waitedGen <= readyGen || heap <= 0)
            throw new InvalidOperationException("map setup collection");
        bool single = UseOne(phase, slot, index, heap);
        if (!single) GC.Collect();
        double finish = NativeClock.Now();
        int finishGen = GC.CollectionCount(GC.MaxGeneration);
        if (!single && finishGen <= waitedGen)
            throw new InvalidOperationException("map setup second collection");
        return new {schema="setup-gc/1", phase, slot, index, pumps, clock, priorDead, single, heap, vesselStart, vesselEnd,
            start, ready, collected, waited, finish, startGen, readyGen, waitedGen, finishGen};
    }
}
