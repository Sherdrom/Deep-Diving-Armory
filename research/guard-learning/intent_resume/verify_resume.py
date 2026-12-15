"""Offline only. Check each archive before executing its pinned, read-only replay."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import analysis
import release
from analysis import dump, require
from verify_bundle import CONTROL, ROUTE, inventory

ZIP={
    'iplcff7108559f6':'a6b1fd422efd9d24ab5203b110064d085428ce4b2ebee22b7c7f627dd0f1054d',
    'ipl67c9cea5d59f':'28a6512f4165b25f06b619925769fb5d59467ff557d63a5c3f2c48f47db95723',
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def checked(root,run,archive):
    require(digest(archive)==ZIP[run],'different archive')
    with TemporaryDirectory(prefix='listen-verify-') as temp:
        with ZipFile(archive) as z:
            names=z.namelist()
            require(len(set(names))==len(names) and all(n.startswith('evidence/') and
                    '..' not in Path(n).parts for n in names),'archive names')
            z.extractall(temp)
        data=Path(temp)/'evidence'
        inventory(data)
        pending=data/'run/pending'
        plan=load(pending/'eval.json')
        check=load(root/'preflight'/(run+'.json'))
        pins=load(pending/'observation.json')['api']['trial']['sources']['control']
        for name,value in load(root/'kit.json').items():
            require(pins['intent_control/'+name]==value,'kit source '+name)
        for name,value in pins.items():
            if name.startswith(('intent_resume/','intent_stability/')):
                require(digest(HERE.parent/name)==value,'input hash '+name)
        s=plan['study']
        require(plan['run']==run and plan['seeds']==[27255,27262] and
                check['request']==digest(pending/'request.json') and s['stability']==release.PLAN and
                check['fields']==release.MEASURED and s['roots']==check['roots']==release.ROOTS and
                s['image']==digest(pending/'image.json')==release.IMAGE and s['build']==release.LIVE and
                s['guarded']==check['study']==analysis.RUNS[run] and s['other']=='single' and
                s['age']==60 and s['perRank']==1 and check['nativeStarts']==0 and
                check['totals']['cases']==64 and check['totals']['denied']==21 and
                check['peDenied']==3 and check['rootDenials']==2 and max(check['errors'])<=2e-12 and
                check['model']==s['controller']==digest(pending/'intent.json')==CONTROL and
                all(x['published']['model']==check['lower']==ROUTE and x['published']['step']==219
                    for x in plan['lanes'].values()) and
                plan['training'] is plan['holdout'] is plan['engineRandomnessLocked'] is False
                and plan['updates']==0, 'preflight '+run)
        raw=subprocess.check_output(['sh','verify.sh'],cwd=data,timeout=120)
        r=json.loads(raw)
        require(raw==(data/'receipt.json').read_bytes() and r['status']=='INTENT_DEVELOPMENT_ONLY'
                and r['authorized'] is r['trainingEligible'] is r['trainable'] is False
                and r['updates']==r['trainingDraws']==0, 'primary receipt')
        pids=[]
        for slot in 'ab':
            p=load(data/'run/output'/slot/'observed.json')
            require(p['gone'] and not p['fault'] and p['exit']==0 and p['waitPid']==p['pid'],
                    'incomplete cleanup')
            pids.append(p['pid'])
        return dict(archive=ZIP[run],receipt=sha256(raw).hexdigest(),request=check['request'],workers=pids)


def verify(root):
    require(analysis.DESIGN==release.PLAN and list(release.RUNS)==list(ZIP)==list(analysis.RUNS)
            and digest(root/'image.json')==release.IMAGE and load(root/'image.json')['dda']==release.LIVE
            and digest(root/'pe-projection.json')==release.ROOTS
            and digest(root/'pe-measured.json')==release.MEASURED,'design')
    require({k:sha256(v.encode()).hexdigest() for k,v in release.generate().items()}==
            load(root/'kit.json'),'different release')
    receipts,windows={},[]
    for run,pin in ZIP.items():
        archive=root/('patrol-resume-'+run+'.zip')
        receipts[run]=checked(root,run,archive)
        windows.append(analysis.window(archive,pin,run))
    report=analysis.summary(windows)
    require((root/'report.json').read_bytes()==dump(report),'independent reader')
    games=[g for w in windows for g in w['games']]
    return dict(schema='patrol-resume-check/1', receipts=receipts, status=report['status'],
                counts=report['counts'], report=digest(root/'report.json'), games=len(games),
                appearances=sum(g['calls'] for g in games), samples=sum(g['terminal']['samples'] for g in games),
                deaths=sum(g['terminal']['deaths'] for g in games), error=max(g['error'] for g in games),
                training=False, deployed=False, controller=CONTROL, route=ROUTE, build=release.LIVE)


if __name__=='__main__':
    sys.stdout.buffer.write(dump(verify(Path(sys.argv[1]).resolve())))
