// Offline metadata only. Never load the game, execute a constructor or inspect field values.
using System;
using System.Linq;
using System.IO;
using Mono.Cecil;

static class Inventory
{
    static void Main(string[] files) {
        foreach(var file in files) {
            using var m=ModuleDefinition.ReadModule(file);
            var asm=m.Assembly.Name.Name;
            foreach(var t in m.GetTypes()) {
                if(asm=="System.Private.CoreLib") {
                    if(t.Name is "RuntimeTypeHandle" or "RuntimeHelpers" or "RuntimeType" or "RuntimeFieldInfo" or "GC")
                        foreach(var a in t.Methods.Where(v=>v.Name.Contains("Init")||v.Name.Contains("Static")))
                            Console.Error.WriteLine(t.Name+"."+a.Name);
                    continue;
                }
                if(t.HasGenericParameters || t.Name=="<Module>") continue;
                var init=t.Methods.SingleOrDefault(x=>x.IsConstructor && x.IsStatic);
                foreach(var f in t.Fields) {
                    var ft=f.FieldType;
                    if(!f.IsStatic || f.IsLiteral || ft.IsPrimitive || ft.IsPointer ||
                        ft.FullName=="System.String" || ft.IsByReference || ft.IsFunctionPointer) continue;
                    bool tls=f.CustomAttributes.Any(a=>a.AttributeType.Name=="ThreadStaticAttribute");
                    var flags=tls?"tls":init==null?"plain":t.IsBeforeFieldInit?"before":"explicit";
                    string shape=ft.FullName;
                    Console.WriteLine(string.Join("\t",asm,t.FullName.Replace('/','+'),f.Name,shape,flags));
                }
                foreach(var method in t.Methods.Where(a=>a.HasBody)) {
                    foreach(var i in method.Body.Instructions) {
                        if((i.OpCode.Name is "ldsfld" or "stsfld" or "ldsflda") && i.Operand is FieldReference r && (r.Name is "_impactRagdoll" or "_eventService" or "cachedDelegates" or "LoadedPluginData" or "Pending" or "allRagdolls" or "MessageHandler" or "Services" or "DelayList" or "flashlights" or "WallList" or "_ownData" or "HookService" or "list" or "doorList" or "mods" or "SonarList" or "_drawInLightMap" or "ActivePlantLightSources")) {
                            string prev=i.Previous?.OpCode.Name??"-";
                            string next=(i.Next?.Operand as MethodReference)?.Name??i.Next?.OpCode.Name??"-";
                            Console.Error.WriteLine($"{t.FullName}.{method.Name} {prev} {i.OpCode} {r.DeclaringType.FullName}.{r.Name} {next}");
                        }
                    }
                }
            }
        }
    }
}
