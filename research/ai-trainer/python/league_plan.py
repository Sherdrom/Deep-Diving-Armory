"""Frozen opponent manifests, historical starts and paired splits for the research league."""
import json
from pathlib import Path
import sys

from combat_main import MAIN_LAYOUTS, read, write, sha256_file, validation_plan
from endgame_audit import require
from endgame_plan import PREVIOUS, RUNS, BASE_SHA, BASE, SOURCE
from league_arena import BATCH, CORE, TEST, policies, route
from team_plan import historical

THIRD = RUNS/'guard-team-843tyqWF'
STEPS = 4
PROBE = 1001340341
CODE = ('league_plan', 'league_arena', 'league_search', 'league_run', 'league_score',
        'team_rollout', 'team_report', 'team_plan', 'endgame_rollout', 'endgame_plan',
        'endgame_audit', 'endgame_report', 'intent_experiment', 'combat_intent',
        'combat_block', 'combat_main', 'arena_pace', 'evolve', 'eval_sim')


def code():
    return {**{f:sha256_file(Path(__file__).with_name(f+'.py')) for f in CODE},
            'native/eval_arena.py':sha256_file(RUNS.parent/'native/eval_arena.py')}


def old_starts():
    seeds, fingerprints = historical()
    for path in [*THIRD.glob('step-*.json'), THIRD/'dev-00.json', THIRD/'results.jsonl']:
        if path.suffix == '.jsonl':
            rows = map(json.loads, path.read_text().splitlines())
        else:
            records = read(path)
            rows = records['rows'] if isinstance(records, dict) else records
        for r in rows:
            seeds.add(r['seed'])
            fingerprints.add(r['opening'])
    require(len(seeds) == len(fingerprints) == 1536, 'unexpected previous stages')
    # The older combat optimizer did not save opening hashes. Rebuild its episode
    # seeds from fit_range + fit_combat, including continued/duplicated generations.
    extra, logs = set(), {}
    for prefix in ('contrast','five','override','long20','main10','balanced10','overnight'):
        for path in sorted(RUNS.glob(f'guard-{prefix}-*/**/gen[0-9]*/rounds.jsonl')):
            cfg = read(path.parents[1]/'config.json')
            gen = int(path.parent.name[3:])
            start = cfg['seed'] + gen*10000 + cfg.get('trainOffset', 0)
            nums = [json.loads(line)['round'] for line in path.read_text().splitlines()]
            extra.update(start+i for i in nums)
            logs[str(path.relative_to(RUNS))] = [start, len(nums)]

    def collect(obj):
        if isinstance(obj, list):
            for v in obj:
                collect(v)
        elif isinstance(obj, dict):
            if type(obj.get('seed')) is int:
                extra.add(obj['seed'])
            if isinstance(obj.get('opening'), str) and len(obj['opening']) == 64:
                fingerprints.add(obj['opening'])
            for v in obj.values():
                collect(v)

    for glob in ('guard-pace-*/fixed-*.json','guard-pace-*/fresh-*.json',
                 'guard-*/**/validation[0-9]*.json', 'guard-pace-*/validation-*.json'):
        for p in RUNS.glob(glob):
            collect(read(p))
    return dict(previous=1536, seeds=sorted(seeds | extra), openings=sorted(fingerprints),
                extraSeeds=len(extra-seeds), legacyLogs=logs)


def make_plan():
    train = validation_plan()['trainingLayouts']
    pool = policies()
    require(sha256_file(BASE) == BASE_SHA and read(PREVIOUS/'plan.json')['train'] == train
            and len(train) == 9 and not set(train) & set(MAIN_LAYOUTS), 'wrong baseline or split')
    return dict(schema='research-league/1', code=code(), inputs=read(SOURCE/'inputs.json'), baseline=BASE_SHA,
                weights={k:route(v, 0) for k,v in pool.items()}, trainingOpponents=list(CORE),
                testOpponents=list(TEST), unseen='reserve', probeSeed=PROBE,
                scope='reserve combination withheld only in this stage; historical modules are not novel',
                teamSize=5, seconds=120, tier=7, batch=BATCH,
                train=train, rounds=STEPS, trainSeeds=[[1112510001+i*10000+j*100 for j in range(6)]
                                                      for i in range(STEPS)],
                development=[[m,1225121001+i*100, CORE[(i+1)%3]] for i,m in enumerate(train)],
                evaluation=[[b,m,start+1000*i+100*j] for b,start in enumerate((1332417513,1473945931))
                            for i in range(4) for j,m in enumerate(MAIN_LAYOUTS)],
                allocations='round 1: two per core, then three core, latest snapshot, two weakest cells twice weighted',
                feedback='rank previous retained training pairs by 3W-L, W, index; mix timeout share into gate direction',
                proposals='opposite signed contextual gate updates about incumbent, coordinate radius 1.5 about base',
                training='maximize weighted 3W-L, then W, earlier variant; win > timeout > loss',
                replay='require training improvement and dev wins up vs parent, losses no higher, '
                       'at most three lost wins per core vs baseline and parent',
                selection='last promotion else best diagnostic by development wins, fewer losses then earlier',
                criterion='strictly positive win margins in both batches, each opponent and each map, equal roles',
                bootstrapSeed=835381, replicates=20000, serverSeeds=[41552741,41552847])


def register(out):
    cfg, history = make_plan(), old_starts()
    seeds = sum(cfg['trainSeeds'], []) + [r[1] for r in cfg['development']] + [r[2] for r in cfg['evaluation']]
    require(len(seeds) == len(set(seeds)) == 57 and not set(seeds) & {*history['seeds'], PROBE}, 'seed reuse')
    require(not any((out/p).exists() for p in ('registered.json','plan.json','history.json')), 'already registered')
    write(out/'history.json', history)
    write(out/'plan.json', cfg)
    write(out/'registered.json', dict(plan=sha256_file(out/'plan.json'), history=sha256_file(out/'history.json'),
                                      seeds=len(history['seeds']), openings=len(history['openings']), overlap=0))
    print(read(out/'registered.json'))


def verify(out):
    cfg, reg = read(out/'plan.json'), read(out/'registered.json')
    require(reg['plan'] == sha256_file(out/'plan.json') and cfg == make_plan()
            and reg['history'] == sha256_file(out/'history.json'), 'registration, sources or inputs changed')
    return cfg


if __name__ == '__main__':
    register(Path(sys.argv[1]))
