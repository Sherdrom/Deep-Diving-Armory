"""Archive-only negative review. Uses no worker imports or dynamic module loading."""
from pathlib import Path
from zipfile import ZipFile
import hashlib
import json
import os
import sys

ROOT = Path(__file__).resolve().parent
DESIGN = '086d7ad968f6b00d021876f984861a916e58a770b608377d781aac9f22da01d3'
OBSERVATION = '457d934b4b9f39ab1f67cbf30ee18aa18b8306c15ba7e6d59c0cf87f72ccd4f8'


def guard(event,args):
    if ((event=='open' and args[2] & (3|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        or event.startswith(('subprocess.','socket.','os.posix_spawn','os.exec','os.fork',
                             'os.system','os.mkdir','os.remove','os.rename','os.link','os.kill'))):
        raise PermissionError('archive only')


def check(x, why):
    if not x:
        raise ValueError(why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def key(v):
    return digest((json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode())


def view(file, pin=None):
    b = (ROOT/file).read_bytes()
    check(not pin or digest(b)==pin,file)
    return json.loads(b)


def main():
    d = view('design.json',DESIGN)
    obs = view('failure.json',OBSERVATION)
    spec = view('code/scope.json')
    check(obs['design']==DESIGN and key(spec)==d['scope'] and obs['updates']==0
          and obs['updateWorkerLaunched'] is False and obs['claimOutside'] is False, 'observations')
    for f,h in d['fixed'].items():
        check(digest((ROOT/f).read_bytes())==h,f)
    check(not any((ROOT/(k+'.json')).exists() for k in obs['absentBeforeReport'] if k!='STOP'),
          'unexpected trainer artifact')
    archive = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
    ref = spec['parent']
    path = archive/ref['name']
    check(digest(path.read_bytes())==ref['zip'],'parent archive')
    with ZipFile(path) as z:
        def old(k):
            return z.read(ref['root']+'/'+k)
        check(digest(old('state-12.json'))==obs['parent']==ref['state']
              and digest(old('model-12.json'))==obs['parentPolicy']==ref['model']
              and digest(old('receipt.json'))==ref['receipt'],'immutable parent')
        check(b'from protocol import ROOT, ORIGIN, once_or_cached, write' in old('code/step.py')
              and b"with path.open('xb')" in old('code/protocol.py').splitlines()[19], 'writer origin')
    code = (ROOT/'code/run.py').read_text().splitlines()
    check('from step import write' in code[9] and 'from paircheck import' in code[7]
          and "write('independent',ind)" in code[31] and "write('STOP'" in code[89]
          and "call('step.py'" in code[37]
          and 'sys.path.insert(0, str(BASE)' in (ROOT/'code/records.py').read_text(),'failed call graph')
    cap = ROOT.parent/d['name']
    if not cap.is_file():
        cap = archive/d['name']
    check(digest(cap.read_bytes())==d['zip']==obs['archive'],'sealed pair ZIP')
    with ZipFile(cap) as z:
        def source(f):
            return z.read('evidence/'+f)
        for name,pin in spec['pins'].items():
            check(digest(source('native/'+name+'.json'))==pin,name)
        a = json.loads(source('audit/result.json'))
        b = json.loads(source('native/bindings.json'))
        r = json.loads(source('native/receipt.json'))
        plan = json.loads(source('native/plan.json'))
        check(r['status']=='PASS' and r['accepted']==2 and r['authorized'] is False
              and r['updates']==0 and a['denominator']==2 and a['source']==key(spec),'pair')
        locks = {}
        for kind,iden in [('parent',plan['state']),('batch',plan['batch'])]+[('slot',e) for e in spec['games']]:
            locks['dda-striped-'+kind+'-'+key(iden)] = key(dict(plan=key(plan),batch=plan['batch'],
                                                state=plan['state'],jobs=list(map(key,plan['jobs']))))
        locks['dda-pair-spent-'+spec['pins']['permit']] = digest(source('native/spent.json'))
        check(locks==obs['locks'],'preservation record')
        for i,u in enumerate(a['slots']):
            folder = 'native/P'+str(i+1)+'/'
            check(digest(source(folder+'episode.json'))==u['record']==spec['records'][i]
                  and digest(source(folder+'receipt.json'))==u['receipt']
                  and u['game']==spec['games'][i] and u['slot']==i
                  and json.loads(source(folder+'finish.json'))['deleted'] is True,'unit')
        check(a['next']==b['retirement']['next'] and a['used']==b['retirement']['used']
              and a['skipped']==b['retirement']['skipped'],'reservation')
    return dict(status='STOP', stage=obs['stage'], controllerObserved=OBSERVATION, design=DESIGN,
                batch=d['batch'], capture=d['zip'], captureReceipt=spec['pins']['receipt'],
                captureAccepted=r['accepted'], slots=[{k:v for k,v in u.items() if k!='terms'} for u in a['slots']],
                consumedDraws=len(a['used']), retired=a['skipped'], reservationEnd=a['next'],
                oldCursor=spec['start'], unchangedParent=ref['state'], first=obs['first'], secondary=obs['secondary'],
                updates=0, step13=None, reload=None, reentry=None, restarted=False, locks=len(locks),
                authority=False, controllerFailureReportedSeparately=True, archivedEvidenceOnly=True,
                note='Handler failed too. This is a post-stop report, not a training receipt or a grant.')


if __name__=='__main__':
    sys.addaudithook(guard)
    sys.stdout.buffer.write((json.dumps(main(),sort_keys=True,separators=(',',':'))+'\n').encode())
