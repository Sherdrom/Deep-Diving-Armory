"""Read bytes in this report only. No Git, map parsing, generation or re-scoring."""
import hashlib
import json
import sys
from pathlib import Path


def need(cond, issue):
    if not cond:
        raise ValueError(issue)


def inspect(folder):
    files = ('geometry111.py','verify.py','test_static.py','inspect_receipt.py','README.md',
             'census.json','tests.txt','verification.json','scan.lock','plan.json','receipt.json')
    content = {name:(folder/name).read_bytes() for name in files}
    actual = {k:hashlib.sha256(v).hexdigest() for k,v in content.items()}
    manifest = ''.join(f'{actual[n]}  {n}\n' for n in sorted(actual))
    need(manifest==(folder/'SHA256SUMS').read_text(), 'manifest')
    need(actual['plan.json']=='ec7b296b609f92417827312f97044aee6d6101e80de064e1523fa40d40dfb86c'
         and actual['census.json']=='bcb353ba0976c9c8f292b200cb5317a0e61242d7fb0b90fb65dee458cbbf16a6',
         'sealed evidence')
    plan, lock, receipt = (json.loads(content[k]) for k in ('plan.json','scan.lock','receipt.json'))
    need(lock=={'design':actual['plan.json']} and receipt['plan']==lock['design'] and
         all(actual[k]==v for k,v in plan['code'].items()), 'sealed inputs')
    need(receipt['census']==actual['census.json'] and receipt['decision']=='BLOCKED'
         and not content['verification.json'] and receipt['independentPass'] is False, 'audit boundary')
    raw=content['census.json'].decode().rstrip('\n')
    restored=json.dumps(json.loads(raw),sort_keys=True,ensure_ascii=False,separators=(',',':'))
    at=next(i for i,(a,b) in enumerate(zip(raw,restored)) if a!=b)
    need(at==1142 and raw[at:at+17]=='9":2,"10":3,"12":' and restored[at:at+17]=='10":3,"12":8,"9":',
         'serialization evidence')
    print('111-V/1 | evidence hashes OK | independent audit FAILED | use BLOCKED')
    print('First round-trip difference (character index):', at)
    print('Receipt sha256:',actual['receipt.json'])


if __name__=='__main__':
    inspect(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
