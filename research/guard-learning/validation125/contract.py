"""Read only the sealed step-11 parent. No code from the archive is imported."""
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

NS = 'synthetic/125-V/striped-2/v1'
LIMIT = 1 << 63
EPS = 2e-12
B = 229
MODEL = '5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01'
STATE = 'bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9'
PARENT = {'state': STATE, 'model': MODEL}
ZIP = 'native-positive-120V-YpbbsEEG.zip'
ZIP_HASH = '7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a'
RECEIPT = '2144de58486c69fa686d48286649ef036d81af31a20af22b6f4bebdc74f3f74c'
LIB = Path.home() / 'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
FILES = ['contract.py', 'oracle.py', 'fixtures.py', 'run.py', 'independent.py', 'README.md']
FIELDS = 'own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5'.split()


def check(test, cause):
    if not test:
        raise ValueError(cause)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':')) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(encode(value))


def unpack(raw):
    def unique(pairs):
        check(len(pairs) == len(dict(pairs)), 'duplicate key')
        return dict(pairs)
    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)  # reject non-finite values
    return obj


def parent(library=LIB):
    path = Path(library) / ZIP
    check(sha(path.read_bytes()) == ZIP_HASH, 'source zip')
    with ZipFile(path) as z:
        def get(name, pin):
            raw = z.read(path.stem + '/' + name)
            check(sha(raw) == pin, name)
            return unpack(raw)
        r = get('receipt.json', RECEIPT)
        m = get('model-11.json', MODEL)
        s = get('state-11.json', STATE)
    check(r['status'] == 'PASS' and r['model'] == MODEL and r['checkpoint'] == STATE, 'receipt')
    check(s['schema'] == 'six-checkpoint/1' and s['policy'] == MODEL and s['model'] == m
          and s['seed'] == 110 and s['step'] == m['step'] == 11 and s['cursor'] == B
          and m['schema'] == 'ordered-six-residual/1' and len(m['theta']) == 64
          and len(m['base']) == 6 and all(map(math.isfinite, m['theta']+m['base'])), 'parent')
    return {field: m[field] for field in ('theta', 'base')}


def code_hashes(folder):
    return {name: sha((folder / name).read_bytes()) for name in FILES}
