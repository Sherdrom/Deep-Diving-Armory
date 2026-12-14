"""One-time migration and bounded continuous / interrupted comparison."""
from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import alternating as a, league, rollback
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

PLAN = '928053b08ee98da165938385ccddf643ab268515829221c92e01223248df404c'
PROTOCOL = '941bdb0ba4b6562a2db9019bbcd0323ab27cf4179f7f9e3b0a0ad5ceffba7d51'


def sources(raw):
    for key, name in (line.split() for line in raw.decode().splitlines()):
        if digest((Path(__file__).resolve().parents[1]/name).read_bytes()) != key:
            raise ValueError('Changed source: '+name)


def migrate(archive, plan, root):
    """All previous formats are resolved here. Preserve original descriptor bytes and hashes."""
    if digest(archive.read_bytes()) != plan['archive']:
        raise ValueError('Wrong archive')
    root.mkdir()
    with TemporaryDirectory(dir=root.parent) as tmp, ZipFile(archive) as z:
        tmp = Path(tmp)
        sources(z.read('source.sha256'))
        z.extractall(tmp, [n for n in z.namelist() if n.startswith('state/') or n == 'plan.json'])
        old, folder = tmp/'state/league', tmp/'origin'
        folder.mkdir()
        event, head, _ = rollback.validate(tmp/'state', read(tmp/'plan.json'), False)
        if head != read(tmp/'state/current.json') or head != read(tmp/'state/reload.json')['reader']['state']:
            raise ValueError('Predecessor not committed')
        decisions = [read(old/str(i)/'decision.json') for i in range(3)]
        previous = a.prev.lineage(old/'0/runners')[1]
        models = {s: {} for s in a.SIDES}
        fixed = dict(zip(reversed(a.SIDES), decisions[0]['fixed']))
        rejected = {league.RUN: [], league.SEEK: [decisions[0]['rejected']]}
        former = {league.RUN: previous, league.SEEK: None}
        for i, side in enumerate(a.SIDES, 1):
            key = fixed[side]
            a.rg.load(old/'0/fixed', key)
            models[side][key] = read(old/'0/fixed'/key)
            d = decisions[i]
            keys = [d['incumbent'], *rejected[side]]
            if d['candidate']:
                keys.append(d['candidate'])
                if d['promote']:
                    former[side] = d['incumbent']
                else:
                    rejected[side].insert(0, d['candidate'])
            while keys:
                key = keys.pop()
                if key not in models[side]:
                    _, model = a.version(old, side, key)
                    models[side][key] = model
                    if model.get('parent'):
                        keys.append(model['parent'])
        side = event['side']
        if head['pointers'][side] != event['before'][side]:
            former[side] = event['before'][side]
        state = dict(step=0, pointers=head['pointers'], former=former, fixed=fixed,
                     rejected=rejected, models=models)
        league.write(folder, 'current.json', state)
        league.write(folder, 'retired.json', read(tmp/'state/retired.json'))
        league.write(folder, 'origin.json', dict(archive=plan['archive'], event=event, head=head,
                     monitor=read(tmp/'state/decision.json'), decisions=decisions,
                     promotion=read(old/'0/runners/decision.json')))
        return league.publish(root, folder, None)


def run(archive, folder, out):
    jobs = folder/'plan.json'
    if digest(jobs.read_bytes()) != PLAN or digest((folder/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Changed experiment')
    plan = read(jobs)
    sources((folder/'source.sha256').read_bytes())
    out.mkdir()
    main, replay = out/'continuous', out/'resumed'
    initial = migrate(archive, plan, main)
    copytree(main, replay)
    retired = league.restore(main)[1]
    for job in plan['jobs']:
        retired = league.extend(retired, job['graphs'])
    reference = out/'reference.json'

    def spawn(name, root, head, count):
        sources((folder/'source.sha256').read_bytes())
        cmd = [sys.executable, '-B', '-m', 'harness.league', str(root), '--head', head]
        if count:
            cmd += ['--jobs', str(jobs), '--digest', PLAN, '--limit', str(count)]
            if root == replay:
                cmd += ['--reference', str(reference)]
        proof = json.loads(subprocess.check_output(cmd))
        league.write(out, name+'.json', proof)
        return proof

    limit = len(plan['jobs'])
    whole = spawn('main', main, initial, limit)
    league.write(out, 'reference.json', whole['completed'])
    first = spawn('first', replay, initial, limit//2)
    second = spawn('second', replay, first['head'], limit-limit//2)
    ready = spawn('ready', main, whole['head'], 0)
    if (first['pid'] == second['pid'] or whole['completed'] != first['completed']+second['completed']
            or ready['next'] != second['next'] or a.hashes(main) != a.hashes(replay)):
        raise ValueError('Divergent recovery')
    return dict(head=ready['head'], next=ready['next'], steps=limit, status='limit')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('archive', 'folder', 'out'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(encode(run(args.archive, args.folder, args.out)).decode(), end='')
