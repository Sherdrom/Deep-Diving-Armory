"""Private projection of the signed two-process collector. No grant creation or engine dispatch."""
import json
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from policy import G, SCHEMA, SLOT, adapter, inputs, need, sha

BASE=G/'intent_control'
IMAGE='39920ce7468d85bd0a4e6dcdf7d8fcdd7590437d41c0f9077b9a87c013bfac6e'
LIVE='be6cd3031e7d81b9fc7175fe7f0dc2c42647b63f9971e1daa446a6f297a7d29a'
MODULE='80798bf4-f8f0-42d8-aed2-cea934106874'
MEASURED='2348e8f1ec5f86a32dd4bb6384138e9cc02bdc82ea90ae6f744b274c69be773d'
ROOTS='66c216bfa42e77685123ca6e654b70f8c98e325f473bff34e6276db8caa32864'


def change(file, *pairs):
    once=adapter()['once']
    text=(BASE/file).read_text()
    for a,b in pairs:
        text=once(text,a,b)
    return text


def spec():
    text=change('intent_spec.py',
        ('956a32a9d2efe200ba7038ba28f1fc6f7fcfc74d8d400d48e5c5f55406e027c0',LIVE),
        ('e404efb859b7e92bc8b81b51be934e1a5b575bf03b5272e8508446189e9b5c73',IMAGE),
        ('c886cc18-0e94-4a45-9f0b-2ab380ca65a7',MODULE),
        ('6b4b09a71f3ff6d0c1ab8a0e95d556914cece550b14a038b7f4fdbf945f00ba2',ROOTS),
        ("TAG = 'patrol-intent'", "TAG = 'patrol-stability'"),
        ("PREFIX = 'ict'", "PREFIX = 'ist'\nMATRIX = "+repr(json.loads((HERE/'matrix.json').read_bytes()))+
         "\nSTABILITY = "+repr(sha((HERE/'PLAN.md').read_bytes()))),
        ('roots=ROOTS)', "roots=ROOTS, stability=STABILITY, guarded=active, other='open')"),
        ("    need(e['collector']", """    row=MATRIX[e['run']]
    need(e['study']['guarded']==row['guarded'] and e['seeds']==row['seeds'], 'lane or seed order')
    need(e['collector']"""),
        ('old = openings.registered(registry, seeds, engine, template)',"""
    if seeds == [210058,210398]:
        from head import digest
        need(digest(registry)=='adb035cd65b06b77485749b8de122ec1c41d699683b0207dd4e9a537bbc09251',
             'W1 development list')
        old=[]
        for item in registry['openings']:
            f=item['fixture']
            path='LocalMods/Deep-Diving-Armory/sub/'+f['layout']+'.sub'
            name='dda-duty-'+str(item['seed'])
            job=dict(template, **item, opening=name, rooms=[f['home'],f['home'],f['target']],
                     geometry='{layout}:{home}:{target}'.format(**f),
                     start=dict(template['start'],sub_path=path,level_seed=name))
            need(engine[path]==job['sub'] and exact_job(dict(job,build=LIVE)), 'W1 template drift')
            old.append(job)
    else:
        old = openings.registered(registry, seeds, engine, template)""".strip('\n').lstrip()),
        ("    return job['build'] == LIVE", """    from head import digest
    extra={210058:'a649e716a54c76253acea21cbf29fc65ef2d0f4d01850506255dffccedbc7bd7',
           210398:'62f043c5a4cb9121319c5c5d6449c7151b15df0cfcccbe31034065effe9723c9'}
    if job['seed'] in extra:
        return (job['build']==LIVE and digest(dict(job,build=BASELINE,episode=None))==extra[job['seed']])
    return job['build'] == LIVE"""))
    return text


def driver():
    extra=tuple('intent_stability/'+name for name in
                ('PLAN.md','matrix.json','dependencies.json','frozen.py','policy.py','checks.py'))
    return change('window.py',
        ('ROOT = HERE.parent','ROOT = Path.cwd()'),
        ('    for file in files:\n        p = ROOT/file',"""    for file in files+"""+repr(extra)+""":
        p = ROOT/file
        if file.startswith('intent_control/') and (HERE/p.name).is_file():
            p = HERE/p.name"""),
        ('    return dict(base=collect.sources()',"""    need(pins['intent_stability/PLAN.md']==gate.STABILITY,'study plan')
    return dict(base=collect.sources()"""),
        ('class Window(collect.Window):',"""def registry(name):
    if gate.MATRIX[name]['seeds']==list(up.openings.W):
        return up.historical()
    path=ROOT/'eval_splits/openings-01.json'
    need(base.pin(path)=='9a05ac0f36d012758c842a3604cae43cdf53a3eb6012ec50b15a4d650386e549','W1 file')
    return json.loads(path.read_bytes())


class Window(collect.Window):"""),
        ('registry=up.historical(),seeds=list(up.openings.W)',
         "registry=registry(name),seeds=gate.MATRIX[name]['seeds']"),
        ("up.historical(),'historical layouts'", "registry(e['run']),'historical layouts'"))


def generate():
    import checks
    inputs()
    return {
        'window.py':driver(),
        'intent_spec.py':spec(),
        'fieldmeta.py':change('fieldmeta.py',
            ("HERE.parent/'intent_port/build.py'","Path.cwd()/'intent_port/build.py'"),
            ('942f7a8e7d1f987d316a70f858abdd98fd64d1d26b7725f222da89721b8fe9b6',MEASURED),
            ('6b4b09a71f3ff6d0c1ab8a0e95d556914cece550b14a038b7f4fdbf945f00ba2',ROOTS)),
        'Fields.cs':(BASE/'Fields.cs').read_text(),
        'GateHost.cs':change('GateHost.cs', ('dda.patrol.intent.live/1',SLOT),
                             ('? "active" : "shadow"','? "guarded" : "open"')),
        'verify_gate.py':checks.reader(change,SCHEMA),
        'preflight.py':checks.preflight(change),
    }


def issue(folder):
    files=generate()
    for name,code in files.items():
        if name.endswith('.py'):
            compile(code,name,'exec')
    need(folder.resolve()==folder and folder.parent.parent==Path('/private/tmp') and
         not folder.parent.stat().st_mode&0o077 and folder.parent.stat().st_uid==os.getuid(),'kit root')
    if not folder.exists():
        folder.mkdir(mode=0o700)
        for name,source in files.items():
            (folder/name).write_bytes(source.encode())
    need({p.name:p.read_bytes() for p in folder.iterdir() if not p.is_symlink()}==
         {k:v.encode() for k,v in files.items()} and len(list(folder.iterdir()))==len(files),'kit drift')
    print(json.dumps({name:sha(source.encode()) for name,source in files.items()},sort_keys=True))


if __name__=='__main__':
    issue(Path(sys.argv[1]))
