"""Run pinned long_wave tests against each actual projection, with no working game host."""
import inspect
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import wave as app
from projection import NORMAL, OLD, TIERS, derive, edits, key, need, old, sha
from controller import read, save

need(sha(OLD/'test_wave.py')=='7caac931842ef58c1ad48bcb9006fd70764db68554d25af16dbe683dd7e0c536' and
     sha(OLD/'Fixture.cs')=='aa0223a253b59138b7eb61843ef23b98bd0dac48fb098c0a7b09fa8f471e1091',
     'fixture base')
with patch.dict(sys.modules,{'wave':old}):
    import test_wave as orig


def installation(w,case,d,out):
    # Exercise the unmodified install function on an inert fake manifest. Never clone a game.
    trial=w/'manifest-fixture'
    for k in ('pending','tree','baseline'):
        (trial/k).mkdir(parents=True)
    dummy={str(i):'f'*64 for i in range(4389)}
    dummy.update({'Probe':TIERS[5][2],'Probe.dll':NORMAL})
    save(trial/'baseline/inventory.json',dict(files=4391,digest=key(dummy)))
    shutil.copyfile(d/'engine.json',trial/'baseline/engine.json')
    dummy['Probe.dll']='a'*64
    save(trial/'pending/build.json',dict(host=TIERS[5][2],entry=dummy['Probe.dll']))
    control=SimpleNamespace(inventory=lambda g:dict(dummy))
    def reuse(_,folder):
        folder.mkdir()
        for f in (out,out.with_name('host115.c')):
            shutil.copyfile(f,folder/f.name)
        return folder/'Probe'
    with patch.object(case.proj,'compile_host',reuse):
        app.Projection.install(case.proj,trial,trial/'baseline',control)
    proof=read(trial/'pending/host.json')
    need(sha(trial/'tree/Probe')==proof['host']==case.proj.host and
         proof['deployed']==dict(files=4391,digest=key(dict(dummy,Probe=case.proj.host,**{'Probe.dll':NORMAL}))),
         'deployed inventory')


def fixture(w,case):
    # The real host is only compiled in a separate folder. No native tree, engine or authority.
    def stamp(t,d,c):
        p=t/'pending'
        out=case.proj.compile_host(d,w/'compiler-only')
        need(sha(out)==case.proj.host,'host build')
        installation(w,case,d,out)
        need(not (t/'tree/Probe').exists(),'fixture entry')
        inv=read(d/'inventory.json')
        save(p/'host.json',dict(old=TIERS[5][2],host=sha(out),original=inv,
             deployed=inv,source=sha(out.with_name('host115.c'))))
        save(p/'build.json',dict(read(p/'build.json'),host=sha(out)),replace=True)
    case.verify=SimpleNamespace(checked=app.checked)
    assemble=derive(orig.fixture,[('lw000000000001','en000000000001')],app=case)
    with patch.object(case.proj,'install',stamp):
        return assemble(w)


