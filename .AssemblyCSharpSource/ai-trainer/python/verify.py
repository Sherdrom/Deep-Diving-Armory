"""Offline G1/G2/G3 conformance and synthetic readout-gradient checks."""
import json
import math
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import fixture
import g3_core as c
import g3_learner as learner


def compare(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        return max((compare(actual[k], v) for k, v in expected.items()), default=0.)
    if isinstance(expected, list):
        assert len(actual) == len(expected)
        return max((compare(a, b) for a, b in zip(actual, expected)), default=0.)
    if isinstance(expected, float):
        error = abs(actual - expected)
        assert error < 1e-11, (actual, expected)
        return error
    assert actual == expected, (actual, expected)
    return 0.


def head_score(head, features):
    def affine(row, x):
        return math.fsum([row[-1], *(a*b for a,b in zip(row[:-1], x))])
    hidden = [math.tanh(affine(row, features)) for row in head['hidden']]
    return affine(head['score'][0], hidden)


def verify():
    project = c.ROOT/'csharp'
    subprocess.run(['dotnet','build',project,'--nologo'], check=True)
    with TemporaryDirectory() as tmp:
        models = Path(tmp)
        with fixture.expanded_models(models):
            _, weights = c.parents()
            batch = fixture.fixture()
            raw = c.encode(batch)
            gradient_error = numerical(raw,c.sha(raw))
        # The sampling vectors and C# Behavior are pinned to the original contract.
        compare_inference(project, models, weights, batch)
    assert gradient_error < 1e-8
    print(f'65 gradient coordinates: max finite-difference error {gradient_error:.3g}')


def compare_inference(project, model_dir, weights, batch):
    c.ref.check_spec(json.loads((c.MODELS/'g1_architecture.json').read_bytes()))
    models = json.loads((c.MODELS/'g2_model.json').read_bytes())['heads']
    order = json.loads((c.MODELS/'g2_architecture.json').read_bytes())['order']
    requests, expected = [], []
    for game in batch['games']:
        for seat in c.SEATS:
            hidden = [0.]*64
            for step, row in enumerate(r for r in game['graph'] if r['seat']==seat and r['kind']=='observation'):
                d = fixture.graph_input(row['data'])
                out = c.ref.forward(weights, dict(d, goal=d['dest'] if d['canKeep'] else None), hidden)
                hidden = out['after']
                local = [math.sin(step+i) for i in range(8)]
                requests.append(dict(x=d['x'], links=d['links'], scene=d['scene'], extra=out['extra'],
                                     reset=step==0, local=local))
                features = out['fused'] + out['nodes'][0] + local
                expected.append(dict(scores=out['allScores'], after=hidden, value=out['value'],
                                     fused=out['fused'], nodes=out['nodes'],
                                     heads=[head_score(models[name], features) for name in order]))
    steps = len(requests)
    cases = json.loads(Path(__file__).with_name('sampling_cases.json').read_bytes())['cases']
    for case in cases.values():
        inputs = case['inputs']
        requests.append(dict(sampling=inputs))
        if 'reject' in case:
            try:
                c.behavior(**inputs)
            except ValueError as error:
                assert str(error)==case['reject']
            else:
                raise AssertionError('accepted invalid domain')
            expected.append(dict(reject=case['reject']))
        else:
            decision = c.behavior(**inputs)
            c.verify_decision(case, decision)
            expected.append(decision)
    process = subprocess.run(['dotnet',project/'bin/Debug/net8.0/AiTrainer.Core.dll',model_dir],
                             input=''.join(json.dumps(r)+'\n' for r in requests), text=True,
                             capture_output=True, env=dict(os.environ, DOTNET_ROLL_FORWARD='Major'))
    if process.returncode:
        raise RuntimeError(process.stderr)
    error = compare([json.loads(line) for line in process.stdout.splitlines()], expected)
    print(f'{steps} recurrent steps, 4 heads, {len(cases)} sampling cases: max error {error:.3g}')


def numerical(raw,pin):
    """Hold advantages and action identities fixed. Perturb scalar logits / V, never parameters."""
    calls = []
    readouts = c.readouts

    def observe(*args):
        features = readouts(*args)
        calls.append(features)
        return features

    rebuild = learner.replay.observation

    def graph_input(*args):
        return fixture.graph_input(rebuild(*args))

    with patch.object(learner.replay, 'observation', graph_input), patch.object(c,'readouts',observe):
        result = learner.preflight(raw,pin,detail=True)
    assert len(calls)==result['samples']

    def objective(k,offset):
        loss = []
        for t,(acts,prob,pick,units) in zip(result['terms'],calls):
            v = t['V']
            if k<32:
                # Independent log-sum-exp; no derivative from the implementation.
                logq = [math.log(p)+offset*x[k] for x,p in zip(acts,prob)]
                lp = logq[pick]-math.log(math.fsum(map(math.exp,logq)))
            else:
                lp = math.log(prob[pick])
                v += offset*units[k-32]
            loss.append((t['V']-t['R'])*lp+.5*(v-t['R'])**2)
        return math.fsum(loss)/200

    eps = 1e-5
    errors = [abs((objective(i,eps)-objective(i,-eps))/(2*eps)-result['gradient'][i])
              for i in range(65)]
    return max(errors)


if __name__ == '__main__':
    verify()
