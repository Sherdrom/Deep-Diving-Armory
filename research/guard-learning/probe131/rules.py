"""Shared canonical manifests. Permit descriptors carry no authority."""
from contract import *
LABELS=('coldA','coldB','warm')
PROP='04e1e1bed939f10483e5f52ef4a1203057d2c2314d8c1d66e135c281cd7df3d7'
DEPLOY='e3d7c5e0be57eb7f8e0d2dac1ac0c766d831706c6f543195272d165ad732f7de'
PREV='94d5713438213147cffda7eaad4f69cb4b05d0e769e7d4b39967e27afc44b4eb'
PRESS='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
LIMITS=dict(disk=12*2**30,pressure=PRESS,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
    total=900,process=600,watch=565,load=177,gate=24,grace=5,heap=512*2**20,growth=64*2**20,cap=2)


def descriptors(d):
    need(pin(d/'proposed.json')==PROP and pin(d/'deployment.json')==DEPLOY and pin(d/'source/macos_pressure.py')==PRESS,'original pins')
    proposed=read(d/'proposed.json')
    deployment=read(d/'deployment.json')
    need(not proposed['approved'] and not deployment['authorized'] and not deployment['engineStarts'],'no previous approval')
    out={}
    for i,k in enumerate(LABELS):
        o=proposed['processes'][i]
        a=deployment['processes'][i]
        j=a['deploy']
        need(a['label']==k and key(o)==a['plan'] and key(j)==a['jobs'] and len(j)==(1,1,2)[i],'assignment')
        r=dict(schema='pending-residency/131',activation='external-only',batch=1,ordinal=i,label=k,proposal=PROP,
            deployment=DEPLOY,source=PREV,plan=key(o),jobs=key(j),jobDigests=list(map(key,o['jobs'])),
            model=None,state=None,training=False,authorized=False,updates=0,engineStarts=1,maxGames=len(j),
            retries=0,limits=LIMITS,baseline=WEIGHTS)
        out[k]=dict(plan=o,jobs=j,permit=r)
    return out


def trust(items):
    text=['static class Trust {','    internal const string Baseline="'+WEIGHTS+'";',
        '    internal static readonly string Plan,Permit,Jobs;',
        '    internal static readonly string[] Job,Deployed;',
        '    static Trust() { switch(System.Environment.GetEnvironmentVariable("GAME")) {']
    for k in LABELS:
        m=items[k]
        text.append('    case "'+m['jobs'][0]['episode']+'":')
        for x in ('plan','permit','jobs'):text.append('        '+x.title()+'="'+key(m[x])+'";')
        for field,rows in [('Job',m['plan']['jobs']),('Deployed',m['jobs'])]:
            text.append('        '+field+'=['+','.join('"'+key(v)+'"' for v in rows)+'];')
        text.append('        break;')
    text+=['    default:throw new System.InvalidOperationException("unregistered job");','    }}','}']
    return '\n'.join(text)+'\n'


def profile(t,name,dry):
    exe='Flow' if dry else 'Probe'
    w=t/('unit-'+name)
    deny=' '.join('(subpath "'+str(t/k)+'")' for k in ('pending','tree','compile','evidence','bin','bcl','122','127','130','output','exercise','test-source','results'))
    return f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{w}/game/{exe}"))
(deny file-write*)
(allow file-write* (subpath "{w}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "$HOME/Library/Application Support/Steam/steamapps/common/Barotrauma/Barotrauma.app/Contents/MacOS") (subpath "$HOME/Library/Application Support/Daedalic Entertainment GmbH/Barotrauma"))
(deny file-read* (subpath "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives") {deny})
(deny file-read* (literal "{t.parent}/dda-review131.{t.name.split('.')[-1]}.json"))
'''