def compile_project(w,t,n):
    # Exercise the actual Pause function and the same stream hashing as the production source.
    src=(t/'pending/projected/Resident.cs').read_text()
    load=src[src.index('    internal static JsonDocument Load()'):src.index('    internal Resident(')]
    pause=src[src.index('    internal static void Pause('):src.rindex('}')]
    need('File.ReadAllBytes' not in pause and 'SHA256.HashData(file)' in pause,'digest path')
    program=edits((OLD/'Fixture.cs').read_text(),
        ('using System;', 'using System;\nusing System.Diagnostics;\nusing System.Threading;\nusing System.Security.Cryptography;'),
        ('    static void Main() {',load+pause+'''
    static void Main() {
        IdentityCases.Run();
        using var jobs=Load();
        Check(jobs.RootElement.GetArrayLength()==Trust.Cap && Trust.Deployed.Length==Trust.Cap,"cap");'''),
        ('i<4;i++','i<Trust.Cap;i++'),
        ('            var policy=new HotPolicy(game,i);','''            var job=jobs.RootElement[i];
            Check(job.GetProperty("episode").GetString()==game &&
                Hash(Encoding.UTF8.GetBytes(job.GetRawText()+"\\n"))==Trust.Deployed[i],"job binding");
            var policy=new HotPolicy(game,i);'''),
        ('            reply.GetAwaiter().GetResult();','''            reply.GetAwaiter().GetResult();
            File.AppendAllText("capture/runtime.jsonl",new string('x',105001+i)+"\\n");
            var accept=Task.Run(()=>{
                string key=$"gate{i}";
                while(!File.Exists(key+".ready")) Thread.Sleep(2);
                byte[] bytes=File.ReadAllBytes(key+".ready");
                using var offer=JsonDocument.Parse(bytes);
                Check(offer.RootElement.GetProperty("index").GetInt32()==i,"index");
                foreach(var stream in new[]{"events","runtime"})
                    Check(offer.RootElement.GetProperty(stream).GetString()==
                        Hash(File.ReadAllBytes($"capture/{stream}.jsonl")),"prefix");
                File.WriteAllText("answer",Hash(bytes));
                File.Move("answer",key+".ack");
            });
            Pause(i,game,0,(kind,data)=>File.AppendAllText("capture/events.jsonl",
                JsonSerializer.Serialize(new {kind,data})+"\\n"));
            accept.GetAwaiter().GetResult();
            if (i+1==Trust.Cap) {
                var copy=JsonSerializer.Deserialize<System.Collections.Generic.Dictionary<string,object>>(
                    doc.RootElement.GetRawText());
                copy["index"]=Trust.Cap;
                File.WriteAllBytes($"packet{Trust.Cap}.json",JsonSerializer.SerializeToUtf8Bytes(copy));
                try {new HotPolicy(game,Trust.Cap); throw new Exception("excess packet");}
                catch(Exception ex) when (ex.Message=="wrong weight assignment") {}
            }'''))
    trust=(t/'pending/projected/Trust.cs').read_text()
    need(f'int Cap={n};' in trust,'compiled cap')
    program+='\n'+trust
    compile_only=derive(orig.build,[("shutil.copyfile(HERE/'Fixture.cs',bcl/'Fixture.cs')",
                                     """(bcl/'Fixture.cs').write_text(program)
    shutil.copyfile(src/'Life.cs',bcl/'Life.cs')
    shutil.copyfile(cases,bcl/'IdentityCases.cs')""")], program=program, cases=HERE/'IdentityCases.cs')
    return compile_only(w,t)


def adapt(fn,n,*edits_,**bindings):
    # Count every anchor rather than rewriting arbitrary integer tokens.
    pattern='range(4)'
    count=inspect.getsource(fn).count(pattern)
    text=inspect.getsource(fn)
    if count:
        text=edits(text,(pattern,f'range({n})',count))
    text=edits(text,*edits_)
    scope=dict(fn.__globals__,**bindings)
    exec(compile(text,'pinned-'+fn.__name__,'exec'),scope)
    return scope[fn.__name__]


def transport(folder):
    # A character or a disallowed marker may straddle the two chunks.
    f=folder/'transport.jsonl'
    prefix=b'x'*((1<<20)-1)
    zpath=folder/'transport.zip'
    f.write_bytes(prefix+'场\n'.encode())
    with app.ZipFile(zpath,'x',app.ZIP_DEFLATED) as z:
        need(app.archive_member(z,f,f.name)==sha(f),'stream digest')
    with app.ZipFile(zpath) as z:
        need(z.read('evidence/run/'+f.name)==f.read_bytes(),'stream bytes')
    for marker in (b'/Users/',b'PRIVATE KEY-----',b'\0'):
        f.write_bytes(prefix+marker)
        with orig.rejected('unsafe evidence'), app.ZipFile(zpath,'w',app.ZIP_DEFLATED) as z:
            app.archive_member(z,f,f.name)


