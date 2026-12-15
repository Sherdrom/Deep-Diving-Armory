using System;
using System.Runtime.InteropServices;
static class NativeClock {
    [StructLayout(LayoutKind.Sequential)] struct Stamp { internal long sec; internal long ns; }
    [DllImport("libSystem.B.dylib", EntryPoint="clock_gettime")]
    static extern int Get(int id, out Stamp t);
    // Same Darwin CLOCK_MONOTONIC as the external watch. Never infer overlap from process start.
    internal static double Now() {
        if(Get(6,out var t)!=0)throw new InvalidOperationException("monotonic clock");
        return t.sec+t.ns/1e9;
    }
}
