"""R101. A shared listener and process witness for the probe and dedicated copy."""
from pathlib import Path
import hashlib, json, os, re, subprocess

LOCAL='127.0.0.1:39906'
PORT={'udp':'UDP:39904','tcp':'TCP:39906'}
ADDR={'udp':'*:39904','tcp':LOCAL}

def require(ok,why):
    if not ok:raise ValueError(why)

def write(f,data):
    with f.open('x') as stream:
        json.dump(data,stream,sort_keys=True,separators=(',',':'),allow_nan=False)
        stream.write('\n')

def command(kind):
    return ['/usr/sbin/lsof','-nP','-i'+PORT[kind]]+(
        ['-FpfntPT','-Ts'] if kind=='tcp' else ['-FpfntP'])

def observe(kind):
    q=command(kind)
    try:
        p=subprocess.run(q,capture_output=True,timeout=5)
        raw=p.stdout
        err=p.stderr
        rc=p.returncode
    except Exception as ex:
        raw=getattr(ex,'stdout',None) or b''
        err=getattr(ex,'stderr',None) or type(ex).__name__.encode()
        rc=None
    fields=[]
    for line in raw.split(b'\n'):
        if not line:fields.append('');continue
        if re.fullmatch(rb'n(?:\*|127\.0\.0\.1):\d+(?:->127\.0\.0\.1:\d+)?|[pf]\d+|tIPv[46]|P(?:UDP|TCP)|T[A-Z]+=[A-Z_0-9]+',line):
            fields.append(line.decode())
        else:fields.append('redacted-'+hashlib.sha256(line).hexdigest())
    return dict(argv=q,exit=rc,err=hashlib.sha256(err).hexdigest() if err else None,fields='\n'.join(fields))

def parse(text,kind,rows):
    require(text.endswith('\n'),'empty or truncated output')
    pid=None
    row=None
    pids=set()
    seen=set()
    for line in text[:-1].split('\n'):
        k,x=line[:1],line[1:]
        require(k and x,'empty field')
        if k=='p':
            require(pid is None or row is not None,'missing FD')
            require(x.isdecimal() and int(x)>0 and int(x) not in pids,'invalid or repeated pid')
            pid=int(x)
            pids.add(pid)
            row=None
        elif k=='f':
            require(pid and x.isdecimal() and (pid,int(x)) not in seen,'invalid or repeated FD')
            seen.add((pid,int(x)))
            row=dict(pid=pid,fd=int(x))
            rows.append(row)
        else:
            require(row is not None,'unbound field')
            if k=='T':
                k,_,x=x.partition('=')
                require(k=='ST' or (k in ('QR','QS','QLEN','QLIM','INCQLEN') and x.isdecimal()),'unknown TCP field')
            require(k in ('P','t','n','ST','QR','QS','QLEN','QLIM','INCQLEN') and k not in row,'unknown or repeated field')
            row[k]=x
    require(row is not None,'incomplete owner')
    for r in rows:
        require(r.get('t')=='IPv4' and r.get('P')==kind.upper() and r.get('n'),'protocol family or name')
        require((r.get('ST') in ('LISTEN','ESTABLISHED')) if kind=='tcp' else set(r)=={'pid','fd','P','n','t'},'transport state')

def own(pid,expected):
    from patrol.n8_session import path
    image=path(pid)
    return dict(pid=pid,path=str(image) if str(image)==expected else 'unexpected',group=os.getpgid(pid),session=os.getsid(pid))

