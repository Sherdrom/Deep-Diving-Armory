"""Text-only transport for capture, four members and evidence. No archive code is imported."""
import hashlib
from io import BytesIO
from pathlib import Path, PurePosixPath
import stat
import sys
from zipfile import ZIP_DEFLATED, ZipFile

TEXT = frozenset('.json .jsonl .py .sh .sb .cs .c .registration .ready .md'.split())
PRIVATE = b'/' + b'Users' + b'/'


def require(condition, tag):
    if not condition:
        raise ValueError(tag)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def privacy(data):
    require(PRIVATE not in data, 'private content')


def name_ok(name):
    privacy(name.encode())
    p = PurePosixPath(name)
    require(p.as_posix()==name and not p.is_absolute() and '..' not in p.parts and
            p.parts and all(c.isprintable() and c!=chr(92) for c in name), 'unsafe member')


def payload(name, data, depth=0):
    name_ok(name)
    privacy(data)
    suffix = PurePosixPath(name).suffix.lower()
    if suffix == '.zip':
        require(depth < 3, 'ZIP depth')
        contents(data, depth+1)
    else:
        require(suffix in TEXT or PurePosixPath(name).name=='SHA256SUMS', 'asset extension')
        require(bytes([0]) not in data, 'binary data')
        text = data.decode('utf-8')
        # JSON strings may escape solidi or encode the leading separator.
        privacy(text.replace(chr(92)+'/', '/').replace(chr(92)+'u002f','/').replace(chr(92)+'u002F','/').encode())


def contents(blob, depth=0):
    privacy(blob)
    require(blob.startswith(b'PK'+bytes((3,4))), 'archive header')
    data = {}
    seen = set()
    with ZipFile(BytesIO(blob)) as z:
        require(not z.comment and 0<len(z.infolist())<=4096 and
                sum(i.file_size for i in z.infolist())<=256*1024**2, 'archive size or comment')
        for item in z.infolist():
            name = item.filename
            require(name == item.orig_filename and name.casefold() not in seen and
                    not item.comment and not item.extra and not item.flag_bits & 1 and
                    stat.S_IFMT(item.external_attr >> 16) in (0,stat.S_IFREG), 'member metadata')
            seen.add(name.casefold())
            body = z.read(item)
            payload(name, body, depth)
            data[name] = body
    return data


def files(root):
    result = {}
    for f in sorted(root.rglob('*')):
        require(not f.is_symlink() and (f.is_file() or f.is_dir()), 'link or special file')
        if f.is_file():
            result[f.relative_to(root).as_posix()] = f
    return result


def sums(paths):
    return ''.join(digest(data)+'  '+k+chr(10) for k,data in sorted(paths.items())).encode()


def bundle(path, paths):
    blobs = {}
    for name,p in paths.items():
        require(p.is_file() and not p.is_symlink(),'source type')
        blobs[name]=p.read_bytes()
        payload(name,blobs[name])
    with ZipFile(path,'x',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for name,data in blobs.items():
            z.writestr(name,data)
    blob=path.read_bytes()
    require(contents(blob)==blobs,'archive bytes')
    return digest(blob)


def tree(path, root):
    items=files(root)
    data={k:p.read_bytes() for k,p in items.items()}
    for name,raw in data.items():
        payload(name,raw)
    with (root/'SHA256SUMS').open('xb') as f:
        f.write(sums(data))
    return bundle(path,{'evidence/'+k:v for k,v in files(root).items()})


def unpack(archive, expected, dest, kind):
    require(archive.is_file() and not archive.is_symlink() and not dest.exists(),'fresh destination')
    blob=archive.read_bytes()
    require(digest(blob)==expected,'transport digest')
    rows=contents(blob)
    if kind=='tree':
        require(all(k.startswith('evidence/') for k in rows),'wrong root')
        body={k[9:]:v for k,v in rows.items() if k!='evidence/SHA256SUMS'}
        require(rows.get('evidence/SHA256SUMS')==sums(body),'manifest')
    else:
        require(kind=='four' and len(rows)==4 and all(k.endswith('.json') for k in rows),'not four')
    dest.mkdir(mode=0o700)
    for name,data in rows.items():
        p=dest/name
        p.parent.mkdir(exist_ok=True,parents=True)
        with p.open('xb') as f:
            f.write(data)
    require({k:v.read_bytes() for k,v in files(dest).items()}==rows,'extract mismatch')
    return len(rows)


if __name__=='__main__':
    _,archive,expected,dest,kind=sys.argv
    print(unpack(Path(archive),expected,Path(dest),kind))
