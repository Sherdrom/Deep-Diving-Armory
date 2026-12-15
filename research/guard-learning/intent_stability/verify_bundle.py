"""Read-only recheck. Only run the sealed readers of the five exact local evidence files."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit
import frozen
import layout
import policy
import switches
from audit import require, dump

CONTROL = '9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'
ROUTE = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
WINDOWS = {
    'ist179e541e5d81': 'ae648746fbc0bef0f3fe0272aab547c0acc189465d0646d46783599787257880',
    'ist233782ab70d2': '179d7a9d9870c8f49ca8da0d45a9c63ee957998a586f4044ec6598872dc5ee1e',
    'ist39b1a2a1e6a3': 'b4675132880762785a82450ba26defbdedbf48de0d78ffe98acdefac30eb0bfc',
    'ist9be03dc47c97': 'c632fb73cf01854d0751de2824781a4f6da669f255c6a49ee24aaf105ba3dd24',
    'istef5f72e01c1a': 'b11689580dbf7fc13724c5b80f122a1588dee62234a2c371783e5e13098d0507',
}
STOP = 'ist39b1a2a1e6a3'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def inventory(root):
    files = {}
    for path in root.rglob('*'):
        require(not path.is_symlink(), 'link in evidence')
        if path.is_file() and path != root/'SHA256SUMS':
            files[path.relative_to(root).as_posix()] = digest(path)
    lines = (root/'SHA256SUMS').read_text().splitlines()
    manifest = {name:pin for pin,name in (line.split('  ',1) for line in lines)}
    require(len(manifest) == len(lines) and manifest == files, 'window inventory')


def check_release(data):
    policy.inputs()
    require(digest(data/'image.json') == frozen.IMAGE and load(data/'image.json')['dda'] == frozen.LIVE
            and digest(data/'pe-measured.json') == frozen.MEASURED
            and digest(data/'pe-projection.json') == frozen.ROOTS, 'build identity')
    require(digest(HERE.parent/'eval_splits/openings-02.json') == layout.FILE, 'second registry')
    for name, generate in [('kit', frozen.generate), ('layout', layout.generate)]:
        projection = {p:policy.sha(text.encode()) for p,text in generate().items()}
        require(projection == load(data/(name+'.json')), 'different projection '+name)


def check_window(data, run, path, pin):
    stopped = run == STOP
    spec = (layout.RUNS if run in layout.RUNS else audit.MATRIX)[run]
    require(digest(path) == pin, 'window pin '+run)
    with TemporaryDirectory(prefix='intent-stability-check-') as folder:
        with ZipFile(path) as archive:
            names = archive.namelist()
            require(len(set(names)) == len(names) and all(n.startswith('evidence/') and
                    '..' not in Path(n).parts for n in names), 'archive paths')
            archive.extractall(folder)
        root = Path(folder)/'evidence'
        inventory(root)
        pending = root/'run/pending'
        check = load(data/'preflight'/(run+'.json'))
        release = load(pending/'eval.json')
        s = release['study']
        pins = load(pending/'observation.json')['api']['trial']['sources']['control']
        projection = load(data/('layout.json' if run in layout.RUNS else 'kit.json'))
        for name, value in projection.items():
            require(pins['intent_control/'+name] == value, 'sealed projection '+name)
        for name, value in pins.items():
            if name.startswith(('intent_stability/', 'eval_splits/')):
                require(digest(HERE.parent/name) == value, 'sealed source '+name)
        require(check['model'] == s['controller'] == CONTROL and check['lower'] == ROUTE and
                all(lane['published']['model'] == ROUTE and lane['published']['step'] == 219
                    for lane in release['lanes'].values()) and
                s['build'] == frozen.LIVE and s['image'] == frozen.IMAGE and
                s['stability'] == (layout.PLAN if run in layout.RUNS else audit.DESIGN) and
                s['age'] == 60 and s['perRank'] == 1 and
                release['run'] == run and release['seeds'] == spec['seeds'] and
                check['study'] == s['guarded'] == spec['guarded'] and
                check['request'] == digest(pending/'request.json') and check['nativeStarts'] == 0 and
                digest(pending/'intent.json') == CONTROL and digest(pending/'image.json') == frozen.IMAGE and
                check['fields'] == frozen.MEASURED and s['roots'] == check['roots'] == frozen.ROOTS and
                check['totals']['cases'] == 28 and check['totals']['denied'] == 19 and
                check.get('scopeDenied', 0) == (9 if run in layout.RUNS else 0) and
                release['training'] is release['holdout'] is release['engineRandomnessLocked'] is False
                and release['updates'] == 0, 'preflight binding '+run)
        command, file = ('verify-stop.sh','stop.json') if stopped else ('verify.sh','receipt.json')
        answer = subprocess.check_output(['sh',command],cwd=root,timeout=120)
        require(answer == (root/file).read_bytes(), 'receipt mismatch '+run)
        record = json.loads(answer)
        if stopped:
            require(record['status'] == 'STOP' and record['accepted'] == 0 and
                    record['results'] is None and record['failure'] == 'observation scope',
                    'old rejection changed')
        else:
            require(record['status'] == 'INTENT_DEVELOPMENT_ONLY' and
                    record['authorized'] is record['trainable'] is record['trainingEligible'] is False
                    and record['updates'] == record['trainingDraws'] == 0, 'not evaluation only')
        workers = []
        for slot in 'ab':
            monitor = load(root/'run/output'/slot/'observed.json')
            require(monitor['gone'] and not monitor['fault'] and monitor['exit'] == 0 and
                    monitor['waitPid'] == monitor['pid'], 'process not reaped')
            workers.append(monitor['pid'])
        return dict(status=record['status'], archive=pin, receipt=policy.sha(answer),
                    request=check['request'], workers=workers)


def verify(data):
    check_release(data)
    require([name for name in WINDOWS if name != STOP] == [name for name,_ in audit.ACCEPTED],
            'study order')
    receipts, paths = {}, []
    for run, pin in WINDOWS.items():
        path = data/('patrol-stability-'+('stop-' if run == STOP else '')+run+'.zip')
        receipts[run] = check_window(data,run,path,pin)
        if run != STOP:
            paths.append((path,pin))
    report = audit.report(paths)
    require(dump(report) == (data/'report.json').read_bytes(), 'independent event replay')
    linked = switches.analyze(data,report)
    require(dump(linked) == (data/'switches.json').read_bytes(), 'switch replay')
    return dict(schema='patrol-stability-receipt/1', windows=receipts,
                original=report['original'], w1=report['w1'], combinedDescriptive=report['descriptive'],
                afterVeto=linked['counts']['guarded']['afterVeto'],
                accepted=16, excluded=4, unstarted=4, training=False, deployed=False,
                controller=CONTROL, route=ROUTE, image=frozen.LIVE,
                report=digest(data/'report.json'), switches=digest(data/'switches.json'))


if __name__ == '__main__':
    sys.stdout.buffer.write(dump(verify(Path(sys.argv[1]).resolve())))
