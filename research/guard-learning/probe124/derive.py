"""Small, anchored transformations of the reviewed R122 reader, monitor, and single-round path."""
from spec124 import *

def once(s,a,b):
    need(s.count(a)==1,'source anchor '+a[:80])
    return s.replace(a,b)

def section(s,a,b,repl=''):
    return once(s,s[s.index(a):s.index(b,s.index(a))],repl)

def managed(src,put):
    r=src('Resident.cs')
    r=once(r,'    internal static JsonDocument Load() {','''    [System.Runtime.InteropServices.DllImport("/usr/lib/libSystem.B.dylib")]
    static extern ulong clock_gettime_nsec_np(int id);
    internal static double Stamp()=>clock_gettime_nsec_np(6)/1e9;
    internal static int Ordinal {get;private set;}
    internal static JsonDocument Load() {
        Ordinal=Array.IndexOf(Trust.Games,Environment.GetEnvironmentVariable("GAME"));
        Check(Ordinal>=0,"unauthorized job");''')
    r=once(r,'("jobs",Trust.Jobs)','("jobs",Trust.Single[Ordinal])')
    r=once(r,'GetArrayLength()==2','GetArrayLength()==1')
    r=once(r,'==Trust.Deployed[index]','==Trust.Deployed[Ordinal] && index==0')
    r=once(r,'index,job=Trust.Job[index],deployment=Trust.Deployed[index]','index,ordinal=Ordinal,job=Trust.Job[Ordinal],deployment=Trust.Deployed[Ordinal]')
    put('Resident.cs',r)
    def clocks(s):
        return once(s,'pid=Environment.ProcessId,wall=','pid=Environment.ProcessId,stamp=Resident.Stamp(),wall=')
    put('Entry.cs',clocks(src('Entry.cs')))
    c=section(src('Cleanup.cs'),'    // Diagnostic only.', '    static void Boundary(')
    put('Cleanup.cs',section(c,'        for(int i=0;i<2;i++)','        Boundary("final");','''        Round(doc.RootElement[0],0);
        Boundary("clear");
        Resident.Pause(0,game,decisions,Emit);
'''))
    f=clocks(src('Flow.cs'))
    f=once(f,'        Qualify();\n        life=new Life','        System.Threading.Thread.Sleep(650);\n        Qualify();\n        life=new Life')
    f=once(f,'        Emit("boot",new {entry=', '''        string other=Environment.GetEnvironmentVariable("FOREIGN");
        bool deniedRead=false,deniedWrite=false;
        try {File.ReadAllText(other);} catch(UnauthorizedAccessException){deniedRead=true;}
        try {File.AppendAllText(other,"no");} catch(UnauthorizedAccessException){deniedWrite=true;}
        Check(deniedRead && deniedWrite,"cross-tree access");
        Emit("boot",new {deniedRead,deniedWrite,entry=''')
    put('Flow.cs',section(f,'        int requests=0;', '        Boundary("final");','''        int requests=Round(0,doc.RootElement[0]);
        Boundary("clear");
        Pause(0,game,requests,Emit);
'''))

def supervision(src,put):
    c=once(src('observe115.c'),'    return 0;\n}', '''    struct proc_taskinfo task;
    errno=0;
    if (proc_pidinfo(pid,PROC_PIDTASKINFO,0,&task,sizeof task)!=sizeof task) { v[8]=errno; return -70; }
    v[12]=task.pti_resident_size;
    return 0;
}''')
    put('observer.c',c)
    m=src('monitor115.py').replace('ctypes.c_int64*12','ctypes.c_int64*13').replace('expectedBytes=x[11]','expectedBytes=x[11],rss=x[12]')
    m=once(m,'*,test=None','*,control,test=None')
    m=once(m,'(v.TEST,True) if test else (v.KEY,False)','control.game,bool(test)')
    m=once(m,'if not w[\'fault\']:w[\'fault\']=message',"""if not w['fault']:
            w['fault']=message
            control.fail(message)""")
    m=once(m,'        s=inspect(child.pid)','        s=control.inspect(inspect,child.pid)')
    m=once(m,"        record('sample',s)","        control.measure(s)\n        record('sample',s)")
    m=once(m,"        s['kind']='live'","        control.account(s)\n        s['kind']='live'")
    m=once(m,'    with (cwd.parent','    control.check()\n    with (cwd.parent')
    m=once(m,'        child=subprocess.Popen','        control.launch()\n        child=subprocess.Popen')
    m=once(m,"        record('spawn',","        control.spawned(child.pid)\n        record('spawn',")
    m=once(m,"            require(now()<hard,'outer cutoff')","            control.check()\n            require(now()<hard,'outer cutoff')")
    m=once(m,'            v.checkpoint(','            control.checkpoint(')
    m=once(m,'            release=now()','            control.check()\n            release=now()')
    put('supervise.py',m)
    put('verify115.py',once(src('verify115.py'),'from audit122','from unit124'))

