"""Bounded post-training pipeline. Only pre-declared development sets can feed downstream work."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from endgame_audit import require
from evolve_arena import defenses, fingerprint, sanitize
from evolve_eval import evaluate_a
from evolve_joint import develop, make_schedule, test_schedule, train, joint_test
from evolve_league import cycle, schedule
from evolve_panel import freeze
from evolve_scale import (HERE, WORKERS, canonical, exclusive, publish, read, registered,
                          run as replay_a, seal, sha)
from hunt_arena import initial
from hunt_plan import MAIN_LAYOUTS, transfer


def native_schedule():
    jobs = []
    for i,g in enumerate(transfer()):
        name = 'start' if g['team1G1']=='anchor' else 'joint'
        jobs.append(dict(g,seed=2140000101+(i//2)*503,
                         team1G1=name+'-graph',team1G2=name+'-space',team1Combat=name+'-combat'))
    return jobs


def code():
    components = ('scale','arena','eval','panel','joint','league','flow','native')
    return ([HERE/('evolve_'+k+'.py') for k in components]+
            [HERE/(k+'.py') for k in ('league_arena','team_rollout','team_plan')])


def plan(root,rounds):
    cfg = registered(root)
    result = dict(schema='evolution/1',scale=sha(root/'registered.json'),rounds=rounds,
                  code={p.name:sha(p) for p in code()},defenses={k:fingerprint(p) for k,p in defenses().items()},
                  B=make_schedule(2110000301,8),C=make_schedule(2111000901,4),
                  jointTest=test_schedule(),jointBootstrap=2119009153,league=schedule(rounds),
                  nativeJobs=native_schedule(),nativeWorkers=6,
                  secondary='seenConversion: first attack sight at or before first favorable remnant. '
                  'Recompute denominators within each group bootstrap. No selection on this diagnostic.',
                  inputs='B onward exclude G1 covered and heat, G2 cooperation[7] and interaction[5], combat '
                  'features 13,14,16 at model inputs. Use unchanged legal masks. Keep the issued attack point '
                  'during task renewal on both sides of each B/C/D comparison. No physics changes.',
                  joint='Control and joint start with identical legal-input guard. Both continue G1 with identical '
                  'directions, opponent, budget, rewards and seeds. Joint also learns G2 space and six combat logits. '
                  '8 steps per arm, 3072 games each. Final only. Compare joint to control and start on separate '
                  '18 new seed groups. Standard and held win lower 95% >0, no increase in timeouts/remnant '
                  'timeouts, <=0.10 increase missing, higher free favorable conversion in both.',
                  Ctrigger='A development-selected non-anchor plus B development >=2pp win gain vs both, '
                  'timeouts and remnant timeouts no higher, missing <= +0.10, higher free favorable conversion, '
                  'changed points reached and actual combat changed. Otherwise freeze. Four paired steps of '
                  'proposal and graph context biases only if triggered, independent development and same rollback. '
                  'Command stays frozen: attack Hunter has no live sector-command path.',
                  D='Round one tests locked candidate vs isolated original g78. Next rounds use only accepted policies '
                  'or safe B initialization after a rejection. Two search steps per later round. Cross all three '
                  'training layouts and three evaluation opponents, two repetitions. Positive lower 95% win '
                  'gain, no negative batch/map/opponent win margins, no extra timeouts/remnants, <= +0.10 missing, '
                  'actual execution required. Reject defaults to prior snapshot. No official league writes.',
                  native='One-shot P5 isolated offline server and probe. 6 paired groups, 12 games, only attack '
                  'G1, G2, combat bundle can vary. Common 2s gate. Keep all raw initial differences. No selection.',
                  stop='A, B, conditional C, fixed D cycles, one sealed A/B holdout and one native diagnostic. '
                  'No retuning. Fail closed on hashes, routes, safety, termination, server or loading errors.')
    used = set(read(root/'history.json')['seeds'])
    groups = [cfg['development'],cfg['test']]
    for s in cfg['streams']:
        groups.extend(s['rounds'])
    for stage in ('B','C'):
        require(all(len({j['layout'] for j in g})==8 and sum(j['domain']=='standard' for j in g)==6
                    for g in result[stage]['training']),'imbalanced schedule')
        groups.extend(result[stage]['training'])
        groups.append(result[stage]['development'])
    for d in result['league']:
        groups.append(d['starts'])
        if d['evolution']:
            groups.extend(d['evolution']['training'])
    require(not {j['layout'] for group in [groups[0],*groups[2:]] for j in group}&set(MAIN_LAYOUTS),
            'main map leak')
    groups.extend([result['jointTest'],result['nativeJobs'][::2]])
    seeds = [j['seed'] for group in groups for j in group]
    require(len(seeds)==len(set(seeds)) and not used&set(seeds),'seed reuse')
    return result


def register(root,rounds):
    p = plan(root,rounds)
    for source in code():
        publish(root/'flow-source'/source.name,source.read_bytes())
    seal(root/'flow.json',p)
    seal(root/'flow-registration.json',dict(plan=sha(root/'flow.json')))
    print(read(root/'flow-registration.json'))


def frozen(root):
    cfg = read(root/'flow.json')
    require(sha(root/'flow.json')==read(root/'flow-registration.json')['plan'] and
            cfg==plan(root,cfg['rounds']) and all(sha(root/'flow-source'/k)==h for k,h in cfg['code'].items()),
            'flow registration changed')
    return cfg


def pipeline(root,pool):
    cfg = frozen(root)
    replay_a(root)
    a = evaluate_a(root,pool)
    selected = a['curve']['selected']
    graph = initial() if selected=='anchor' else read(root/'models'/(selected+'.json'))
    base = sanitize(graph)
    old = (read(root/'history.json')['openings']+list(read(root/'locked.json')['openings'].values())
           +list(read(root/'a-dev/sealed.json')['openings'].values()))
    b,history = train(root/'B',cfg['B'],base,pool,old)
    dev,history = develop(root/'B',cfg['B'],b,pool,history)
    trigger = selected!='anchor' and dev['gate']['passed']
    decision = dict(selected=selected,aSupport=selected!='anchor',bChecks=dev['gate'],trigger=trigger,
                    command='frozen: offensive Hunter never dispatches the defensive sector command head')
    freeze(root,'c-decision.json',decision,pool is not None)
    print('C decision',decision,flush=True)
    candidate = b['joint']
    if trigger:
        c,history = train(root/'C',cfg['C'],candidate,pool,history,'C')
        cdev,history = develop(root/'C',cfg['C'],c,pool,history)
        b.update(shallow=c['control'],deep=c['joint'])
        if cdev['gate']['passed']:
            candidate = c['joint']
    history = cycle(root/'league',cfg['league'],base,candidate,pool,history)
    # Native challenger is the locked B policy (or a development-qualified C).
    # Never change it in response to D, the final holdout, or server outcomes.
    for label,pack in [('start',base),('joint',candidate)]:
        for k,v in pack.items():
            freeze(root/'native-weights',label+'-'+k+'.json',v,pool is not None)
    lock = dict(flow=sha(root/'flow-registration.json'),scale=sha(root/'locked.json'),
                aDev=sha(root/'a-dev/sealed.json'),b=sha(root/'B/locked.json'),
                bDev=sha(root/'B/development.json'),decision=sha(root/'c-decision.json'),
                c=sha(root/'C/development.json') if trigger else None,
                league=sha(root/'league/finished.json'),native=dict(start=fingerprint(base),joint=fingerprint(candidate)),
                testActors={a:fingerprint(pack) for a,pack in b.items()})
    freeze(root,'final-lock.json',lock,pool is not None)
    final_a = evaluate_a(root,pool,True)
    held = list(read(root/'a-test/sealed.json')['openings'].values())
    require(not set(held)&set(history),'A holdout opening collision')
    final_b = joint_test(root/'b-test',cfg,b,pool,history+held)
    frozen(root)
    freeze(root,'evaluated.json',dict(lock=sha(root/'final-lock.json'),A=sha(root/'a-test/sealed.json'),
                                   B=sha(root/'b-test/sealed.json')),pool is not None)
    print('Complete',final_a['volume'],final_b['verdict'],flush=True)


if __name__=='__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('action',choices=('register','run','audit'))
    cli.add_argument('root',type=Path)
    cli.add_argument('--rounds',type=int,default=2)
    args = cli.parse_args()
    out = args.root.resolve()
    if args.action=='audit':
        pipeline(out,None)
    else:
        with exclusive(out/'.flow.lock'):
            if args.action=='register':
                register(out,args.rounds)
            else:
                require(not (out/'evaluated.json').exists(),'already completed')
                with ProcessPoolExecutor(WORKERS) as pool:
                    pipeline(out,pool)
