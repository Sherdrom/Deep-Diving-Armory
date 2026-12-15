"""Only projects into the private five-game source tree. No launch or approval functions."""
import hashlib
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    return {'map_setup/'+f: sha((HERE/f).read_bytes()) for f in
            ('project_setup.py', 'SetupProbe.cs', 'setup_audit.py')}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def target(folder, phase, name, extra):
    folder = Path(folder)
    require(type(phase) is int and phase in (0, 1), 'setup phase')
    p = folder/name
    q = folder/extra
    # Independent reconstruction uses the macOS user temporary directory.
    users = Path('/private/var/folders')
    private = folder.is_relative_to(Path('/private/tmp')) or (
        folder.is_relative_to(users) and folder.relative_to(users).parts[2:3] == ('T',))
    require(folder.is_absolute() and folder.resolve() == folder and
            private and folder.stat().st_uid == os.getuid() and not folder.is_relative_to(HERE) and
            p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 and
            not q.exists() and not q.is_symlink(), 'private fresh projection')
    return p, q


def scope(text, begin, end, pin):
    require(text.count(begin) == 1, 'setup anchor '+begin)
    lo = text.index(begin)
    part = text[lo:text.index(end,lo) if end else None]
    require(sha(part.encode()) == pin, 'changed setup scope '+begin)
    return part


def once(text, before, after):
    require(text.count(before) == 1, 'setup replacement '+before)
    return text.replace(before,after)


def publish(p, q, modified):
    with q.open('xb') as out:
        out.write((HERE/q.name).read_bytes())
    p.write_text(modified)
    return {f.name:sha(f.read_bytes()) for f in (p,q)}


def native(src, phase=0):
    """Call after Projection.native and before source registration and compilation."""
    p, q = target(src, phase, 'Entry.cs', 'SetupProbe.cs')
    require('internal const int Cap=5;' in (p.parent/'Trust.cs').read_text(), 'five games only')
    text = p.read_text()
    scope(text,'    static void Pump(', '    static string[] Command(',
          '38d74895eeb3a2fe309d54e8772224189c8724838d29f43df6cc725016feff2f')
    scope(text,'    static int[] Stage','    static readonly HashSet',
          'ef215f0b8173759c04d95051a1d07c52ab1deef96def2c0db5a23bf7b1584618')
    scope((p.parent/'Cleanup.cs').read_text(),'    static void Boundary',None,
          '04195e4fb47599fab1976dc5f6400fa27671cca99428873503b6296ac238a2e5')
    before = scope(text,'    static void Reset(JsonElement job)', '    static int[] Stage(',
                   '6d3ed3227d9e6ca9e899d009eb1e7be7a908910ab7910c94c9de9cefb23168e9')
    anchor = '        Need(Rules.TryStartGame()==GameServer.TryStartGameResult.Success,"round not accepted");'
    vessel = '        lobby.SelectedSub=new SubmarineInfo(Path.GetFullPath(sub));'
    body = once(before,vessel,'        double vesselStart=NativeClock.Now();\n'+vessel+
                '\n        double vesselEnd=NativeClock.Now();')
    body = once(body, anchor, f'''        var probe=new SetupProbe(game,job.GetProperty("seed").GetInt32(),
            Trust.Cap,Old.Count,Cohorts.Count,{phase});
        int pumps=0;
'''+anchor)
    body = once(body,' Pump(false); }',' Pump(false); pumps++; }')
    body = once(body,'GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();',
                '''var mapSetup=probe.Finish(pumps,Timing.TotalTime,!Old.Any(w=>w.IsAlive),vesselStart,vesselEnd);''')
    body = once(body,'Emit("loaded",new {old=', 'Emit("loaded",new {mapSetup,old=')
    text = once(text,before,body)
    start = '    static int[] Stage(JsonElement job)\n    {'
    text = once(text,start,start+'\n        double placementStart=NativeClock.Now();')
    text = once(text,'Emit("stage",new {ids,profile,','Emit("stage",new {placementStart,ids,profile,')
    return publish(p,q,text)


def reader(source, phase=0):
    """After delta.install, before the final source inventory. Applies to live and cold readers."""
    p, q = target(source, phase, 'protocol.py', 'setup_audit.py')
    text = p.read_text()
    scope(text,'def inspect_round(', 'def diagnoses(',
          '32090a1d3e9c507969810319114cb21501db7ec0567bc12de63b59e554cd4fbf')
    anchor = "    loaded,=[e for e in ev if e['kind']=='loaded']"
    modified = once(text,anchor,anchor+f'''
    from setup_audit import check as check_map_setup
    check_map_setup(ev,idx,{phase})''')
    compile(modified,str(p),'exec')
    compile((HERE/q.name).read_text(),str(q),'exec')
    return publish(p,q,modified)
