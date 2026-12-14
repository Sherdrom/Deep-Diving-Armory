"""Checked changes to the 130 sources. No changes to the model, world or cleanup operations."""
def once(s,old,new):
    if s.count(old)!=1:raise ValueError('anchor '+old[:80])
    return s.replace(old,new)


def sources(name,s):
    if name=='Cleanup.cs':
        # Restrict initialized-type witnesses to actual code paths taken before end-of-round.
        s=once(s,'        Rules.EndGame();','''        // Counts(), Stage(), Pump() and Reset() have already used these types.
        foreach(var t in new Type[]{typeof(Entity),typeof(Item),typeof(WayPoint),typeof(PhysicsBody),
                typeof(GameServer),typeof(Level),typeof(SubmarineInfo),typeof(GameModePreset),
                typeof(CoroutineManager),typeof(CrossThread),typeof(Barotrauma.TaskPool),DebugType,
                hunter,bridge.Assembly.GetType("DDA.EnemyAI.GuardSenses",true)})
            Identity.Bind(t,"observed by active round");
        Identity.Bind(Engine.GetType("Barotrauma.PluginData",true),"GetHooks invoked");
        foreach(var actor in roster) {
            if(actor.CurrentHull is {} room) Identity.Bind(room.GetType(),"actor hull");
            if(actor.CharacterHealth is {} health) Identity.Bind(health.GetType(),"actor health");
        }
        Rules.EndGame();''')
        s=once(s,'        int detached=subs.Count', '''        Identity.Bind(Engine.GetType("Barotrauma.UpgradeManager",true),"upgradedSubs read");
        int detached=subs.Count''')
    if name=='Entry.cs':
        s=once(s,'            Emit("hook",', '''            if(d.Method.DeclaringType is {} owner && !owner.Assembly.IsDynamic)
                Identity.Bind(owner,"registered hook",false);
            Emit("hook",''')
        s=once(s,'        var ai=observedGuard', '''        Identity.Bind(typeof(Probe),"executing entry");
        var ai=observedGuard''')
        s=once(s,'Emit("fault",new {error=e.GetType().Name,detail=e.Message.Split(\'\\n\')[0],stack=e.StackTrace});',
               'Emit("fault",new {error=e.GetType().Name,detailHash=Digest(e.Message),stack=e.StackTrace});')
    if name=='Identity.cs':
        s=once(s,'            live=Resolve', '''            source=FileDigest(id,x.label),live=Resolve''')
        s=once(s,'    internal static object Report', '''    static string FileDigest(int id,string name) {
        var a=Resolve(id,name);
        if(a==null || a.IsDynamic || string.IsNullOrEmpty(a.Location)) return null;
        // Only hash DLLs within this private deployment. Do not persist paths.
        string path=System.IO.Path.GetFullPath(a.Location);
        if(!path.StartsWith(System.IO.Directory.GetCurrentDirectory()+"/",StringComparison.Ordinal) ||
           !path.EndsWith(".dll",StringComparison.OrdinalIgnoreCase)) return null;
        using var file=System.IO.File.OpenRead(path);
        return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(file)).ToLowerInvariant();
    }
    internal static object Report''')
    if name=='Paths.cs':
        s=once(s,'bool confirmed,string reason);','bool confirmed,string reason,string[] replay);')
        s=once(s,'        Evidence Result(string reason)=>new(c.target,r,c.edges,reason=="same-object",reason);',
            '''        var checks=new List<string>();
        Evidence Result(string reason)=>new(c.target,r,c.edges,reason=="same-object",reason,checks.ToArray());''')
        s=once(s,'return Result("changed-reference");','''return Result("changed-reference");
            checks.Add(e.boxed?"value-step":"same-reference");''')
        s=once(s,'searches.Add(batch.stats);','''searches.Add(new {stats=batch.stats,roots=g.ToArray()});''')
    if name=='Cycle.cs':
        s=once(s,'        var proof=Identity.Report(Catalog.Roots);','''        emit("retention_start",new {index,alive,subscribers});
        bool[] after;
        try {
        var proof=Identity.Report(Catalog.Roots);''')
        s=once(s,'bool[] after=old.', 'after=old.')
        s=once(s,'        // Publish the complete prefix', '''        } catch(Exception error) {
            emit("retention_failure",new {index,alive,kind=error.GetType().Name});
            throw;
        }
        // Publish the complete prefix''')
    if name=='boundary.py':
        s=once(s,"part[-4:]]==['clear_check','clear','retention','round_end']",
             "part[-5:]]==['clear_check','clear','retention_start','retention','round_end']")
        s=once(s,"guard=inspect(part[-2]['data'],part[-3]['data'],i,first)",'''need(part[-3]['data']=={k:part[-2]['data'][k] for k in ('index','alive','subscribers')},'diagnostic start')
        guard=inspect(part[-2]['data'],part[-4]['data'],i,first)''')
        s=s.replace("part[-3]['data']['mem']","part[-4]['data']['mem']").replace("part[-3]['data']['seconds']","part[-4]['data']['seconds']")
    if name=='spec122.py':
        s=once(s,'REVIEWED=frozenset()', '''REVIEWED=frozenset()  # populated only after external approval validation''')
        s=once(s,'def check(p,test):','def check(p,test,prelaunch=False):')
        s=once(s,"    meta=read(p/'manifest.json')\n    selected,", "    meta=read(p/('freeze.json' if prelaunch else 'manifest.json'))\n    selected,")
        s=once(s,'def checkpoint(p,prior,complete,live):','def checkpoint(p,prior,complete,live,observe):')
        s=once(s,'    need(records[:len(prior)]','    observe(records,ev)\n    need(records[:len(prior)]')
        s=s[:s.index('def historical(')]
    if name=='meter.py':
        s=once(s,'from spec127 import *','from contract import *\nfrom rules import LIMITS')
        s=once(s,'number=None,inject=None,','number=None,')
        s=s[:s.index('            if inject:')]+s[s.index('            self.seq+=1'):]
    if name=='supervise.py':
        # Always perform complete prefix validation again before the final live sample and release.
        s=once(s,"            offer=fields('exit.ready')","            control.complete(cwd,w,sample)\n            offer=fields('exit.ready')")
        s=once(s,'            control.fail(message)','''            try:control.fail(message)
            except OSError:w['storageFault']=True''')
        s=once(s,"        record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))",
            """        try:record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))
        except OSError as exc:fault('wait-storage',exc)""")
    return s.rstrip()+'\n'
