using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;

// Only weak handles and metadata survive a round. Never select by a display name or MVID alone.
static class Identity {
    sealed record Anchor(WeakReference<Assembly> image, WeakReference<AssemblyLoadContext> context,
                         Guid mvid, int alc, string label, string proof, HashSet<string> initialized);
    static readonly List<Anchor> anchors=new();
    static readonly List<WeakReference<AssemblyLoadContext>> contexts=new();

    internal static int Bind(Type actual,string proof,bool initialized=true) {
        var a=actual.Assembly;
        var c=AssemblyLoadContext.GetLoadContext(a) ?? throw new InvalidOperationException("no context");
        int id=anchors.FindIndex(x=>x.image.TryGetTarget(out var q) && ReferenceEquals(a,q));
        if(id<0) {
            int n=contexts.FindIndex(w=>w.TryGetTarget(out var q) && ReferenceEquals(c,q));
            if(n<0) { n=contexts.Count; contexts.Add(new(c)); }
            id=anchors.Count;
            anchors.Add(new(new(a),new(c),a.ManifestModule.ModuleVersionId,n,a.GetName().Name,proof,new()));
        }
        var handle=anchors[id];
        if(!ReferenceEquals(Resolve(id,handle.label),a))throw new InvalidOperationException("changed assembly");
        if(initialized)handle.initialized.Add(actual.FullName);
        return id;
    }
    internal static Assembly Resolve(int id,string name) {
        if((uint)id>=(uint)anchors.Count)return null;
        var x=anchors[id];
        if(x.label!=name || !x.image.TryGetTarget(out var a) || !x.context.TryGetTarget(out var c) ||
           !ReferenceEquals(AssemblyLoadContext.GetLoadContext(a),c) || a.ManifestModule.ModuleVersionId!=x.mvid ||
           !c.Assemblies.Any(q=>ReferenceEquals(q,a)))return null;
        return a;
    }
    internal static bool Active(Paths.Root r,Type t) =>
        ReferenceEquals(t.Assembly,Resolve(r.instance,r.assembly)) && anchors[r.instance].initialized.Contains(t.FullName);
    internal static Paths.Root[] Roots(Paths.Root[] catalog) {
        // An unwitnessed copy is not a substitute for the live type, including for beforefieldinit.
        return catalog.SelectMany(r=>anchors.Select((a,i)=>(a,i))
            .Where(x=>x.a.label==r.assembly && Resolve(x.i,r.assembly)!=null)
            .Select(x=>r with {instance=x.i})).ToArray();
    }
    internal static object Report(Paths.Root[] catalog) {
        var loaded=AppDomain.CurrentDomain.GetAssemblies().Where(a=>!a.IsDynamic).ToArray();
        var rows=anchors.Select((x,id)=>new {
            id,name=x.label,mvid=x.mvid,context=x.alc,proof=x.proof,
            live=Resolve(id,x.label)!=null,active=x.initialized.OrderBy(y=>y).ToArray(),
            sameName=loaded.Count(a=>a.GetName().Name==x.label),
            sameImage=loaded.Count(a=>a.GetName().Name==x.label && a.ManifestModule.ModuleVersionId==x.mvid)
        }).ToArray();
        return new {instances=rows,planned=catalog.Length,bound=Roots(catalog).Length,
            unbound=catalog.Where(r=>!rows.Any(a=>a.live && a.name==r.assembly)).Select(r=>r.assembly).Distinct().ToArray()};
    }
}
