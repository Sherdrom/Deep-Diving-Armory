using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;

// Bind an actual user of each module. A second ALC with the same name and MVID
// cannot supply a field or a stamp. Store only scalar metadata across GC.
static partial class Reads {
    static readonly Dictionary<string,int> owners=new();
    internal static void Attach(params Type[] active) {
        if(epoch!=0 || owners.Count!=0)throw new InvalidOperationException("scope lifetime");
        foreach(var t in active)
            owners.Add(t.Assembly.GetName().Name,Identity.Bind(t,"direct module user",false));
    }
    internal static Paths.Root[] Roots() => Catalog.Roots.Select(r=>
        r with {instance=owners[r.assembly]}).ToArray();
    internal static object Inventory(Paths.Root[] roots) {
        const BindingFlags flags=BindingFlags.Static|BindingFlags.DeclaredOnly|
                                 BindingFlags.Public|BindingFlags.NonPublic;
        var fields=roots.Select(r=>{
            var a=Identity.Resolve(r.instance,r.assembly)??throw new InvalidOperationException("unbound");
            var t=a.GetType(r.owner,true,false);
            var f=t.GetField(r.field,flags);
            if(!ReferenceEquals(a,t.Assembly) || f==null || !ReferenceEquals(t,f.DeclaringType) ||
               !f.IsStatic || f.Module.ModuleVersionId!=a.ManifestModule.ModuleVersionId)
                throw new InvalidOperationException("field drift");
            return new {root=r,context=Identity.Context(r.instance),module=f.Module.ModuleVersionId,
                token=f.MetadataToken,cctor=t.TypeInitializer!=null,witness=Witness(r.instance,f)};
        }).ToArray();
        return new {schema="root-read/134",round=epoch,fields};
    }
}
