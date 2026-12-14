"""Read only listed ZIP members. No source execution and no extraction."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
from zipfile import ZipFile

LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PINS={
 '120':('native-positive-120V-YpbbsEEG','7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a',
        '2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c'),
 '125':('striped-125V-2vRFtf5e','3f4bfb581f35d624b886585978b797957db53e3a5ff52c1e905a3dd2e328461b',
        'b7b77224552a68e9bf29d312d6510755543dd2cffdff061adf4f0a7dd3e8fac2'),
 '126':('policy126-synthetic-20261214-VeyOzkH7','382b61fa1c8d1cbf13f00186e57757ace9fa739dc2776b78a3598f688b9f760f',
        '692d97ed23cd1a90e868f6b0d18fc9de865a3ea97feeae3aa1844026c9c78242')}
PARENT=dict(state='bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9',
            model='5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01')
SYN='synthetic/125-V/striped-2/v1'
RAW='native-review/130-V'
PLAN=dict(namespace=RAW,batch='p128-27255-pair-01',start=229,parent=PARENT,
          jobs=['p128-27255-P1-L','p128-27255-P2-L'])
EPS=2e-12


class Refused(ValueError):
    pass


def require(ok,tag,*detail):
    if not ok:
        raise Refused(tag,*detail)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def key(v):
    return sha(encode(v))


def parse(b):
    def unique(p):
        require(len(p)==len(dict(p)),'duplicate field')
        return dict(p)
    def bad(s):
        raise Refused('nonfinite',s)
    v=json.loads(b,object_pairs_hook=unique,parse_constant=bad)
    encode(v)
    return v


def lines(b):
    require(not b or b.endswith(b'\n'),'short journal')
    return list(map(parse,b.splitlines()))


def readonly(event,args):
    if (event=='open' and args[2] & (3|os.O_CREAT|os.O_TRUNC|os.O_APPEND)) or event.startswith(
        ('subprocess.','socket.','ctypes.','os.fork','os.exec','os.posix_spawn','os.system','os.spawn',
         'os.mkdir','os.remove','os.rename','os.chmod','os.rmdir','os.link','os.symlink','os.kill','os.truncate')):
        raise PermissionError('offline read-only')


def match(a,b,path='root'):
    if type(a)==float or type(b)==float:
        require(type(a) in (int,float) and type(b) in (int,float) and abs(a-b)<=EPS,'numeric',path,a,b)
        return abs(a-b)
    require(type(a)==type(b),'type',path)
    if isinstance(a,dict):
        require(a.keys()==b.keys(),'keys',path)
        return max((match(a[k],b[k],f'{path}/{k}') for k in a),default=0.)
    if isinstance(a,list):
        require(len(a)==len(b),'width',path)
        return max((match(x,y,f'{path}/{i}') for i,(x,y) in enumerate(zip(a,b))),default=0.)
    require(a==b,'mismatch',path)
    return 0.


class Archive:
    def __init__(self,n):
        name,digest,receipt=PINS[n]
        b=(LIB/(name+'.zip')).read_bytes()
        require(sha(b)==digest,'archive',n)
        self.z=ZipFile(io.BytesIO(b))
        self.root=('evidence' if n in ('126','127') else name)+'/'
        require(len(set(self.z.namelist()))==len(self.z.namelist()),'members',n)
        self.receipt=parse(self.read('receipt.json',receipt))

    def read(self,path,pin=None):
        b=self.z.read(self.root+path)
        require(pin is None or sha(b)==pin,'member',path)
        return b


def parent():
    p=Archive('120')
    cp=parse(p.read('state-11.json',PARENT['state']))
    model=parse(p.read('model-11.json',PARENT['model']))
    r=p.receipt
    require(r['status']=='PASS' and r['model']==PARENT['model'] and r['checkpoint']==key(cp)==PARENT['state']
            and r['source']=='15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83' and r['step']==[10,11] and r['cursor']==[212,229],'parent receipt')
    require(cp['policy']==key(model)==PARENT['model'] and cp['model']==model and
            cp['cursor']==229 and cp['step']==model['step']==11 and cp['seed']==110 and
            cp['optimizer']==dict(momentum=.5,rate=.24,outputOnly=2,name='momentum-ascent/1') and
            model['base']==[1,0,0,4,1,.5] and len(cp['velocity'])==len(model['theta'])==64 and
            all(map(math.isfinite,cp['velocity']+model['theta'])),'parent')
    return cp


def sources():
    cp=parent()
    a,b=Archive('125'),Archive('126')
    inp=a.read('inputs.json','802db1be3519a23a3bb55685fac15849d6e21d788dfd25fe706a5417f3a8133a')
    vec=a.read('vectors.json','6210bfa32d77a4afd0ea8f3ae5c583a5441bd254584c08bb933ac0386e1fae8c')
    require(b.read('input/inputs.json')==inp and b.read('oracle/vectors.json')==vec and
            b.read('input/state-11.json')==encode(cp) and b.read('input/model-11.json')==encode(cp['model'])
            and b.receipt['status']=='PASS' and b.receipt['parent']==PARENT,'anchor copies')
    hashes=parse(b.read('result.json',b.receipt['result']))['files']
    def ledger(k):
        return b.read('ledger/'+k,hashes[k])
    runs={}
    for tag,report in b.receipt['runs'].items():
        stem='runs/'+tag+'/'
        data=ledger(stem+'batch.json')
        require(sha(data)==report['canonical'],'canonical batch',tag)
        runs[tag]=(lines(ledger(stem+'journal.jsonl')),parse(data))
    return cp,parse(inp),parse(vec)['batches'],runs,parse(ledger('runs/0A/synthetic.json')),parse(ledger('runs/reload.json'))
