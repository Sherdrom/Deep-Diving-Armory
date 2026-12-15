using System;
using System.Linq;
using System.Collections;
using Barotrauma;

// Observe the actual registered controller. Never synthesize a route or invoke Decide.
static partial class Probe
{
    static void CheckFollow(int id, bool assignment)
    {
        var actor=Entity.FindEntityByID((ushort)id);
        var guard=((IDictionary)Field(Guard,"guards"))[actor];
        var duty=guard.GetType().GetProperty("Duty",Flags).GetValue(guard);
        var type=duty.GetType();
        Need(type==Guard.Assembly.GetType("DDA.EnemyAI.GuardDutyController",true),"unbound duty");
        var actions=(Array)type.GetFields(Flags).Single(f=>!f.IsStatic && f.FieldType.IsArray &&
            f.FieldType.GetElementType().Name=="DutyAction").GetValue(duty);
        var entries=actions.Length;
        var follow=actions.Cast<object>().Count(x=>x.ToString()=="Follow");
        bool route=type.GetField("Route",Flags).GetValue(duty)!=null;
        bool relay=type.GetField("Relay",Flags).GetValue(duty)!=null;
        bool station=guard.GetType().GetProperty("Station",Flags).GetValue(guard)!=null;
        Need(entries==64 && follow==64 && !route && !station && !relay,"follow configuration");
        if(assignment) Emit("follow_role",new {id,entries,follow,route,station,relay});
        else {
            int count=(int)type.GetField("decisions",Flags).GetValue(duty);
            string action=count==0?null:type.GetField("selected",Flags).GetValue(duty).ToString();
            Need(count>=0 && (count==0 || action=="Follow"),"follow choice");
            Emit("follow_sample",new {id,count,action});
        }
    }
}
