"""Paired native A/B benchmark for Wave 1 N6–N7 Outpost Squad (1 Elite + 2 Ordinary vs Attacker) using production DLL."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import tempfile
import time
from xml.etree import ElementTree as ET

from stage import DLL, GAME, HERE, MOD, PLAYER, SETTINGS, check, clone, sha
from evaluate import OPENINGS, SEEDS, stop

TACTICS = ('ordDelivered', 'grenadeFlees', 'sidearmSwaps', 'coverDucks', 'doubleStack', 'doorCloses', 'hitTurns',
           'buddyDown', 'sensoryEvades', 'sniperOverwatch', 'suppressShots', 'antiStacks', 'grenadeStaggers',
           'flashBreaches', 'syncBreaches', 'selfHeals', 'scavenges')
OUTPOST_MAPS = ('deep_close_combat_4', 'deep_close_combat_3', 'deep_meet_on_the_battleground')


def compile_outpost_probe(tmp):
    sdk = subprocess.check_output(['dotnet', '--list-sdks'], text=True).splitlines()[-1]
    csc = Path(sdk.split('[')[1].rstrip(']')) / sdk.split()[0] / 'Roslyn/bincore/csc.dll'
    refs = list((Path.home() / '.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    refs += [GAME / (x + '.dll') for x in ('DedicatedServer', 'BarotraumaCore', 'Farseer.NetStandard', 'XNATypes', 'Lidgren.NetStandard')]
    subprocess.run(['dotnet', csc, '-nologo', '-noconfig', '-nostdlib+', '-langversion:latest', '-optimize+',
                    '-target:exe', '-out:Probe.dll', *['-r:' + str(p) for p in refs], HERE / 'OutpostProbe.cs'],
                   check=True, cwd=tmp)
    subprocess.run(['clang', '-arch', 'x86_64', '-O2', HERE / 'host.c', '-o', 'Probe'], cwd=tmp, check=True)
    deps = json.loads((GAME / 'DedicatedServer.deps.json').read_bytes())
    target = deps['targets'][deps['runtimeTarget']['name']]
    version = next(k.split('/')[1] for k in target if k.startswith('DedicatedServer/'))
    target['Probe/1.0.0'] = {'dependencies': {'DedicatedServer': version}, 'runtime': {'Probe.dll': {}}}
    deps['libraries']['Probe/1.0.0'] = {'type': 'project', 'serviceable': False, 'sha512': ''}
    (tmp / 'Probe.deps.json').write_text(json.dumps(deps))
    shutil.copyfile(GAME / 'DedicatedServer.runtimeconfig.json', tmp / 'Probe.runtimeconfig.json')
    return version


def prepare_prod(work, dll, jobs):
    game = work / 'game'
    home = work / 'home'
    home.mkdir(parents=True)
    (work / 'tmp').mkdir()
    clone([p for p in GAME.iterdir() if p.name in ('Content', 'Data', 'DLC', 'Submarines', 'creature_metrics.xml', 'hintmanager.xml')
           or p.is_file() and p.suffix in ('.dll', '.dylib', '.config', '.json') and not p.name.startswith('Barotrauma.')], game)
    clone(work.parent.glob('Probe*'), game)
    config = ET.parse(GAME / 'config_player.xml')
    config.getroot().attrib.update(savepath='../home/saves', savedebugconsolelogs='false', senduserstatistics='false')
    packages = config.find('.//regularpackages')
    for node in list(packages):
        src = (GAME / node.get('path')).resolve().parent
        if src.name == 'BarotraumaMCP':
            packages.remove(node)
            continue
        name = {'2559634234': 'LuaCsForBarotrauma', '3827696145': 'GunsmithFramework',
                '3413495302': 'Press-R-to-Reload'}.get(src.name, src.name)
        clone([f for f in src.iterdir() if (not f.name.startswith('.') or f.name == '.Test') and
               f.name not in ('research', 'Source', 'docs', 'Docs', 'CsProjectSource', 'LocalMods', 'logs')], game / 'LocalMods' / name)
        node.set('path', 'LocalMods/' + name + '/filelist.xml')
    config.write(game / 'config_player.xml', encoding='utf-8')
    settings = ET.parse(GAME / 'serversettings.xml')
    attr = settings.getroot().attrib
    for key in list(attr):
        if key.lower() in {k.lower() for k in SETTINGS} | {'password'}:
            del attr[key]
    import secrets
    attr.update(SETTINGS, password=secrets.token_hex(32))
    settings.write(game / 'serversettings.xml', encoding='utf-8')
    dest = game / 'LocalMods' / MOD.name / DLL
    shutil.copyfile(dll, dest)
    (game / 'jobs.json').write_text(json.dumps(dict(jobs=jobs, dll=sha(dll))))
    policy = f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{game}/Probe"))
(deny file-write*)
(allow file-write* (subpath "{work}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "{GAME}") (subpath "{PLAYER}") (subpath "{Path.home()}/Library/Application Support/Deep-Diving-Armory/ResearchArchives"))
'''
    (work / 'policy.sb').write_text(policy)
    env = {k: str(home) for k in ('HOME', 'CFFIXED_USER_HOME', 'DOTNET_CLI_HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME')}
    env.update(TMPDIR=str(work / 'tmp') + '/', MONOMOD_HelperDropPath=str(work / 'tmp'), BAROTRAUMA_GAME_DIR=str(game),
               DOTNET_EnableDiagnostics='0', DOTNET_CLI_TELEMETRY_OPTOUT='1', PATH='/usr/bin:/bin', LANG='en_US.UTF-8')
    return dict(args=['/usr/bin/sandbox-exec', '-f', work / 'policy.sb', game / 'Probe'], env=env, cwd=game)


def run_batch(tmp, plans, timeout):
    instances = []
    try:
        for i, (dll, jobs) in enumerate(plans):
            work = tmp / f'w{i}'
            options = prepare_prod(work, dll, jobs)
            with (work / 'server.log').open('wb') as log:
                p = subprocess.Popen(**options, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, start_new_session=True)
            now = time.monotonic()
            instances.append(dict(p=p, start=now, work=work, jobs=jobs, deadline=now + 150, n=-1))
            print('worker', i, 'pid', p.pid, len(jobs), 'games', flush=True)
        remaining = len(instances)
        while remaining:
            for i, w in enumerate(instances):
                if 'elapsed' in w:
                    continue
                game = w['work'] / 'game'
                p = w['p']
                if (game / 'ready').exists() and w['n'] < 0:
                    w.update(n=0, deadline=time.monotonic() + timeout)
                path = game / 'results.jsonl'
                if path.exists():
                    with path.open('rb') as f:
                        f.seek(w.get('offset', 0))
                        for line in f:
                            if not line.endswith(b'\n'):
                                break
                            row = json.loads(line)
                            w.setdefault('rows', []).append(row)
                            w.update(n=w['n'] + 1, offset=w.get('offset', 0) + len(line), deadline=time.monotonic() + timeout)
                            nf = row['neural']
                            print(i, w['n'], row['job']['arm'], row['job']['map'], row['job']['seed'],
                                  row['outcome'], f"{row['seconds']:.1f}s",
                                  f"alive={row['defendersAlive']}/3",
                                  f"ordRep={nf.get('ordReports','0')}",
                                  f"cmd=({nf.get('cmdHold','0')},{nf.get('cmdPush','0')},{nf.get('cmdConverge','0')},{nf.get('cmdOverwatch','0')})",
                                  flush=True)
                if p.poll() is not None:
                    if p.returncode != 0 or w['n'] != len(w['jobs']):
                        raise RuntimeError(f"worker {i} exited {p.returncode} after {w['n']} games\n" +
                                           (w['work'] / 'server.log').read_text(errors='replace')[-3200:])
                    w['elapsed'] = time.monotonic() - w['start']
                    remaining -= 1
                elif time.monotonic() > w['deadline']:
                    raise TimeoutError(f"worker {i} timed out")
            time.sleep(.1)
    finally:
        for w in instances:
            stop(w['p'])
    return [r for w in instances for r in w['rows']]


def summarize(rows):
    wins = [r for r in rows if r['win']]
    n = len(rows)
    def nsum(k):
        return sum(int(r['neural'].get(k, 0)) for r in rows)
    return dict(
        games=n, wins=len(wins), winRate=len(wins) / n,
        meanRepelSeconds=sum(r['seconds'] for r in wins) / len(wins) if wins else None,
        meanSurvivors=sum(r['defendersAlive'] for r in rows) / n,
        eliteSurvivalRate=sum(r['eliteAlive'] for r in rows) / n,
        eliteAwayRate=sum(r['eliteAwayFrames'] for r in rows) / max(1, sum(r['frames'] for r in rows)),
        ordAwayRate=sum(r['ordAwayFrames'] for r in rows) / max(1, sum(r['frames'] for r in rows)),
        sameRoomRate=sum(r['sameRoomFrames'] for r in rows) / max(1, sum(r['frames'] for r in rows)),
        outcomes=dict(Counter(r['outcome'] for r in rows)),
        inferences=nsum('inferences'), safetyYield=nsum('sameFrameSafetyYield'),
        blockedReplans=nsum('blockedReplans'), ordReports=nsum('ordReports'),
        **{key: sum(int(r['neural'][key]) for r in rows) for key in TACTICS},
        cmdHold=nsum('cmdHold'), cmdPush=nsum('cmdPush'), cmdConverge=nsum('cmdConverge'), cmdOverwatch=nsum('cmdOverwatch'),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--maps', nargs='+', default=list(OUTPOST_MAPS))
    p.add_argument('--seeds', nargs='+', type=int, default=[27255, 27256, 27257, 27258, 27259, 27260])
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--out', type=Path, default=HERE.parent / 'runs/native_outpost_n67_ab.json')
    args = p.parse_args()
    dll = MOD / DLL
    check(dll.is_file(), 'missing production Server DLL')
    jobs = []
    for name in args.maps:
        choices = OPENINGS[name]
        for seed in args.seeds:
            home, target = choices[(seed - SEEDS[0]) % len(choices)]
            side = random.Random(seed).choice([-1, 1])
            for arm in ('neural', 'rule'):
                jobs.append(dict(map=name, seed=seed, home=home, target=target, side=side, mixed=seed % 2 == 0, arm=arm))
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='dda-outpost-') as folder:
        tmp = Path(folder).resolve()
        version = compile_outpost_probe(tmp)
        n = min(len(jobs), args.workers)
        plans = [(dll, jobs[i::n]) for i in range(n)]
        rows = run_batch(tmp, plans, 90)
    elapsed = time.monotonic() - start
    grouped = defaultdict(list)
    for r in rows:
        grouped[r['job']['arm'], r['job']['map']].append(r)
        grouped[r['job']['arm'], 'total'].append(r)
    summary = {arm: {m: summarize(grouped[arm, m]) for m in [*args.maps, 'total']} for arm in ('neural', 'rule')}
    for r in rows:
        nf = r['neural']
        check(nf['mode'] == ('on' if r['job']['arm'] == 'neural' else 'off'), 'unexpected neural mode')
        check(nf['sector'] == 'loaded+cmd', 'missing sector or command model')
    neural = summary['neural']['total']
    check(neural['inferences'] > 0, 'no N6-N7 inference')
    check(neural['cmdHold'] + neural['cmdPush'] + neural['cmdConverge'] + neural['cmdOverwatch'] > 0, 'no squad orders')
    check(summary['rule']['total']['inferences'] == 0, 'rule inference leakage')
    result = dict(engine=version, dll=sha(dll), maps=args.maps, seeds=args.seeds, games=len(rows),
                  wall=elapsed, gamesPerHour=3600 * len(rows) / elapsed, summary=summary, rows=rows)
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print('\n=== OUTPOST SQUAD NATIVE A/B SUMMARY ===')
    for arm in ('neural', 'rule'):
        t = summary[arm]['total']
        repel = f"{t['meanRepelSeconds']:.1f}s" if t['wins'] else "n/a"
        print(f"{arm:8s} | wins={t['wins']:2d}/{t['games']} ({t['winRate']*100:5.1f}%) | repel={repel} | surv={t['meanSurvivors']:.2f}/3 | eliteAway={t['eliteAwayRate']*100:4.1f}% | ordAway={t['ordAwayRate']*100:4.1f}% | sameR={t['sameRoomRate']*100:4.1f}% | ordRep={t['ordReports']} | cmd=({t['cmdHold']},{t['cmdPush']},{t['cmdConverge']},{t['cmdOverwatch']}) | safetyYield={t['safetyYield']}")
        print('  ', ' '.join(f'{k}={t[k]}' for k in ('inferences', *TACTICS)))
    print('Known contract map missing prefab ammoreload_machine:', sum(r['missingItem'] for r in rows))
    for m in args.maps:
        print(f"  [{m}]")
        for arm in ('neural', 'rule'):
            t = summary[arm][m]
            rsec = f"{t['meanRepelSeconds']:.1f}s" if t['meanRepelSeconds'] else "n/a"
            print(f"    {arm:8s}: {t['wins']}/{t['games']} ({t['winRate']*100:5.1f}%) repel={rsec} surv={t['meanSurvivors']:.2f}/3 ordRep={t['ordReports']} cmd=({t['cmdHold']},{t['cmdPush']},{t['cmdConverge']},{t['cmdOverwatch']})")


if __name__ == '__main__':
    main()
