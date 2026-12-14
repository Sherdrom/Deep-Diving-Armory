"""Pinned offline inputs. Read ECMA-335 tables of the fresh test PE before any fixture runs."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import uuid
import zipfile

BASE=Path(__file__).resolve().parent
LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PRIOR=LIB/'probe132-stop-20261215-VNXwfbqo.zip'
PREVIOUS=LIB/'probe131-stop-20261215-5sfTKl9N.zip'
OLD='d6226a70301b69e03d21747774d131bef71e61502a70f071d10d6c6792704470'
WORK='7d13a0fab9c9e11ea7dcbb8c5f6f63a6bd898b1f55870e6fb97780d5f4f8cc0d'
STOP='0b3f8d64f9244f98825844cd54f3b53bec09239d1bedffd0b709dc42f879df2b'


def check(b,m):
    if not b:
        raise ValueError(m)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()


def source132(directory):
    check(sha(PRIOR.read_bytes())==OLD,'132 ZIP')
    with zipfile.ZipFile(PRIOR) as a:
        get=lambda k: a.read('evidence/'+k)
        check(sha(get('workspace.json'))==WORK and sha(get('receipt.json'))==STOP,'132 review')
        w=json.loads(get('workspace.json'))
        check(len(w)==9,'nine files')
        for name,r in w.items():
            b=(directory/name).read_bytes()
            check(b==get(r['member']) and sha(b)==r['sha256'],'changed predecessor '+name)
    sys.path.insert(0,str(directory))
    import project
    src=project.history(PREVIOUS)[0]
    units=project.unit_sources(src,project.project(src))
    check('Enumerable.Range(0,149998)' in units['Cases'] and
          'Add(i,value,-1,0,field,-1);' in units['Fair'],'corrected sources')
    return units


def identity(data):
    # Only for this small Roslyn image. Reject wider heaps, optional pointer tables and other shapes.
    def u(i,w=4):
        return int.from_bytes(data[i:i+w],'little')
    pe=u(60)
    check(data[pe:pe+4]==b'PE\0\0','PE')
    opt=pe+24
    section=opt+u(pe+20,2)
    def fileoff(addr):
        for k in range(u(pe+6,2)):
            i=section+k*40
            off=addr-u(i+12)
            if 0<=off<u(i+16):
                return u(i+20)+off
        raise ValueError('RVA')
    clr=fileoff(u(opt+(96 if u(opt,2)==267 else 112)+14*8))
    md=fileoff(u(clr+8))
    check(data[md:md+4]==b'BSJB','metadata')
    p=md+16+u(md+12)
    streams={}
    count=u(p+2,2)
    p+=4
    for _ in range(count):
        end=data.index(0,p+8)
        streams[data[p+8:end].decode()]=md+u(p)
        p=(end+4)&~3
    t=streams['#~']
    check(u(t+6,1)&7==0,'wide heaps')
    valid=u(t+8,8)
    p=t+24
    rows={}
    for k in range(64):
        if (valid>>k)&1:
            rows[k]=u(p)
            p+=4
    check(rows[0]==1 and 3 not in rows and max(rows.values())<16384,'tables')
    def string(i):
        pos=streams['#Strings']+u(i,2)
        return data[pos:data.index(0,pos)].decode()
    g=streams['#GUID']+(u(p+4,2)-1)*16
    check(string(p+2)=='Cases.dll','wrong module')
    # Module=10, TypeRef=6, TypeDef=14, Field=6 with compact indices.
    types=p+10+rows[1]*6
    fields=types+rows[2]*14
    owners={'Plain','Store','Synthetic.Character','Synthetic.AICharacter','Sleep','Node132','Box'}
    table={}
    for k in range(rows[2]):
        i=types+14*k
        owner=(string(i+6)+'.'+string(i+4)).lstrip('.')
        if owner not in owners:
            continue
        check(owner not in table,'duplicate declaration')
        table[owner]={}
        stop=u(i+24,2) if k+1<rows[2] else rows[4]+1
        for rid in range(u(i+10,2),stop):
            f=fields+6*(rid-1)
            table[owner][string(f+2)]={'token':0x04000000+rid,'static':bool(u(f,2)&16)}
    expected={'Plain':'Large Small','Store':'First Second Third Numbers Weak PerThread',
              'Synthetic.Character':'CharacterList Other','Synthetic.AICharacter':'','Sleep':'Item',
              'Node132':'value','Box':'link'}
    check({k:list(v) for k,v in table.items()}=={k:v.split() for k,v in expected.items()},'declared fields')
    return dict(image=sha(data),module=str(uuid.UUID(bytes_le=data[g:g+16])),fields=table)