def reader(src,put):
    put('decode.py',once(src('decode.py'),'from spec122','from spec124').replace('resident-diagnostic/122','process-diagnostic/124'))
    s=section(src('audit122.py'),'def historical(t):','def tail(', 'import judge107\nfrom inspect124 import frozen\n\n')
    s=once(s,'from spec122 import','from spec124 import')
    s=once(s,"kinds.count('clear')==2","kinds.count('clear')==1")
    s=once(s,"+([] if test else ['scan'])+['round_end']","+['round_end']")
    s=once(s,"j,job=plan['jobs'][index],jobs[index]","ordinal=z['ordinal']\n    j,job=plan['jobs'][ordinal],jobs[ordinal]")
    s=once(s,"dict(index=index,episode=episode,job=","dict(index=index,ordinal=ordinal,episode=episode,job=")
    s=section(s,"        rec['scan']=one(ev,'scan')","        measured=")
    s=once(s,"    rec.update(cleared=clear","""    rec['interval']={k:next(e['stamp'] for e in ev if e['kind']==k)
                     for k in ('binding','stage','life_endpoint','clear','round_end')}
    rec.update(cleared=clear""")
    s=once(s,'        job=jobs[i]',"        job=jobs[z['ordinal']]")
    s=once(s,"label='between' if i==0 else 'final'","label='final'")
    s=once(s,"count==2 and kinds[start:]==['done'] and ev[-1]['game']==jobs[1]", "count==1 and kinds[start:]==['done'] and ev[-1]['game']==jobs[z['ordinal']]")
    s=once(s,'def evidence(p,test):','def evidence(p,test,ix):')
    s=once(s,"    z=frozen(p,test)","    batch=frozen(p,test)\n    z=batch['slots'][ix]")
    s=once(s,"    d=f/'batch'","    d=f/KEYS[ix]")
    s=once(s,"i['freeze']==key(z)","i['freeze']==key(batch)")
    s=once(s,"i['job']==plan['jobs'][0] and i['deployment']==key(jobs)","i['job']==plan['jobs'][ix] and i['deployment']==key([jobs[ix]])")
    s=once(s,"read(f/'spent.json')==dict(freeze=key(z),plan=key(plan),permit=key(r),deployment=key(jobs))",
           "read(f/'spent.json')==consumption(batch) and read(d/'spent.json')==individual(batch,ix)")
    s=once(s,'tapes(p,d,test,w,z,2,True)','tapes(p,d,test,w,z,1,True)')
    s=once(s,"len(acknowledgments)==2","len(acknowledgments)==1")
    s=section(s,"    if not test:\n        need(one(ev,'between_check')","        plan=key(plan),permit=key(r),freeze=key(z)",'''    need(all(a['stamp']<=b['stamp'] for a,b in zip(ev,ev[1:])) and
         float(w['ready'][1])<=ev[0]['stamp']<ev[-1]['stamp']<h['offered'] and
         record['interval']['stage']<=w['stageSend'] and record['interval']['round_end']<=item['begin'] and
         w['staged']<177 and item['sent']-item['begin']<24 and all(s['kind']=='live' for s in w['samples']),'physical clock')
    if not test:
        times=[x['data']['global'] for x in ev if x['kind'] in ('load','stage','life_sample','isolated','clear_check','final_check')]
        need(all(a<=b for a,b in zip(times,times[1:])),'time')
    else:need(one(ev,'boot')['deniedRead'] and one(ev,'boot')['deniedWrite'],'foreign denied')
    return dict(schema='process-receipt/124',status='FIXTURE' if test else 'PASS',ordinal=z['ordinal'],
        process=True,activeTablesEmpty=True,reuseApproved=False,boot=1,starts=0 if test else 1,
        interval=record['interval'],nError=record['error']['N'],batch=key(batch),
''')
    s=once(s,"between=one(ev,'between'),final=one(ev,'final'),intervalEndToBinding=gap,","final=one(ev,'final'),")
    s=s.replace("    eligible=True\n","").replace("        eligible &= not retained\n","")
    s=once(s,"executable=True,isolated=True,collected=None if test else not retained,","executable=True,clearedTables=True,retained=retained,")
    put('unit124.py',s[:s.index("if __name__=='__main__':")])
