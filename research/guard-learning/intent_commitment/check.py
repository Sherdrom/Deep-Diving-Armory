"""Compile two library fixtures and compare through each first veto. No game startup."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import ROOT, once, project, protect, original_projection

GATE = ROOT/'intent_gate'
SOURCE = 'e62a20c930bb211be01179cc6ce30ea7db38b449084ac09122192bde34a6b7eb'
CHECK = '77dfc8993d428e6349c541278892e43189996a47cd16ce43088b4ca2d675056b'
FIXTURE = 'aaa19af70c20d865749b0ff2eb26f40f1804ae4582d9395df27fff71fdbfe786'


def need(test, why):
    if not test:
        raise ValueError(why)


def encode(x):
    return (json.dumps(x, allow_nan=False, sort_keys=True, separators=(',',':'))+'\n').encode()


def pin(path, digest):
    need(sha256(path.read_bytes()).hexdigest()==digest, 'source drift '+path.name)
    return path


def models(first):
    with ZipFile(pin(first,SOURCE)) as z:
        high = json.loads(z.read('evidence/run/pending/intent.json'))
        packet = json.loads(z.read('evidence/run/output/a/packet0.json'))
    low = json.loads(packet['weights'])
    need(sha256(encode(high)).hexdigest()=='9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'
         and sha256(encode(low)).hexdigest()==packet['model'] and low['step']==219,'models')
    always, absent = deepcopy(high), deepcopy(high)
    always['heads']['reconsider'] = [[0.]*17]
    del absent['heads']['reconsider']
    return dict(learned=high, accept=always, absent=absent),low


def fixture():
    code = pin(GATE/'Fixture.cs',FIXTURE).read_text()
    code = once(code,'int end=layout=="expire" ? 361 : 123;',
                'int end=layout=="long" ? 550 : layout=="expire" ? 361 : 123;')
    return once(code,'if(layout=="duo")','''if(layout=="long")
            {
                if(tick is 1 or 61 or 121 or 122 or 422 or 482 or 542) Choose(0);
                if(tick is 61 or 121 or 181 or 422) Choose(1);
            }
            else if(layout=="duo")''')


def assert_logs(rows, stream, mode):
    policy_rank = {'h0':False,'h1':False}
    result = []
    for i,r in enumerate(rows):
        k = r['seat']
        prior = policy_rank[k]
        wanted = r['eligible'] and r['logits']['reconsider']>=0 and mode=='active'
        blocked = wanted and prior
        need(r['schema']=='patrol-intent-commitment-fixture/1' and r['mode']==mode and
             r['protectedRank'] is prior and r['veto'] is blocked and
             r['applied'] is (wanted and not blocked), 'per-rank veto')
        if blocked:
            need(r['branch']=='cache' and not r['ranked'] and r['options']==0 and
                 r['goal']==r['oldGoal'] and r['activeSeq']==r['rankSeq'], 'forbidden re-rank')
            result.append(i)
        if r['branch'] in ('arrived','expired','no_goal'):
            need(r['ranked'] and not r['veto'] and not r['applied'],'native override suppressed')
        if r['ranked']:
            policy_rank[k] = r['applied']
    wire = [e for e in stream if e['channel']=='route_inputs']
    events = [e for e in stream if e['channel']=='return']
    need(len(events)==len(rows) and len(wire)==sum(r['ranked'] for r in rows), 'extra wire or return')
    for row,returned in zip(rows,events):
        d = returned['data']
        need((d['seat'],d['call'],d['target'])==(row['seat'],row['call'],row['goal']), 'wrong return')
    return result


def run(root, first):
    fixture_path = root/'Fixture.cs'
    fixture_path.write_text(fixture())
    all_models, lower = models(first)
    tests = [('hand_'+name,name,'accept','active') for name in
             ('long','duo','forced','expire','arrive','interrupt','late','isolated','empty','death','zero')]
    tests += [('repeat','long','accept','active'),('watch','long','accept','shadow'),
              ('learned_active','duo','learned','active'),('learned_shadow','duo','learned','shadow')]
    # Use the same temporary synthetic world on both sides. Reuse only the old fixture compiler.
    def build(label,projector):
        loader = runpy.run_path(str(pin(GATE/'check.py',CHECK)))
        exercise = loader['exercise']
        exercise.__globals__.update(HERE=root,project=projector)
        source = loader['original']()
        where = root/label
        where.mkdir()
        return exercise(where,source,tests,all_models,lower,encode,True)

    old = build('before',original_projection)
    new = build('after',project)
    try:
        protect((GATE/'IntentGate.cs').read_text()+'\n')
    except ValueError as exc:
        need(str(exc)=='different gate source','unexpected source failure')
    else:
        raise ValueError('accepted gate drift')

    stats = []
    def lines(folder, game, name):
        f = folder/game/(name+'.jsonl')
        return [json.loads(s) for s in f.read_bytes().splitlines()] if f.exists() else []
    for game,layout,name,mode in tests:
        rows = lines(new,game,'intent')
        baseline = lines(old,game,'intent')
        stream = lines(new,game,'runtime')
        vetoes = assert_logs(rows,stream,mode)
        common = vetoes[0] if vetoes else len(rows)
        for i in range(common):
            clean = {k:v for k,v in rows[i].items() if k not in ('veto','protectedRank','schema')}
            need(clean=={k:v for k,v in baseline[i].items() if k!='schema'}, 'changed before veto')
        if not vetoes:
            need(len(baseline)==len(rows) and
                 (old/game/'runtime.jsonl').read_bytes()==(new/game/'runtime.jsonl').read_bytes(),
                 'unvetoed behavior changed')
        else:
            i = vetoes[0]
            need(baseline[i]['applied'] and baseline[i]['ranked'] and
                 all(baseline[i][k]==rows[i][k] for k in ('seat','frame','x','h','logits','activeSeq')),
                 'veto not reached on the same input')
        if mode=='active' and layout=='long':
            by = {(r['seat'],r['frame']):r for r in rows}
            need(by['h0',61]['applied'] and by['h0',121]['veto'] and by['h1',121]['applied']
                 and by['h1',181]['veto'] and by['h0',422]['ranked'] and by['h0',482]['applied']
                 and by['h0',542]['veto'], 'expiry, reset or cross-seat effect')
        if game=='learned_active':
            need(vetoes and any(x['applied'] for x in rows),'real weights did not exercise both paths')
        stats.append(dict(game=game,calls=len(rows),vetoes=len(vetoes),applied=sum(x['applied'] for x in rows),
                          native=sum(x['ranked'] and not x['applied'] for x in rows)))
    return dict(status='BCL_ONLY',cases=stats,gameStarts=0,training=0)


if __name__=='__main__':
    with TemporaryDirectory(dir='/private/tmp',prefix='commitment-fixture-') as tmp:
        print(encode(run(Path(tmp),Path(sys.argv[1]))).decode(),end='')
