"""Local, foreground dispatcher for bounded training runs."""
import argparse
import os
from pathlib import Path
import re
import signal
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from controller import Dispatcher, control, digest, encode, read, require, save, summary
import pairs
from pool import resident_check, topology

RUNS = pairs.ARCH/'scheduler'


def plan(name, pin, batches, seconds):
    require(type(batches) is int and batches > 0 and type(seconds) is int and seconds > 0,
            'positive budget required')
    return dict(schema='bounded-pairs/1', parent=pairs.reference(name, pin),
                code=pairs.source_pin(), algorithm='132-V', scenario=27255,
                backend='validation135', topology=topology('duo', True), batches=batches,
                seconds=seconds, maxGames=2*batches, maxUpdates=batches,
                retries=0, promotion=False, deployment=False)


def sha_arg(text):
    if not re.fullmatch('[a-f0-9]{64}', text):
        raise argparse.ArgumentTypeError('expected SHA-256')
    return text


def run(args):
    p = read(args.file, args.sha)
    root = p['parent']
    if p['schema'] == 'bounded-resident/1':
        import series
        expected = series.plan(root['file'], root['pin'], p['pairBatches'], p['seconds'])
        backend = series.Training(p, args.grant)
    else:
        expected = plan(root['file'], root['pin'], p['batches'], p['seconds'])
        backend = pairs.Training(p, args.grant)
    require(encode(expected) == encode(p), 'plan mismatch')
    dispatcher = Dispatcher(RUNS, p, backend, wait_paused=True)
    if not dispatcher.file.exists():
        backend.authorize()  # No run directories or approvals on a rejected first start.
    else:
        state = read(dispatcher.file)
        require(state.get('grant') == args.grant, 'grant changed across runs')

    def stop(signum, frame):
        dispatcher.interrupted = True
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, stop)
    try:
        data = summary(dispatcher.drive())
    finally:
        if hasattr(backend, 'close'):
            backend.close()
    data['mode'] = 'TRAINING'
    if data['seconds'] > 0:
        data['acceptedPerHour'] = 3600*data['accepted']/data['seconds']
        data['validPerHour'] = 3600*data['valid']/data['seconds']
    return data


def replay():
    name, pin = pairs.HISTORY[0]
    p = dict(schema='historical-pairs/1', parent=pairs.reference('finished-'+name+'.json', pin),
             seconds=1800, batches=len(pairs.HISTORY)-1)
    with tempfile.TemporaryDirectory() as tmp:
        result = Dispatcher(Path(tmp), p, pairs.Replay()).drive()
        require(result['phase'] == 'COMPLETE', 'incomplete replay')
        data = summary(result)
        data['verifiedPriorUpdates'] = data.pop('updates')
        data.update(mode='READ_ONLY_REPLAY', updates=0, launches=0)
        return data


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site,
            'use python3 -I -B -S')
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='action', required=True)
    draft = sub.add_parser('plan', help='write an unsigned plan outside the repository')
    draft.add_argument('parent', help='name of an archived finished-…json')
    draft.add_argument('pin', type=sha_arg)
    draft.add_argument('--batches', type=int, required=True)
    draft.add_argument('--resident', action='store_true',
                       help='two games per worker, two consecutive pair updates per wave')
    draft.add_argument('--seconds', type=int, required=True)
    draft.add_argument('--out', type=Path, required=True)
    start = sub.add_parser('run', help='start or resume one independently approved plan')
    start.add_argument('file', type=Path)
    start.add_argument('sha', type=sha_arg)
    start.add_argument('grant', type=sha_arg)
    for action in ('status', 'pause', 'resume', 'stop'):
        sub.add_parser(action).add_argument('sha', type=sha_arg)
    sub.add_parser('replay', help='recheck 139→142 without starting native workers')
    sub.add_parser('resident-check').add_argument('bench2', type=Path)
    args = cli.parse_args()
    if args.action == 'plan':
        require(HERE.parents[2] not in args.out.resolve().parents, 'keep the plan outside Git')
        if args.resident:
            import series
            p = series.plan(args.parent, args.pin, args.batches, args.seconds)
        else:
            p = plan(args.parent, args.pin, args.batches, args.seconds)
        save(args.out, p)
        data = dict(status='UNAPPROVED', plan=digest(encode(p)), file=str(args.out))
    elif args.action == 'run':
        data = run(args)
    elif args.action == 'replay':
        data = replay()
    elif args.action == 'resident-check':
        data = resident_check(args.bench2.resolve())
    else:
        folder = RUNS/args.sha
        data = summary(read(folder/'state.json'))
        if args.action != 'status':
            control(folder, args.action)
        data['pauseRequested'] = (folder/'pause').exists()
        data['stopRequested'] = (folder/'stop').exists()
    sys.stdout.buffer.write(encode(data))
    return int(data.get('phase') in ('FAILED','UNCERTAIN'))


if __name__ == '__main__':
    sys.exit(main())
