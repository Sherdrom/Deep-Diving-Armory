"""R112 allowlist and byte-checked extraction with a separate transport inventory."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from release119 import need,sha,read
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'probe112'))
import package as legacy

def pack(p,dest,fixture=False):
    tmp=dest.with_suffix('.scrub.zip')
    legacy.pack(p,tmp,fixture=fixture)
    with ZipFile(tmp) as z:
        data={k.split('/',1)[1]:z.read(k) for k in z.namelist() if not k.endswith('/SHA256SUMS')}
    def digest(b):return hashlib.sha256(b).hexdigest()
    transport={}
    for k,b in data.items():
        if k.endswith('.sb'):
            restored=b.replace(b'$HOME/Library/',str(Path.home()).encode()+b'/Library/')
            old=k.endswith('/isolation.sb') and 'small' in Path(k).parts
            need(restored==(p/k).read_bytes() and (b==restored)==old,'sandbox transfer '+k)
            transport[k]=dict(transfer=digest(b),original=digest(restored))
    need(len(transport)==(8 if fixture else 28) and
         sum(x['original']!=x['transfer'] for x in transport.values())==(2 if fixture else 10),'profile coverage')
    data['reload119.py']=Path(__file__).with_name('reload119.py').read_bytes()
    need(data['reload119.py']==(p.parents[0]/'evidence/source/reload119.py').read_bytes(),'transport reader')
    data['transport.json']=(json.dumps(transport,sort_keys=True,separators=(',',':'))+'\n').encode()
    scope='fixture' if fixture else 'native'
    data['verify.sh']=data['verify.sh'].split(b'exec python3')[0]+f'exec python3 -I -B reload119.py {scope} portable\n'.encode()
    data['SHA256SUMS']=''.join(digest(b)+'  '+k+'\n' for k,b in sorted(data.items())).encode()
    with ZipFile(dest,'x',compression=ZIP_DEFLATED,compresslevel=9) as z:
        for k,b in sorted(data.items()):z.writestr(dest.stem+'/'+k,b)

def check(dest,target,fixture=False):
    return legacy.check(dest,target,fixture=fixture)
