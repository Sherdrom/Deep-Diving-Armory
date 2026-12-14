using System;
using System.Collections.Generic;
using System.Reflection;

// The production projection substitutes Read only for existing GetValue calls.
// Never keep a Type, an assembly, a FieldInfo, a delegate or the value in the ledger.
static partial class Reads {
    internal sealed record Stamp(int round, int instance, Guid module, int token,
        string owner, string field, string site);
    static readonly Dictionary<(int,Guid,int),Stamp> seen=new();
    static int epoch=-1;
    internal static void Begin(int round) {
        seen.Clear();
        epoch=round;
    }
    static void Note(FieldInfo f,string site) {
        if(epoch<0 || f==null || !f.IsStatic || f.IsLiteral || f.DeclaringType==null ||
           f.DeclaringType.IsGenericType || f.IsDefined(typeof(ThreadStaticAttribute),false))return;
        var t=f.DeclaringType;
        var a=Identity.Bind(t,"completed static read",false);
        var k=(a,f.Module.ModuleVersionId,f.MetadataToken);
        seen.TryAdd(k,new(epoch,a,k.Item2,k.Item3,t.FullName,f.Name,site));
    }
    internal static object Read(FieldInfo f,object target,string site) {
        var value=f.GetValue(target);
        if(target==null)Note(f,site);
        return value;
    }
    internal static Stamp Witness(int instance,FieldInfo f) {
        if(f==null || !seen.TryGetValue((instance,f.Module.ModuleVersionId,f.MetadataToken),out var s))return null;
        var t=f.DeclaringType;
        return s.round==epoch && s.owner==t.FullName && s.field==f.Name &&
               ReferenceEquals(t.Assembly,Identity.Resolve(instance,t.Assembly.GetName().Name)) ? s : null;
    }
}
