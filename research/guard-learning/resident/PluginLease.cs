using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;

// This adapter retires one script environment inside the registered Lua plugin.
// The native plugin and DDA assemblies, CLR, content and engine stay in place.
static partial class Paths
{
    static object FieldOf(object owner,string field) =>
        owner.GetType().GetField(field,Instance).GetValue(owner);
    static object Service(object controller,string name) =>
        controller.GetType().GetMethod("get_"+name,Instance).Invoke(controller,null);

    static (object scripts,object script,object timer) Services(object setup) {
        var scripts=Service(setup,"LuaScriptManagementService");
        var timer=Service(setup,"Timer");
        Resident.Check(scripts.GetType().Assembly==setup.GetType().Assembly &&
            timer.GetType().Assembly==setup.GetType().Assembly &&
            timer.GetType().FullName=="Barotrauma.LuaCsTimer" &&
            ReferenceEquals(FieldOf(scripts,"_luaCsTimer"),timer),"foreign script service");
        return(scripts,FieldOf(scripts,"_script"),timer);
    }

    static void Transition(object setup,string from,string to) {
        var t=setup.GetType();
        Resident.Check(State(setup)==from,"unexpected plugin state");
        var mode=t.Assembly.GetType("Barotrauma.RunState",true);
        t.GetMethod("SetRunState",Instance,null,new[]{mode},null).Invoke(setup,new[]{Enum.Parse(mode,to)});
        Resident.Check(State(setup)==to,"script transition");
    }

    static int CheckTimers(object timer,object script) {
        var actions=(IList)FieldOf(timer,"timedActions");
        foreach(var a in actions) {
            var task=(Delegate)FieldOf(a,"<Action>k__BackingField");
            var convert=task.Target;
            Resident.Check(task.GetInvocationList().Length==1 && convert!=null &&
               convert.GetType().Assembly==timer.GetType().Assembly &&
               convert.GetType().DeclaringType?.FullName=="Barotrauma.LuaConverters","unowned timer");
            var closure=FieldOf(FieldOf(convert,"v"),"m_Object");
            Resident.Check(closure.GetType().FullName=="MoonSharp.Interpreter.Closure" &&
                ReferenceEquals(FieldOf(closure,"<OwnerScript>k__BackingField"),script),"foreign closure");
        }
        return actions.Count;
    }
    static int Count(object timer)=>((IList)FieldOf(timer,"timedActions")).Count;

    static object Hooks(object setup) {
        // Only counts and the native callbacks' module/token pairs cross this boundary.
        var service=FieldOf(setup,"_eventService");
        int CountOf(object target,string k)=>((ICollection)FieldOf(target,k)).Count;
        string[] Native(string name) {
            var a=typeof(Barotrauma.GameMain).Assembly;
            var get=a.GetType("Barotrauma.PluginData",true).GetMethod("GetHooks",Static);
            var stream=(IEnumerable)get.MakeGenericMethod(a.GetType("Barotrauma."+name,true)).Invoke(null,null);
            return stream.Cast<Delegate>().Select(d=>d.Method.Module.ModuleVersionId+"/"+d.Method.MetadataToken).ToArray();
        }
        return new{pre=Native("PluginOnPreUpdateDelegate"),post=Native("PluginOnPostUpdateDelegate"),
            starts=Native("PluginRoundStartedDelegate"),ends=Native("PluginRoundEndedDelegate"),
            subscribers=CountOf(service,"_subscribers"),legacy=CountOf(service,"_luaLegacyEventsSubscribers"),
            patches=CountOf(FieldOf(service,"_luaPatcher"),"registeredPatches")};
    }

    // No strong script/closure reference can live in the round or parent frames.
    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static WeakReference OpenScript(int index,Action<string,object> emit) {
        var (root,f,controller)=Scripts();
        var state=State(controller);
        if(index>0) {
            var inactive=Services(controller);
            Resident.Check(inactive.script==null && Count(inactive.timer)==0,"old script");
            Transition(controller,"Unloaded","Running");
        }
        var current=Services(controller);
        Resident.Check(State(controller)=="Running" && current.script?.GetType().FullName==
                "MoonSharp.Interpreter.Script" && (bool)FieldOf(current.scripts,"_isRunning"),"inactive VM");
        emit("script_open",new{index,state,root,module=f.Module.ModuleVersionId,token=f.MetadataToken,
           context=Identity.Context(root.instance),source=ScriptImage,active=State(controller),
           timers=Count(current.timer),reinitialized=index>0,hooks=Hooks(controller)});
        return new WeakReference(current.script);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static void CloseScript(int index,WeakReference vm,Action<string,object> emit) {
        var (root,_,setup)=Scripts();
        var (service,script,timer)=Services(setup);
        Resident.Check(script!=null && ReferenceEquals(vm.Target,script),"script replaced");
        int before=CheckTimers(timer,script);
        emit("script_close",new {index,root,before,bound=true});
        Transition(setup,"Running","Unloaded");
        var next=Services(setup);
        Resident.Check(ReferenceEquals(timer,next.timer) && ReferenceEquals(service,next.scripts) &&
             next.script==null && !(bool)FieldOf(service,"_isRunning"),"script not disposed");
        // The native plugin resets subscriptions but its Timer.Reset only subscribes.
        // Cancel exclusively stale closures of this VM, after successful unload.
        int pending=CheckTimers(timer,script);
        if(pending>0)timer.GetType().GetMethod("Clear",Instance,null,Type.EmptyTypes,null).Invoke(timer,null);
        Resident.Check(Count(timer)==0,"timer residual");
        emit("script_unloaded",new{index,root,before,pending,owned=pending,after=Count(timer),
             state=State(setup),detached=true});
    }
}
