using System;
using System.Linq;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using Barotrauma;

// These are runtime owners, not a scan of every type in the AppDomain.
// No stored strong references to a game object, even between the two path passes.
static partial class Paths
{
    static readonly HashSet<Type> components=new();
    static readonly Dictionary<(int,int),Guid> observedRoots=new();

    internal static void BeginOwners() {
        components.Clear();
        observedRoots.Clear();
        foreach(var x in Item.ItemList)
            foreach(var part in x.Components)
                for(var t=part.GetType();t!=null && t!=typeof(object);t=t.BaseType)
                    components.Add(t);
    }

    // Resolve the actual assembly instance registered with native PluginData. A
    // duplicate from another load context cannot testify about its statics.
    static IEnumerable<Assembly> Plugins() {
        var p=typeof(GameMain).Assembly.GetType("Barotrauma.PluginData",true);
        var loaded=(IEnumerable)p.GetField("LoadedPluginData",Static).GetValue(null);
        var field=p.GetField("pluginAssembly",Instance);
        foreach(var plugin in loaded) {
            if(!ReferenceEquals(plugin.GetType(),p))throw new InvalidOperationException("foreign plugin");
            yield return (Assembly)field.GetValue(plugin);
        }
    }

    static IEnumerable<(Type owner,string names)> RoundOwners(Type bridge) {
        foreach(var t in components.OrderBy(t=>t.FullName,StringComparer.Ordinal)) {
            if(t.IsGenericType)continue;
            var fields=t.GetFields(Static).Where(f=>!f.IsLiteral && !Leaf(f.FieldType) &&
                !Omit(f.FieldType) && !Weak(f.FieldType)).Select(f=>f.Name);
            string names=string.Join(" ",fields);
            if(names.Length>0)yield return(t,names);
        }
        var engine=typeof(GameMain).Assembly;
        // All are native systems used by the current round, boot or EndRound.
        foreach(var (owner,fields) in new[]{
            ("AITarget","List"),("Structure","WallList explosionOnBroken"),("Gap","GapList"),
            ("CrossThread","enqueuedTasks"),("CoroutineManager","coroutinePass"),
            ("AIObjectiveFindThieves","lastInspectionTimes"),("DelayedEffect","DelayList"),
            ("Explosion","distFactors damages modifiedAfflictions damagedStructures"),
            ("SubmarineInfo","savedSubmarines"),("AnimationParams","allAnimations"),
            ("RagdollParams","allRagdolls"),("DebugConsole","activeQuestionCallback commands"),
            ("Networking.GameServer","pendingMessagesToOwner"),("GameMode","PresetList"),
            ("Plugins.PluginLoader","TransientServices loadedPlugins"),("Plugins.PluginServiceProvider","Services")
        })yield return(engine.GetType("Barotrauma."+owner,true),fields);
        foreach(var a in Plugins()) {
            if(ReferenceEquals(a,bridge.Assembly)) {
                yield return(a.GetType("EntitySpawnerBudget.Plugin+DeferredLoadouts",true),"Pending");
                yield return(a.GetType("DDA.AmmoLoading.ManualMagazineLoading",true),"active");
            }
            if(a.GetType("Barotrauma.LuaCs.Plugin",false) is {} self) {
                yield return(a.GetType("Barotrauma.LuaCs.HarmonyEventPatchesService",true),
                    "_impactRagdoll _eventService _loggerService");
                yield return(a.GetType("Barotrauma.LuaCsSetup",true),"_luaCsSetup");
                yield return(self,"_statusEffectService _debugConsole _ownTransientServices");
            }
            if(a.GetType("VanillaComponentsExpanded.VCEPlugin",false) is {} vce) {
                yield return (vce,"HookService SettingsService ContentFileRegistrar ItemComponentRegistrar");
            }
        }
    }
    static FieldInfo Reopen(Root r) {
        if(r.group!="owner")return Lookup(r);
        var a=Identity.Resolve(r.instance,r.assembly);
        var t=a?.GetType(r.owner,false,false);
        var f=t?.GetField(r.field,Static);
        if(f==null || !ReferenceEquals(t.Assembly,a) || !ReferenceEquals(t,f.DeclaringType) ||
           !observedRoots.TryGetValue((r.instance,f.MetadataToken),out var stamp) ||
           f.Module.ModuleVersionId!=stamp || !f.IsStatic)return null;
        return f;
    }
}
