"""Deployment identity and the check-only interface. Never import a launcher here."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from zipfile import ZipFile

BASE=Path(__file__).resolve().parent.parent
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
OLD='probe131-stop-20261215-5sfTKl9N.zip'
PACKAGE='probe134-offline-20261215-aFx8tonJ.zip'
ZIP='07c1cc6a10fbb42a9f48e7f0793f484bdc0dcb51b041813ed8ad2e3a761892c3'
REQUEST='fe8eee9c350de13739131bddf842d986d3a012487b6e10ce1576d12b2f631388'
RECEIPT='6f2be28c9b4692f38915e9d21bdb83845af6a1f520bfa6e6cbf97fbc4cc5b38b'
PRIOR='df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106'
ISSUER='mcp:launch:65d424ad9f6fd82bf24d00c87d19c1c8ec658b2a2ea3f3dd0e953be842aa655c'
EPISODE='p134-27255-01-N'
LABEL='coldA'
PERMIT='f9a767bfd661d1b52dba174c121c901397e78de11be9bce3dc57c695aa35a4e4'
BASIS='77becf73f2d9d59d3b0c6c3e31bbef5d814114d002efa11aef4afb82eddbddd3'
FIELDS=('proposal','plan','jobs','permit','freeze','entry')


def need(ok,msg):
    if not ok:raise ValueError(msg)


def unique(pairs):
    result=dict(pairs)
    need(len(result)==len(pairs),'duplicate key')
    return result


def encode(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def pin(p):return sha(p.read_bytes())
def key(x):return sha(encode(x))
def read(p):return json.loads(p.read_bytes(),object_pairs_hook=unique)
def exists(p):return os.path.lexists(p)
def claim(t):return t.parent/('dda-p135-spent-'+PERMIT)


def approval(t):
    # Literal denied by the unmodified 134 profile. File schema is exclusively 135.
    return t.parent/('dda-review134.'+t.name.split('.')[-1]+'.json')


def put(p,obj):
    with p.open('xb') as f:
        f.write(encode(obj))
        f.flush()
        os.fsync(f.fileno())


def private(t):
    st=t.lstat()
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-probe135\.[A-Za-z0-9]{8}',t.name)
         and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077,'private owner')


def unused(t):
    private(t)
    conflicts(t)


def conflicts(t):
    need(not any(exists(p) for p in (claim(t),t/'exclusive',t/'spent.json',t/'output',t/'revoked',t/'expired',t/'first.json'))
         and not any(t.glob('unit-*')),'spent, revoked or dirty')


def checked_file(f):
    a=f.lstat()
    need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and a.st_uid==os.getuid(),'non-private file')


def files(d):
    result={}
    for p in sorted(d.rglob('*')):
        need(not p.is_symlink(),'symlink')
        if p.is_dir():continue
        checked_file(p)
        name=p.relative_to(d).as_posix()
        if name not in ('freeze.json','request.json','receipt.json','SHA256SUMS'):result[name]=pin(p)
    return result


def control_inputs(d):
    need(pin(ARCH/PACKAGE)==ZIP and pin(ARCH/OLD)==PRIOR,'source archives')
    with ZipFile(ARCH/PACKAGE) as z:
        old=lambda name:z.read('evidence/'+name)
        for k in ('request','receipt','freeze'):
            need((d/'content'/(k+'.json')).read_bytes()==old(k+'.json'),'content '+k)
        for n in ('plan.json','jobs.json','permit.json','proposed.json','deployment.json','engine.json','build.json','Probe.build'):
            need((d/n).read_bytes()==old(n),'approved content '+n)
        for group in ('source','projected'):
            expected={n[9:]:sha(z.read(n)) for n in z.namelist() if n.startswith('evidence/'+group+'/') and not n.endswith('/')}
            need({group+'/'+k:v for k,v in files(d/group).items()}==expected,'code '+group)
    with ZipFile(ARCH/OLD) as z:
        for n in ('history/reference.json','source.json','inventory.json'):
            need((d/n).read_bytes()==z.read('evidence/pending/'+n),'131 anchor '+n)
    need(pin(d/'content/request.json')==REQUEST and pin(d/'content/receipt.json')==RECEIPT,'134')
    q=read(d/'content/request.json')
    b=read(d/'build.json')
    built=read(d/'built.json')
    r=read(d/'permit.json')
    o=read(d/'plan.json')
    j,=read(d/'jobs.json')
    need(not q['approved'] and not q['enabled'] and q['content']==[pin(d/f) for f in
         ('proposed.json','plan.json','jobs.json','permit.json','content/freeze.json')]+[b['entry']]
         and q['content'][3]==PERMIT and j['episode']==o['jobs'][0]['episode']==EPISODE
         and j['seed']==27255 and j['mode']=='N' and j['lifeRule']=='n8-single-life/1'
         and r['maxGames']==r['engineStarts']==o['cap']==len(o['jobs'])==1
         and not any(r[k] for k in ('authorized','training','reuse','retries','model','updates')),'cold assignment')
    need(all(built[k]==q[k]==b[k] for k in ('host','observer')) and built['entry']==b['entry']
         and built['checked']==len(read(d/'engine.json'))==587 and built['engine']==pin(d/'engine.json')
         and built['normalized']==read(d/'inventory.json') and built['normalized']['files']==4391
         and built['basis']==key(read(d/'source.json')['base'])==BASIS,'build pins')
    return q,built


def sandbox(t):
    from rules import profile
    text=profile(t,LABEL,False)
    need(str(approval(t)) in text and '(deny network*)' in text and '(deny process-fork)' in text
         and '(deny process-exec)' in text and '(deny file-write*)' in text,'profile')
    return text,dict(transport=sha(text.encode()),original=sha(text.replace('$HOME',str(Path.home())).encode()))


def envelopes(d,t):
    q,b=control_inputs(d)
    sys.path.insert(0,str(d/'source'))
    text,policy=sandbox(t)
    need((d/'transport.sb').read_bytes()==text.encode() and read(d/'policy.json')==policy,'sandbox transport')
    exe=t/'unit-coldA/game/Probe'
    keys=dict(zip(FIELDS,q['content']))
    content=keys.pop('freeze')
    z=dict(schema='cold-deployment/135',root=str(t),name=LABEL,files=files(d),contentFreeze=content,
        contentRequest=REQUEST,exe=str(exe),image=sha(str(exe).encode()),host=b['host'],observer=b['observer'],
        observerPath=str(t/'bin/observe.dylib'),entryPath=str(t/'tree/Probe.dll'),engine=b['engine'],
        base=read(d/'source.json')['base'],inventory=b['normalized'],rawTree=b['full'],sandbox=policy,
        limits=read(d/'permit.json')['limits'],training=False,**keys)
    request=dict(schema='cold-request/135',root=str(t),pending=True,enabled=False,approved=[],attemptsTaken=0,
        contentRequest=REQUEST,contentFreeze=content,columns=list(FIELDS),
        tuples=[[key(z) if k=='freeze' else z[k] for k in FIELDS]],episode=EPISODE,
        host=z['host'],image=z['image'],observer=z['observer'],engine=z['engine'],external=str(approval(t)),
        maximumBoots=1,maximumGames=1,reuse=0,retries=0,updates=0,training=False)
    return z,request


def sealed(d,expected):
    need(pin(d/'request.json')==expected,'request pin')
    t=Path(read(d/'request.json')['root'])
    z,q=envelopes(d,t)
    need(expected==key(q) and pin(d/'freeze.json')==key(z),'deployment seal')
    return t,z,q


def inventory_check(hashes,registered,z):
    need(len(registered)==587 and len(hashes)==4391 and all(hashes.get(k)==v for k,v in registered.items()),
         'engine inventory')
    need(hashes['Probe.dll']==z['entry'] and hashes['Probe']==z['host'] and key(hashes)==z['rawTree'],'exact tree')
    norm=dict(hashes)
    norm['Probe.dll']='7f8584d9f816a880dd8d8201d115e32560ceb6307a91951b381251292c5ee335'
    need(dict(files=len(norm),digest=key(norm))==z['inventory'],'normalized tree')


def deployment(d,t,z):
    private(t)
    need(d==t/'pending' and d.resolve()==d and not (t/'tree').is_symlink() and not (t/'bin').is_symlink()
         and sorted(p.name for p in (t/'bin').iterdir())==['observe.dylib'],'deployment paths')
    observer=t/'bin/observe.dylib'
    checked_file(observer)
    need(pin(observer)==z['observer'] and os.access(t/'tree/Probe',os.X_OK),'binary')
    import control
    registered=read(d/'engine.json')
    inventory_check(control.inventory(t/'tree'),registered,z)
    need(control.check_tree(t/'tree',registered)==z['inventory'] and control.baseline()==z['base'],'deployment drift')


def authorize(q,raw,expected):
    need(sha(raw)==expected,'external digest')
    g=json.loads(raw,object_pairs_hook=unique)
    need(raw==encode(g) and set(g)=={'schema','issuer','request','tuples','batches','training','expiresUTC'}
         and g['schema']=='review-135/1' and g['issuer']==ISSUER and g['request']==key(q)
         and len(q['tuples'])==1 and encode(g['tuples'])==encode(q['tuples'])
         and g['training'] is False and type(g['batches']) is int and g['batches']==1
         and type(g['expiresUTC']) is int and time.time()<g['expiresUTC'],'external approval')
    return frozenset(tuple(v) for v in g['tuples'])


def external(t,q,expected):
    path=approval(t)
    need(not exists(t/'revoked') and not exists(t/'expired'),'withdrawn')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        s=os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.getuid() and not s.st_mode&0o077
             and 0<s.st_size<8192,'external owner')
        raw=f.read(8192)
    return authorize(q,raw,expected)


def report(d,expected,live=False):
    t,z,q=sealed(d,expected)
    if live:
        unused(t)
        need(not exists(approval(t)),'approval present')
        deployment(d,t,z)
    return dict(status='READY-FOR-INDEPENDENT-REVIEW',request=key(q),deployment=key(z),content=z['contentFreeze'],
        approval=False,starts=0,updates=0,entry=z['entry'],host=z['host'],observer=z['observer'],
        catalog=587,inventory=z['inventory'],rawTree=z['rawTree'],policy=z['sandbox'],
        offline=pin(d/'preflight.json'),tests=read(d/'preflight.json')['count'])


if __name__=='__main__':
    need(len(sys.argv)==3 and sys.argv[1] in ('review','private'),'review|private REQUEST_SHA')
    def guard(event,args):
        if event.startswith(('subprocess.','socket.','os.exec','os.posix_spawn','os.spawn')) or event in (
            'os.fork','os.system','os.kill','os.mkdir','os.remove','os.rename','os.rmdir','os.truncate','os.chmod'
            ) or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
            raise PermissionError('read-only')
    sys.addaudithook(guard)
    reply=report(BASE,sys.argv[2],sys.argv[1]=='private')
    need(encode(reply)==(BASE/'receipt.json').read_bytes(),'receipt')
    sys.stdout.buffer.write(encode(reply))
