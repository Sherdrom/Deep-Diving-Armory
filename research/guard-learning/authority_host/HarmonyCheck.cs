// Pure substitute types. No game references, no patching any method outside this fixture.
using System;
using System.Linq;
using System.Runtime.CompilerServices;
using HarmonyLib;

sealed class Character {}
sealed class Item
{
    public int Count;
    [MethodImpl(MethodImplOptions.NoInlining)]
    public bool TryInteract(Character user,bool ignoreRequiredItems=false,bool forceSelectKey=false,bool forceUseKey=false)
    {
        Count++;
        return forceSelectKey;
    }
}

[HarmonyPatch(typeof(Item),nameof(Item.TryInteract))]
static class Other
{
    internal static bool Suppress;
    [HarmonyPriority(Priority.First)]
    static bool Prefix()=>!Suppress;
}

[HarmonyPatch(typeof(Item),nameof(Item.TryInteract))]
static class Witness
{
    internal static Item Expected=new();
    internal static Character Actor=new();
    internal static int Before,After;
    internal static bool Ran,Result;
    static void Prefix(Item __instance,Character __0)
    {
        if(__instance!=Expected || __0!=Actor) throw new Exception("prefix identity");
        Before++;
    }
    static void Postfix(Item __instance,Character __0,bool __runOriginal,bool __result)
    {
        if(__instance!=Expected || __0!=Actor) throw new Exception("postfix identity");
        After++;
        Ran=__runOriginal;
        Result=__result;
    }
}

static class Test
{
    static int Main()
    {
        var h=new Harmony("offline.synthetic.authority");
        h.PatchAll(typeof(Test).Assembly);
        var item=Witness.Expected;
        foreach(var (n,skip,key) in new[]{(1,false,true),(2,false,false),(3,true,true)})
        {
            Other.Suppress=skip;
            bool ok=item.TryInteract(Witness.Actor,forceSelectKey:key);
            Console.WriteLine($"{n} prefixes={Witness.Before} postfixes={Witness.After} ran={Witness.Ran} result={Witness.Result} actual={ok} bodies={item.Count}");
            if(Witness.Before!=n || Witness.After!=n || Witness.Ran==skip ||
               ok!=(!skip && key) || ok!=Witness.Result || item.Count!=Math.Min(2,n)) return 1;
        }
        return 0;
    }
}