def decide(kind,expected,raw,owners):
    rows=[]
    error=None
    try:
        require(raw['argv']==command(kind) and raw['exit']==0 and raw['err'] is None,'command status or stderr')
        parse(raw['fields'],kind,rows)
        server,host=expected['server'],expected['host']
        require(server['pid']!=host['pid'] and server['group']==server['session']==host['group']==host['session']>0,'session')
        require(owners==[server,host],'process identity')
        listeners=[r for r in rows if r.get('ST','LISTEN')=='LISTEN']
        require(len(listeners)==1,'listener count')
        listener=listeners[0]
        require(listener['pid']==server['pid'] and listener['n']==ADDR[kind],'listener identity')
        links=[r for r in rows if r.get('ST')=='ESTABLISHED']
        if links or (kind=='tcp' and expected['peer'] is not None):
            require(kind=='tcp' and len(links)==2,'control connection count')
            s=next((r for r in links if r['pid']==server['pid']),None)
            require(s and s['n'].startswith(LOCAL+'->'),'control owner')
            remote=s['n'].split('->')[1]
            require(re.fullmatch(r'127\.0\.0\.1:[1-9][0-9]{0,4}',remote) and int(remote.split(':')[1])<65536
                    and remote!=LOCAL and expected['peer'] in (None,remote),'control peer')
            require(any(r['pid']==host['pid'] and r['n']==remote+'->'+LOCAL for r in links),'paired endpoints')
    except (KeyError,TypeError,ValueError) as e:error=str(e)
    return dict(rows=rows,error=error,ok=error is None)

def check(folder,stage,server,exe,host,dotnet,group,peer=None,*,query=observe,identify=own):
    def identity(pid,p):return dict(pid=pid,path=str(p.resolve()),session=group,group=group)
    expect=dict(server=identity(server,exe),host=identity(host,dotnet),peer=peer)
    results={}
    for kind in PORT:
        try:raw=query(kind)
        except Exception as ex:raw=dict(argv=command(kind),exit=None,err=type(ex).__name__,fields='')
        owners=[]
        for actor in ('server','host'):
            x=expect[actor]
            try:owners.append(identify(x['pid'],x['path']))
            except Exception as ex:owners.append(dict(error=type(ex).__name__))
        result=decide(kind,expect,raw,owners)
        write(folder/(stage+'-'+kind+'.json'),dict(stage=stage,kind=kind,expected=expect,raw=raw,owners=owners,result=result))
        results[kind]=result
    require(all(r['ok'] for r in results.values()),'endpoint record rejected')
    return results

def audit(folder,stage,expect):
    out={}
    for kind in PORT:
        d=json.loads((folder/(stage+'-'+kind+'.json')).read_bytes())
        require((d['stage'],d['kind'],d['expected'])==(stage,kind,expect),'evidence identity')
        out[kind]=decide(kind,expect,d['raw'],d['owners'])
        require(out[kind]==d['result'],'evidence drift')
    return out

def mod_snapshot(mods,game,packages):
    """Only the isolated relative manifest and module directory are retained."""
    def norm(item,directory):
        path=item.get('path')
        if not isinstance(path,str) or not path:return None
        f=(game/path).resolve()
        if not f.is_relative_to(game) or not (f.is_dir() if directory else f.is_file()):return None
        return str(f.relative_to(game))
    def name(v):return v if isinstance(v,str) and re.fullmatch('[a-zA-Z0-9 _.-]{1,100}',v) else None
    return dict(packages=[dict(order=x.get('order'),name=name(x.get('name')),core=x.get('core'),file=norm(x,False))
                          for x in mods.get('packages',[])],
                plugins=[dict(name=name(x.get('package')),assembly=name(x.get('assembly')),directory=norm(x,True))
                         for x in mods.get('plugins',[])],expected=packages)

def verify_mods(s):
    pkg=s['packages']
    require(len(pkg)==len(s['expected'])+1 and [x['order'] for x in pkg]==list(range(len(pkg)))
            and [x['core'] for x in pkg]==[True]+[False]*len(s['expected']) and pkg[0]['file'],'package count or order')
    target={n:'LocalMods/'+v for n,v in s['expected'].items()}
    require({x['name']:x['file'] for x in pkg[1:]}=={n:v+'/filelist.xml' for n,v in target.items()},'package manifest')
    plugins=s['plugins']
    require(all(x['name'] in target and x['directory']==target[x['name']] and x['assembly'] for x in plugins),'plugin directory')
    required={'BarotraumaMCP':'BarotraumaMCPServer','Deep-Diving-Armory':'Deep-Diving-ArmoryServer',
              'Vanilla_Components_Expanded':'VanillaComponentsExpandedServer'}
    for n,a in required.items():
        require([x['assembly'] for x in plugins if x['name']==n]==[a],'assembly identity')
    return required
