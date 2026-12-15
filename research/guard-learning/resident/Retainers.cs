using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using Barotrauma;

// Separate failure-only search: stop each root at the FIRST object from a retiring
// population. This avoids following the old world through thousands of internal cycles.
static partial class Paths
{
    sealed record Link(Root root, string population, int ordinal, Edge[] edges, WeakReference[] witnesses,
                       WeakReference target, int token, Guid mvid, int context);
    sealed record Walk(List<Link> links, List<object> counts);

    static IEnumerable<(Type owner,string names)> Known(Type bridge) {
        var game=typeof(GameMain).Assembly;
        yield return (typeof(GameMain),"GameSession Server GameScreen NetLobbyScreen <Instance>k__BackingField world");
        yield return (typeof(Submarine),"MainSubs bodies bodyDist checkSubmarineBorders lastPickedFixture loaded visibleEntities");
        yield return (typeof(Hull),"cachedDistances priorityQueue EntityGrids HullList");
        yield return (typeof(MapEntity),"MapEntityList gapUpdateList highlightedEntities tempHighlightedEntities");
        yield return (typeof(AchievementManager),"roundData pathFinder cachedDistances");
        yield return (typeof(Entity),"dictionary Spawner");
        yield return (typeof(Character),"CharacterList");
        yield return (typeof(StatusEffect),"DurationList intervalsToRemove");
        yield return (typeof(Barotrauma.TaskPool),"taskActions");
        yield return (typeof(CoroutineManager),"Coroutines");
        yield return (typeof(Item),"ItemList _dangerousItems _repairableItems _cleanableItems _planterItems _deconstructItems _sonarVisibleItems _turretTargetItems _chairItems _containerItems itemsWithPendingConditionUpdates");
        yield return (typeof(WayPoint),"WayPointList");
        yield return (typeof(PhysicsBody),"activeBodyList list");
        yield return (typeof(Ragdoll),"list");
        yield return (typeof(Barotrauma.Items.Components.Powered),"Grids ChangedConnections poweredList");
        yield return (bridge,"seats observations positions recipient boat pending selector");
        yield return (bridge.Assembly.GetType("DDA.EnemyAI.GuardSystem",true),"session guards recording");
        yield return (bridge.Assembly.GetType("DDA.EnemyAI.GuardOptics",true),"flashlights");
        yield return (bridge.Assembly.GetType("DDA.EnemyAI.GuardSenses",true),"lightRanges smokeClouds");
        yield return (game.GetType("Barotrauma.PluginData",true),"LoadedPluginData SettingsServices cachedDelegates");
        yield return (typeof(AfflictionPrefab),"Prefabs");
        yield return (typeof(JobPrefab),"Prefabs");
        yield return (typeof(CharacterPrefab),"Prefabs");
        yield return (typeof(ItemPrefab),"Prefabs");
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static Walk Discover(List<WeakReference> old,
        List<(int round,string kind,WeakReference[] refs)> sets, Type bridge) {
        var wanted=new Dictionary<object,(string kind,int n,WeakReference target)>(ReferenceEqualityComparer.Instance);
        void Add(WeakReference w,string kind,int n) {
            if(w.Target is {} x) wanted.TryAdd(x,(kind,n,w));
        }
        for(int i=0;i<old.Count;i++)Add(old[i],"primary",i);
        foreach(var group in sets)
            for(int i=0;i<group.refs.Length;i++)Add(group.refs[i],group.round+"/"+group.kind,i);
        var members=new Dictionary<Type,FieldInfo[]>();
        var links=new List<Link>();
        var costs=new List<object>();
        var clock=Stopwatch.StartNew();
        int reads=0, nodes=0;
        foreach(var (owner,names) in RoundOwners(bridge).Concat(Known(bridge))) {
            int id=Identity.Bind(owner,"resident teardown owner",false);
            foreach(string field in names.Split(' ')) {
                var f=owner.GetField(field,Static);
                if(f==null || f.IsLiteral || f.IsDefined(typeof(ThreadStaticAttribute),false) ||
                   Weak(f.FieldType) || Omit(f.FieldType) || Leaf(f.FieldType))continue;
                var root=new Root("owner",owner.Assembly.GetName().Name,owner.FullName,field,
                    owner.TypeInitializer==null?"no-cctor":"observed",id);
                int start=reads,past=nodes;
                string status="exhausted";
                var q=new List<Node>();
                var seen=new HashSet<object>(ReferenceEqualityComparer.Instance);
                bool hit=false;
                bool Limit() {
                    if(clock.Elapsed.TotalSeconds>2.7 || reads>=ReadsLimit-Levels-2 || nodes>=Nodes ||
                        nodes-past>=9000 || reads-start>=75000) {status="bounded";return true;}
                    return false;
                }
                void Visit(object value,int parent,int depth,FieldInfo via,int index) {
                    if(value==null || hit)return;
                    var t=value.GetType();
                    if(Weak(t)||Omit(t)||Leaf(t)||t==typeof(ContentPackage)||(!t.IsValueType && !seen.Add(value)))return;
                    if(depth>Levels){status="depth";return;}
                    q.Add(new Node(value,parent,depth,via,index,0)); nodes++;
                    if(!wanted.TryGetValue(value,out var found))return;
                    var x=Capture(found.n,root,q);
                    links.Add(new Link(root,found.kind,found.n,x.edges,x.witnesses,found.target,
                        f.MetadataToken,f.Module.ModuleVersionId,Identity.Context(id)));
                    status="candidate";hit=true;
                }
                if(!Limit()) {
                    reads++;
                    var value=f.GetValue(null);
                    observedRoots[(id,f.MetadataToken)]=f.Module.ModuleVersionId;
                    Visit(value,-1,0,f,-1);
                }
                for(int cursor=0;!hit && cursor<q.Count && !Limit();cursor++){
                    var n=q[cursor];
                    if(n.obj is Array a) {
                        if(a.Rank!=1 || a.GetLowerBound(0)!=0){status="array";continue;}
                        for(int j=0;!hit && j<a.Length && !Limit();j++) {
                            reads++;Visit(a.GetValue(j),cursor,n.depth+1,null,j);
                        }
                    } else {
                        var t=n.obj.GetType();
                        if(!members.TryGetValue(t,out var list))members.Add(t,list=Members(t));
                        foreach(var m in list) {
                            if(hit||Limit())break;
                            if(Weak(m.FieldType))continue;
                            reads++;Visit(m.GetValue(n.obj),cursor,n.depth+1,m,-1);
                        }
                    }
                }
                costs.Add(new{root,token=f.MetadataToken,module=f.Module.ModuleVersionId,nodes=nodes-past,reads=reads-start,status});
            }
        }
        return new Walk(links,costs);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static object Investigate(List<WeakReference> old,
        List<(int round,string kind,WeakReference[] refs)> sets,Type bridge) {
        var scan=Discover(old,sets,bridge);
        Resident.Collect();
        var proofs=scan.links.Select(x=>{
            var check=Replay(new Candidate(0,x.root,x.edges,x.witnesses),new[]{x.target});
            return new {x.root,x.population,x.ordinal,x.token,x.mvid,x.context,x.edges,
                       check.confirmed,check.reason,check.replay};
        }).ToArray();
        return new {scan.counts,proofs};
    }
}
