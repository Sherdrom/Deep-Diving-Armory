"""Adapt only the already reviewed offline readers and watchdog into the new build directory."""
from pathlib import Path
import json
import shutil
import sys
import time
from contract import *


from run import schedule


def project(t,d,table,parallel=False):
    from build import once
    s=t/'pending/source'
    shutil.copytree(d/'source',s)
    here=Path(__file__).parent
    for k in ('protocol.py','run.py','audit.py'):
        shutil.copyfile(here/k,s/k)
    def edit(name,fn):
        p=s/(name+'.py')
        a=fn(p.read_text())
        compile(a,str(p),'exec')
        p.write_text(a.rstrip()+'\n')
    def observer(a):
        start=a.index('def classify(')
        end=a.index('def resources(',start)
        a=a[:start]+'''def classify(ev,build,test):
    import protocol
    return protocol.diagnoses(ev,build,test,base_classify)


'''+a[end:]
        return once(a,"1<=present<=len(read(p/'jobs.json'))==1","1<=present<=len(read(p/'jobs.json'))<=2")
    edit('evidence',observer)
    edit('rules',lambda a:'from contract import *\nLABELS='+repr(tuple(table))+'\n'+
         a[a.index('LIMITS='):a.index('def profile')].replace("'cap': 1","'cap': 2")+'from protocol import profile\n')
    edit('control',lambda a:once(a,"name=='coldA'","name in LABELS").replace("['diagnostic134']","['diagnostic']"))
    edit('spec122',lambda a:'''from contract import *
from protocol import check
from boundary import review,LIMITS
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'

'''+a[a.index('def checkpoint('):])
    edit('reader134',lambda a:once(once(once(once(once(a,
        "ledger['round']==d['index']==0", "ledger['round']==d['index']==catalog[0]['round']"),
        "a['round']==0 and equal(w,dict(round=0","a['round']==d['index'] and equal(w,dict(round=d['index']"),
        'target<6 and','target<len(d["alive"]) and'),"d['index']==0 and equal(begin","d['index']==catalog[0]['round'] and equal(begin"),
        'inspect(d,clear,0,None)','inspect(d,clear,d["index"],None)'))
    def bounds(a):
        a=once(a,'cap=1','cap=2')
        a=once(a,"o['cap']==1","o['cap']<=LIMITS['cap']")
        return once(a,'    if complete:\n        core.tail','''        import protocol
        protocol.inspect_round(part,i,out[-1])
        if i:
            for field in ('hooks','root','module','token','source','context'):
                need(out[0]['plugin'][field]==out[i]['plugin'][field],'reloaded plugin '+field)
            need(out[i]['cohorts'][:len(out[0]['cohorts'])]==out[0]['cohorts'],'previous cohort drift')
    if complete:
        core.tail''')
    edit('boundary',bounds)
    # Prevent a failed cohort from ever crossing the in-game or parent checkpoint.
    edit('audit122',lambda a:once(a,"'collection boundary')","'collection boundary')\n        need(st['data']['inactive']==0 and not any(one(ev,'loaded')['old']),'stale entity')"))
    # Native PluginInfo names are not a version check. Also require the live plugin binary from this tree.
    edit('decode',lambda a:once(a,"need(l['level']==job['opening']",'''need(any(m['path'].endswith('/Mac/Server/LuaCsForBarotraumaPluginServer.dll') and
         m['sha']=='8fb9ee08850a52a4ab007669833a7f351f940ec84e881276f9f4cc0a6f70eabd' for m in c['mods']),'native Lua plugin')
    need(l['level']==job['opening']'''))
    edit('meter',lambda a:once(a,'len(q)==len(early)+2','len(q)==len(early)+1+sum(x["ordinal"]==i and x["site"]=="gate.send" for x in rows_)'))
    if parallel:
        for k in ('waves.py','wavecheck.py'):
            shutil.copyfile(here/k,s/k)
        def grouped(a):
            # Keep the per-child absolute deadlines, with an outer worker deadline
            # in the coordinator. setitimer is main-thread only on macOS.
            start=a.index('        def timeout(')
            end=a.index('        try:\n            self.check',start)
            a=a[:start]+"        need(now()<self.cut-20,'recovery window')\n"+a[end:]
            a=once(a,'            signal.setitimer(signal.ITIMER_REAL,0)\n','')
            a=once(a,"            self.check('private.ready')",
                   "            self.check('private.ready')\n            self.slot_wait()")
            start=a.index("        self.meter.take('sign.primary'")
            end=a.index("        lock(p/'result.json'",start)
            return a[:start]+"        result=self.sign()\n"+a[end:]
        edit('control',grouped)
        edit('supervise',lambda a:once(a,'maxRSSBytes=usage.ru_maxrss)',
             'maxRSSBytes=usage.ru_maxrss,\n                 userCPU=usage.ru_utime,systemCPU=usage.ru_stime,pageIns=usage.ru_majflt)'))
        def resources(a):
            a=a[:a.index('def resources(')]+'import wavecheck\nfrom wavecheck import resources\n\n'+a[a.index('def outcome('):]
            return once(a,"gate=rows(p/'resources.jsonl')[row['guard']-1]['data']",
                    "gate=wavecheck.gate(p,row['guard'])")
        edit('evidence',resources)
    return s


def release(t,d,mode,groups,cap,table,start):
    import control
    p=t/'pending'
    s=project(t,d,table,len(table)>1)
    from protocol import profile
    flags=read(p/'build.json')
    eng=read(d/'engine.json')
    eng['Probe.dll']=flags['entry']
    write(p/'engine.json',eng)
    core=control.check_tree(t/'tree',eng)
    need(core==read(d/'inventory.json') and len(eng)==587,'release tree')
    base=control.baseline()
    need(base==read(d/'source.json')['base'],'fingerprint')
    if mode=='bench':
        shutil.copyfile(Path(__file__).with_name('BENCHMARK.md'),p/'BENCHMARK.md')
    files=hashes(p)
    for name,v in table.items():
        folder=t/'output'/name
        for k in ('history/reference.json','source/route-v6.json','engine.json'):
            (folder/k).parent.mkdir(exist_ok=True)
            shutil.copyfile((p if k=='engine.json' else d)/k,folder/k)
        sb=profile(t,name,False)
        (folder/'transport.sb').write_text(sb)
        exe=str(t/('unit-'+name)/'game/Probe')
        z=dict(**v,name=name,engineStarts=1,base=base,exe=exe,image=sha(exe.encode()),host=flags['host'],
               entry=flags['entry'],observer=flags['observer'],engine=key(eng),inventory=core,
               sandbox=dict(transport=sha(sb.encode()),original=sha(sb.replace('$HOME',str(Path.home())).encode())))
        write(folder/'freeze.json',z)
        v['freeze']=key(z)
    request=dict(schema='local-engineering/1',mode=mode,root=str(t),table=table,groups=groups,
                 delay=4,cap=cap,training=False,updates=0,model=None,files=files,
                 helper=pin(t/'bin/observe.dylib'),tree=key(control.inventory(t/'tree')),
                 expected=hashes(t/'output'),template=pin(t.parent/'template.json'),
                 buildSeconds=time.monotonic()-start)
    write(p/'request.json',request)
    print('pinned',t,mode,key(request))
