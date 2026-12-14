"""Portable integrity check. Does not open source archives or invoke a solver."""
from pathlib import Path
import hashlib,json,sys


def need(x,k):
    if not x:raise ValueError(k)


def read(folder):
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    def get(k):
        return json.loads((folder/k).read_bytes())
    r=get('receipt.json')
    for k,h in {**r['artifacts'],**get('plan.json')['code']}.items():
        need(k==Path(k).name and sha(folder/k)==h,k)
    need(r['status']=='PASS_LOGIC_ONLY' and r['admitted']==0 and not r['authorized'],'scope')
    for key in ['blind','independent']:
        need(get(key+'.seal')['sha']==sha(folder/(key+'.json')),'seal')
    a=get('blind.json')
    b=get('independent.json')
    c=get('comparison.json')
    need(len(c)==5 and len(a['cases'])==24 and len(b['table'])==144,'limits')
    need(sum(v['control'] for v in c.values())==2,'107 comparisons')
    for k,v in a['records'].items():
        need(all(v[name]==value for name,value in b['records'][k].items()) and
             c[k]['claim'] in v['possible'] and v['authorized'] is False,'decision '+k)
        print(k,v['possible'],v['classification'],'points',v['points'],'short',len(v['missing']),
              'fullFields',v['fieldsComplete'],'evidence',v['diagnosticEvidence'],'allowed',v['authorized'])
    print('receipt',sha(folder/'receipt.json'),r['status'])


if __name__=='__main__':
    read(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