def exercise(t,pin,dot,env,n):
    p=TIERS[n][0]
    fault=adapt(orig.fault_cases,n,('Wave(keys,4)',f'Wave(keys,{n})'),('w.collect())==8',f'w.collect())=={2*n}'))
    barriers=adapt(orig.barriers,n,('call_count==8',f'call_count=={2*n}',2),
                   ('for i in (1,2,3)',f'for i in range(1,{n})'))
    clocks=adapt(orig.clocks,n,('reapedAt=100',f'reapedAt={20*n+20}'),('dict(at=101)',f'dict(at={20*n+21})'),
                 ('    r=measure.timeline(p,events,ds)',
                  '    events=list(enumerate(events,1))\n    r=measure.timeline(p,events,ds)'),
                 ('if i==3:',f'if i=={n-1}:'),("r['total']==93",f"r['total']=={20*n+13}"),
                 ("len(r['games'])==4",f"len(r['games'])=={n}"),('ds[3]])','*ds[3:]])'))
    offline=adapt(orig.offline,n,("HERE/'verify.py'","t/'pending/source/verify.py'"),("['cap']==4",f"['cap']=={n}"),
                  ("    script=relocated.parent/'verify.py'", """    for k in 'ab':
        f=relocated/'output'/k/'freeze.json'
        f.parent.mkdir(parents=True)
        shutil.copyfile(t/'output'/k/'freeze.json',f)
    script=relocated.parent/'verify.py'"""),
                  app=SimpleNamespace(verify=SimpleNamespace(checked=app.checked),PYTHON=old.PYTHON))
    load=adapt(orig.load,n,("LIMITS['cap']==4",f"LIMITS['cap']=={n}"),
               ("    review_long.check_cold_join(t)", """    review_long.check_cold_join(t)
    import cold,itertools
    for host in hosts: save(host.p/'manifest.json',dict(pid=host.pid))
    def join_at(i):
        return {h.name:itertools.islice(cold.joins(h.p,[]),i,None) for h in hosts}"""),
               ('review_long.check_clear_join(t,i)','review_long.check_clear_join(t,i,join_at(i))',2),
               ("    (directory/'capture').mkdir()", """    (directory/'capture').mkdir()
    for file in ('permit.json','jobs.json','plan.json'):
        shutil.copyfile(a.p/file,directory/file)
    env=dict(env,GAME=a.jobs[0]['episode'])"""),
               ("LIMITS['process']==600",f"LIMITS['process']=={p}"),
               ("[['a','b']]*4",f"[['a','b']]*{n}"),('(i+1)%4',f'(i+1)%{n}'),
               ('len(samples)==4',f'len(samples)=={n}'),('four paired',f'{n} paired'),('four BCL',f'{n} BCL'),
               fault_cases=fault,barriers=barriers,clocks=clocks,offline=offline)
    load(t,pin,(t.parent/'pure',dot,env))
    import evidence, verify115, lease, wavecheck, protocol, hot
    require=orig.rejected
    folder=t/'timing-fixture'
    ordered=evidence.release_order(folder)
    need([read(x)['begin'] for x in ordered]==[28+20*i for i in range(n)],'numeric sequence')
    for k in ('release01.json','release-1.json',f'release{n}.json'):
        ordered[1].rename(folder/k)
        with require('release sequence'):evidence.release_order(folder)
        (folder/k).rename(ordered[1])
    v=read(t/'pending/request.json')
    plan=lease.validate(t,v,pin)
    limits=plan['limits']
    need(plan['domain']=='endurance/1/'+t.name and 2**52+2**51 <= plan['cursor'] < 2**53
         and plan['approved'] is plan['training'] is plan['holdout'] is False,'experiment domain')
    for replacement in (dict(cap=4),dict(cap=10 if n==20 else 20),dict(privateUpdates=n-1),
                        dict(officialUpdates=1),dict(schema='long-wave/1')):
        bad=dict(v,**replacement)
        with require('study scope'):lease.validate(t,bad,lease.key(bad))
    # No test creates an approval, even in a temporary folder.
    with require('external grant'):lease.check_grant(dict(schema='long-wave-approval/1',expires=1),v,pin,'0'*64)
    with require('study identity'):lease.study('lw000000000001',plan['code'])
    with require('not complete'):app.pack(t,pin,'0'*64,t/'fail.zip')
    need(v['cap']==len(ordered)==n and plan['games']==2*n and
         limits['process']==p and limits['total']==TIERS[n][1] and limits['watch']==p-35 and
         limits['combinedSamples']==2*limits['perPidSamples'] and
         limits['perPidSamples']>p/.15+3*n and v['officialUpdates']==0,'caps')
    need(wavecheck.LIMITS['total']==TIERS[n][1] and wavecheck.LIMITS['watch']==p-35 and
         wavecheck.LIMITS['one']==1610612736 and wavecheck.LIMITS['rss']==2684354560 and
         wavecheck.LIMITS['heap']==536870912 and wavecheck.LIMITS['disk']==12884901888 and
         wavecheck.LIMITS['physical']==12884901888,'hard limits')
    o=dict(started=2,began=1,cold=179,staged=2,ready=[10,3,179,p-46],hard=p-46,
           pid=10,waitPid=10,exit=0,owner=7,birth=5,fault='',gone=True,after=dict(code=1),
           elapsed=p-50,limit=p-36,reapedAt=p-48,maxRSSBytes=123)
    sample=dict(pid=10,parent=7,birth=5,ip=0,children=0,kind='live',code=0,state=2,exe='test',fds=1)
    o['samples']=[dict(sample,at=2+i*.15) for i in range(1,int((p-51)/.15))]
    verify115.watch(o,'test')
    with require('deadlines'):verify115.watch(dict(o,samples=[sample]*(limits['perPidSamples']+1)),'test')
    with require('deadlines'):verify115.watch(dict(o,hard=p+1,ready=[10,3,179,p+1]),'test')
    with require('deadlines'):verify115.watch(dict(o,staged=177),'test')
    with require('deadlines'):verify115.watch(dict(o,limit=p-37),'test')
    for k in ('a','b'):
        jobs=read(t/'output'/k/'jobs.json')
        need([j['episode'] for j in jobs]==v['table'][k]['keys'] and
             all(j['seed']==27255 for j in jobs),'job keys')
        path=t/'output'/k
        sb=protocol.profile(t,k,False)
        need('(deny network*)' in sb and '(deny process-fork)' in sb and
             str(lease.REGISTRY) in sb and '/private/tmp/dda-long-wave-approvals' in sb,'sandbox')
        for i,j in enumerate(read(path/'plan.json')['jobs']):
            packet=hot.snapshot(path,j)
            need(packet['index']==i and packet['slot']=='ab'.index(k) and
                 packet['state']==v['fork'] and packet['domain']==plan['domain'],'wrong pairing')
        missing=path/'freeze.json'
        raw=missing.read_bytes()
        missing.unlink()
        with require('missing or linked freeze'):lease.validate(t,v,pin)
        missing.write_bytes(raw)
    transport(folder)
    print('PASS deadlines, samples, host, ordered releases, cap',n,flush=True)


def single(n):
    case=app.Case(n)
    # The inoperative test tree must satisfy the same direct /private/tmp root check.
    w=Path('/private/tmp')/('dda-resident.'+secrets.token_hex(4))
    w.mkdir(mode=0o700)
    try:
        t,pin=fixture(w,case)
        _,dot,env=compile_project(w,t,n)
        print('PASS static projected entry',sha(w/'NeverRun.dll'),flush=True)
        subprocess.run([*old.PYTHON,Path(__file__).resolve(),'exercise',t,pin,dot,json.dumps(env),str(n)],
                       check=True,timeout=75)
    finally:
        shutil.rmtree(w)


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:2]==['exercise']:
        exercise(Path(sys.argv[2]),sys.argv[3],Path(sys.argv[4]),json.loads(sys.argv[5]),int(sys.argv[6]))
    elif len(sys.argv)==2:
        single(int(sys.argv[1]))
    else:
        for bad in (True,0,4,8,19,21,40,20.0):
            with orig.rejected('allowed capacity'):app.Case(bad)
        for tier in (20,10,5):
            subprocess.run([*old.PYTHON,Path(__file__).resolve(),str(tier)],check=True,timeout=210)
        print('PASS offline only',app.key(app.SOURCE))
