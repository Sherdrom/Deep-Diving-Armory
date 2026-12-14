"""Installed as spec128.py in each private assembly. Only the reviewed distribution supplies parameters."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
import bridge
from bridge import GUARD, KEYS

DDA = '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
LIMITS = dict(disk=12*2**30,pressure=GUARD,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
              total=900,process=600,watch=565,load=177,gate=24,grace=5)
FILES = ['spec128.py','bridge.py','review.json','batch.py','macos_pressure.py','meter.py',
         'check128.py','offline.py','Resident.cs','FlowTrust.cs','NativeTrust.cs','policy.py','export.py']
REVIEW = bridge.get(HERE/'review.json')
need(key(REVIEW) == '__REVIEW_PIN__', 'review substitution')
PLAN, PERMIT, TREE = REVIEW['plan'], REVIEW['permit'], REVIEW['lineage']
SYNTHETIC = REVIEW['request']['scope'] == 'fixture'


def parent(p):
    c = p/'chain'
    tree = bridge.get(c/'lineage.json')
    need(key(tree) == TREE and pin(HERE/'review.json') == key(REVIEW), 'lineage digest')
    cp = bridge.validate(tree, REVIEW)
    need(pin(c/'parent.json') == cp['previous'] and pin(c/'state.json') == key(cp)
         and pin(c/'model.json') == cp['policy'] and pin(c/'original.json') == bridge.head.OLD, 'checkpoint bytes')
    return cp


CP = parent(HERE.parent)
PARENT, MODEL, START, STEP = key(CP), CP['policy'], CP['cursor'], CP['step']


def release(p, test):
    need(test or not SYNTHETIC, 'fixture cannot enter native')
    tree = bridge.get(p/'chain/lineage.json')
    o = bridge.plan(bridge.get(p/'history/template.json'), tree, REVIEW, test)
    g = bridge.permit(o,tree)
    need(pin(HERE/'macos_pressure.py') == GUARD and pin(HERE/'route-v6.json') == WEIGHTS
         and o['scenario']['seed'] == 27255 and o['scenario']['lifeRule'] == RULE
         and (test and not SYNTHETIC or (key(o) == PLAN and key(g) == PERMIT)), 'release')
    return o,g,[dict(o['scenario'],episode=x['episode'],build=DDA) for x in o['jobs']]


def assets(p,test):
    f=p/('dry' if test else 'native')
    return {**{name+'.json':p/'chain'/(name+'.json') for name in ('model','state','parent','original','lineage')},
            'authority.json':f/'authority.json'}


def check(p,test):
    f=p/('dry' if test else 'native')
    o,g,jobs=release(p,test)
    tree=bridge.get(p/'chain/lineage.json')
    for k,v in [('plan',o),('permit',g),('jobs',jobs),('authority',bridge.authority(tree,o))]:
        need(pin(f/(k+'.json'))==key(v),k+' mismatch')
    return o,g,jobs


def consumption(z):
    return dict(plan=z['plan'],permit=z['permit'],freeze=key(z),jobs=z['deployment'],slots=key(z['slots']))


def individual(z,i):
    return dict(consumption(z),ordinal=i,slot=key(z['slots'][i]))
