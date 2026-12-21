"""5v5 Combined-Arms Neural Arena benchmark + hot-reload weights + trajectory collector."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import time
from xml.etree import ElementTree as ET

from stage import DLL, GAME, HERE, MOD, PLAYER, SETTINGS, check, clone, compile_probe, sha
from evaluate import OPENINGS, SEEDS, stop

ARENA_MAPS = ('deep_close_combat_4', 'deep_frozen_armory', 'deep_meet_on_the_battleground')
LARGE_MAP_FRAMES = {'deep_meet_on_the_battleground': 10800}
TACTICS = ('ordDelivered', 'grenadeFlees', 'sidearmSwaps', 'coverDucks', 'doubleStack', 'doorCloses', 'hitTurns',
           'buddyDown', 'sensoryEvades', 'sniperOverwatch', 'suppressShots', 'antiStacks', 'grenadeStaggers',
           'flashBreaches', 'syncBreaches', 'selfHeals', 'scavenges', 'hazardSeals', 'bloodRushes', 'lastStands', 'callouts',
           'combatHoldFrames', 'combatPushFrames', 'combatStopFrames', 'combatDec', 'combatFrag', 'combatSmoke', 'combatCover', 'neuralBreach',
           'switchDec', 'reloadDec', 'meleeDec', 'switchDone', 'reloadDone', 'meleeDone', 'throwDone',
           'switchAbort', 'meleeAbort', 'nativeSwaps', 'nativeReloads', 'nativeSwings')


def compile_arena_probe(tmp):
    return compile_probe(tmp, HERE / 'ArenaProbe.cs')


def prepare_arena(work, dll, jobs, weight_files):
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
    # Stage hot-reloadable weight files inside the worker sandbox.
    wdir = game / 'weights'
    wdir.mkdir(exist_ok=True)
    staged = {}
    for key, src in weight_files.items():
        if src is not None:
            dst = wdir / f'{key}.json'
            shutil.copyfile(src, dst)
            staged[key] = str(dst)
    rewritten = []
    for j in jobs:
        j2 = dict(j)
        for k in ('team0G1', 'team0Cmd', 'team0G2', 'team0Combat', 'team0Tactics', 'team1G1', 'team1SectorG1', 'team1Cmd', 'team1G2', 'team1Combat', 'team1Tactics'):
            if j2.get(k) in staged:
                j2[k] = staged[j2[k]]
        rewritten.append(j2)
    (game / 'jobs.json').write_text(json.dumps(dict(jobs=rewritten, dll=sha(dll))))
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


def run_batch(tmp, plans, weight_files, timeout):
    instances = []
    try:
        for i, (dll, jobs) in enumerate(plans):
            work = tmp / f'w{i}'
            options = prepare_arena(work, dll, jobs, weight_files)
            with (work / 'server.log').open('wb') as log:
                p = subprocess.Popen(**options, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, start_new_session=True)
            now = time.monotonic()
            instances.append(dict(p=p, start=now, work=work, jobs=jobs, deadline=now + 180, n=-1))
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
                            n0, n1 = row['neural0'], row['neural1']
                            print(i, w['n'], row['job']['arm'], row['job']['map'], row['job']['seed'],
                                  f"{row['job']['team0Faction']}v{row['job']['team1Faction']}",
                                  f"win={row['winner']}", f"{row['seconds']:.1f}s",
                                  f"alive={row['alive0']}:{row['alive1']}",
                                  f"inf=({n0.get('inferences','0')},{n1.get('inferences','0')})",
                                  f"cmd0=({n0.get('cmdHold','0')},{n0.get('cmdPush','0')},{n0.get('cmdConverge','0')},{n0.get('cmdOverwatch','0')})",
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
        trajs = []
        for w in instances:
            tp = w['work'] / 'game' / 'trajectories.jsonl'
            if tp.exists():
                trajs.extend(tp.read_text().splitlines())
    finally:
        for w in instances:
            stop(w['p'])
    return [r for w in instances for r in w['rows']], trajs


def summarize(rows):
    n = len(rows)
    def nsum(side, k):
        return sum(int(r[side].get(k, 0)) for r in rows)
    t0_wins = [r for r in rows if r['winner'] == 'team0']
    t1_wins = [r for r in rows if r['winner'] == 'team1']
    return dict(
        games=n,
        team0Wins=len(t0_wins), team1Wins=len(t1_wins), timeouts=n - len(t0_wins) - len(t1_wins),
        meanSeconds=sum(r['seconds'] for r in rows) / n,
        meanAlive0=sum(r['alive0'] for r in rows) / n,
        meanAlive1=sum(r['alive1'] for r in rows) / n,
        inf0=nsum('neural0', 'inferences'), inf1=nsum('neural1', 'inferences'),
        cmd0=[nsum('neural0', k) for k in ('cmdHold', 'cmdPush', 'cmdConverge', 'cmdOverwatch')],
        tactics0={k: nsum('neural0', k) for k in TACTICS},
        tactics1={k: nsum('neural1', k) for k in TACTICS},
        safetyYield=nsum('neural0', 'sameFrameSafetyYield') + nsum('neural1', 'sameFrameSafetyYield'),
    )


def paired_jobs(jobs, weight_files, baseline):
    """Compare the two stacks and swap just one side at a time on identical starts."""
    if set(baseline) != set(weight_files) or not all(weight_files.values()) or not all(baseline.values()):
        raise ValueError("paired gate requires both complete weight sets")
    weight_files.update({"old_" + k: Path(v) for k, v in baseline.items()})
    paired = []
    for job in jobs:
        variants = (("mirror", ()), ("parent", (0, 1)), ("defender", (1,)), ("attacker", (0,))) \
            if job["arm"] == "mirror" else (("vs-rule", (1,)), ("parent-rule", (0, 1)))
        for arm, old_sides in variants:
            row = dict(job, arm=arm)
            for key, value in job.items():
                if key.startswith("team") and value and isinstance(value, str) and value in weight_files:
                    if int(key[4]) in old_sides:
                        row[key] = "old_" + value
            paired.append(row)
    return paired


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--maps', nargs='+', default=list(ARENA_MAPS))
    p.add_argument('--seeds', nargs='+', type=int, default=[27255, 27256])
    p.add_argument('--server-dll', type=Path, help='Use a staged server DLL inside isolated workers only')
    p.add_argument('--mode', choices=['mirror', 'vs-rule', 'both'], default='both')
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--tier', type=int, choices=(7, 8, 9), default=7,
                   help="N7 Coalition vs Separatists, N8 Ghost mirror, N9 Grizzlies mirror")
    p.add_argument('--max-frames', type=int, default=7200)
    p.add_argument('--no-traj', action='store_true')
    p.add_argument('--opening-stats', action='store_true',
                   help='Save only pre-release state and first sight/down frames alongside results')
    p.add_argument('--baseline-weights', type=Path, help='JSON of incumbent paths for paired native evaluation')
    p.add_argument('--team0-g1', type=Path, default=None)
    p.add_argument('--team0-cmd', type=Path, default=None)
    p.add_argument('--team0-g2', type=Path, default=None)
    p.add_argument('--team0-combat', type=Path, default=None)
    p.add_argument('--team0-tactics', type=Path, default=None)
    p.add_argument('--team1-g1', type=Path, default=None)
    p.add_argument('--team1-g2', type=Path, default=None)
    p.add_argument('--team1-combat', type=Path, default=None)
    p.add_argument('--team1-tactics', type=Path, default=None)
    p.add_argument('--out', type=Path, default=HERE.parent / 'runs/arena_5v5.json')
    p.add_argument('--traj-out', type=Path, default=HERE.parent / 'runs/arena_5v5_trajectories.jsonl')
    args = p.parse_args()
    if args.opening_stats:
        args.no_traj = True

    dll = args.server_dll.resolve() if args.server_dll else MOD / DLL
    check(dll.is_file(), 'missing Server DLL')
    dll_hash = sha(dll)
    weight_files = dict(t0_g1=args.team0_g1, t0_cmd=args.team0_cmd, t0_g2=args.team0_g2, t0_cmb=args.team0_combat, t0_tac=args.team0_tactics,
                        t1_g1=args.team1_g1, t1_g2=args.team1_g2, t1_cmb=args.team1_combat, t1_tac=args.team1_tactics)

    arms = ['mirror', 'vs-rule'] if args.mode == 'both' else [args.mode]
    jobs = []
    for name in args.maps:
        choices = OPENINGS[name]
        for seed in args.seeds:
            home, target = choices[(seed - SEEDS[0]) % len(choices)]
            side = random.Random(seed).choice([-1, 1])
            f0, f1 = ('co', 'sep') if seed % 2 == 1 else ('sep', 'co')
            if args.tier >= 8:
                f0 = f1 = 'ghost' if args.tier == 8 else 'grizzly'
            for arm in arms:
                jobs.append(dict(tier=args.tier,
                    arm=arm, map=name, seed=seed, home=home, target=target, side=side,
                    team0Faction=f0, team1Faction=f1,
                    team0Neural=True, team1Neural=(arm == 'mirror'),
                    team0G1='t0_g1' if args.team0_g1 else None,
                    team0Cmd='t0_cmd' if args.team0_cmd else None,
                    team0G2='t0_g2' if args.team0_g2 else None,
                    team0Combat='t0_cmb' if args.team0_combat else None,
                    team0Tactics='t0_tac' if args.team0_tactics else None,
                    team1G1='t1_g1' if (args.team1_g1 and arm == 'mirror') else None,
                    team1G2='t1_g2' if (args.team1_g2 and arm == 'mirror') else None,
                    team1Combat='t1_cmb' if (args.team1_combat and arm == 'mirror') else None,
                    team1Tactics='t1_tac' if args.team1_tactics else None,
                    maxFrames=max(args.max_frames, LARGE_MAP_FRAMES.get(name, args.max_frames)), recordTraj=not args.no_traj,
                ))
                if args.opening_stats:
                    jobs[-1]['openingStats'] = True

    if args.baseline_weights:
        if args.mode != "both":
            p.error("--baseline-weights requires --mode both")
        jobs = paired_jobs(jobs, weight_files, json.loads(args.baseline_weights.read_text()))
        arms = list(dict.fromkeys(j["arm"] for j in jobs))
    digests = {k: sha(v) for k, v in weight_files.items() if v}
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='dda-arena-') as folder:
        tmp = Path(folder).resolve()
        version = compile_arena_probe(tmp)
        n = min(len(jobs), args.workers)
        plans = [(dll, jobs[i::n]) for i in range(n)]
        rows, trajs = run_batch(tmp, plans, weight_files, 240)
    elapsed = time.monotonic() - start

    check(sha(dll) == dll_hash, "server DLL changed during evaluation")
    check(all(sha(weight_files[k]) == digest for k, digest in digests.items()), "weights changed during evaluation")
    check(args.no_traj or len(trajs) == len(jobs), "incomplete native trajectories")
    grouped = defaultdict(list)
    for r in rows:
        grouped[r['job']['arm']].append(r)
    summary = {arm: summarize(grouped[arm]) for arm in arms}
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(dict(engine=version, dll=dll_hash, maps=args.maps, seeds=args.seeds,
                                        games=len(rows), wall=elapsed, weights=digests, summary=summary, rows=rows), indent=2) + '\n')
    if not args.no_traj:
        args.traj_out.write_text('\n'.join(trajs) + ('\n' if trajs else ''))

    print('\n=== 5v5 COMBINED-ARMS ARENA SUMMARY ===')
    for arm in arms:
        s = summary[arm]
        print(f"{arm:8s} | t0={s['team0Wins']}/{s['games']} t1={s['team1Wins']}/{s['games']} to={s['timeouts']} | avg={s['meanSeconds']:.1f}s | alive={s['meanAlive0']:.2f}:{s['meanAlive1']:.2f} | inf=({s['inf0']},{s['inf1']}) | cmd0={s['cmd0']} | safetyYield={s['safetyYield']}")
        print('   team0:', ' '.join(f'{k}={s["tactics0"][k]}' for k in ('ordDelivered', 'combatDec', 'combatHoldFrames', 'combatPushFrames', 'combatStopFrames', 'combatFrag', 'combatSmoke', 'combatCover', 'neuralBreach', 'doubleStack', 'sniperOverwatch', 'suppressShots', 'grenadeFlees', 'coverDucks', 'selfHeals')))
        print('   team1:', ' '.join(f'{k}={s["tactics1"][k]}' for k in ('ordDelivered', 'combatDec', 'combatHoldFrames', 'combatPushFrames', 'combatStopFrames', 'combatFrag', 'combatSmoke', 'combatCover', 'neuralBreach', 'doubleStack', 'sniperOverwatch', 'suppressShots', 'grenadeFlees', 'coverDucks', 'selfHeals')))
    if not args.no_traj:
        print(f"Trajectories saved: {len(trajs)} episodes -> {args.traj_out}")


if __name__ == '__main__':
    main()
